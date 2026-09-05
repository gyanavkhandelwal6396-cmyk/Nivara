"""Security hardening, rate limiting, and observability middleware."""

import logging
import time
from collections import defaultdict
from typing import Callable, Dict, Tuple
from uuid import uuid4

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.config import settings

logger = logging.getLogger("nivara.security")
auth_audit_logger = logging.getLogger("nivara.auth.audit")


class TokenBucketLimiter:
    """In-memory sliding window / token bucket rate limiter per client IP."""

    def __init__(self, default_limit: int = 120, auth_limit: int = 10, window_seconds: int = 60):
        self.default_limit = default_limit
        self.auth_limit = auth_limit
        self.window_seconds = window_seconds
        self._requests: Dict[str, list] = defaultdict(list)

    def is_allowed(self, client_ip: str, is_auth: bool = False) -> Tuple[bool, int]:
        """Check if request from client IP is within threshold."""
        now = time.time()
        limit = self.auth_limit if is_auth else self.default_limit

        # Evict timestamps older than window
        timestamps = [ts for ts in self._requests[client_ip] if now - ts < self.window_seconds]
        self._requests[client_ip] = timestamps

        if len(timestamps) >= limit:
            retry_after = int(self.window_seconds - (now - timestamps[0]))
            return False, max(1, retry_after)

        self._requests[client_ip].append(now)
        return True, 0


# Global Rate Limiter instance
rate_limiter = TokenBucketLimiter(
    default_limit=settings.rate_limit_per_minute,
    auth_limit=settings.auth_rate_limit_per_minute,
)


class SecurityAndObservabilityMiddleware(BaseHTTPMiddleware):
    """Production middleware: Security headers, correlation IDs, rate limiting, and request timing."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # 1. Attach unique correlation ID
        correlation_id = request.headers.get("X-Correlation-ID") or f"corr_{uuid4().hex[:12]}"
        client_ip = request.client.host if request.client else "127.0.0.1"

        # 2. IP Allowlist & Blocklist checks
        if settings.ip_blocklist:
            blocked_ips = [ip.strip() for ip in settings.ip_blocklist.split(",") if ip.strip()]
            if client_ip in blocked_ips:
                logger.warning(f"Blocked IP access attempt: {client_ip} [Corr: {correlation_id}]")
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"error": "Forbidden", "detail": "Client IP is blocked by network policy.", "correlation_id": correlation_id},
                    headers={"X-Correlation-ID": correlation_id},
                )

        if settings.ip_allowlist:
            allowed_ips = [ip.strip() for ip in settings.ip_allowlist.split(",") if ip.strip()]
            if allowed_ips and client_ip not in allowed_ips:
                logger.warning(f"Non-allowlisted IP access rejected: {client_ip} [Corr: {correlation_id}]")
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"error": "Forbidden", "detail": "Client IP not permitted.", "correlation_id": correlation_id},
                    headers={"X-Correlation-ID": correlation_id},
                )

        # 3. CSRF Protection Check (if enabled for mutating requests)
        if settings.csrf_protection and request.method in ("POST", "PUT", "DELETE", "PATCH"):
            path = request.url.path
            exempt_paths = ("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/integrations/webhook", "/docs", "/openapi.json")
            if not any(path.startswith(ep) for ep in exempt_paths):
                csrf_token = request.headers.get("X-CSRF-Token")
                if not csrf_token:
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"error": "CSRF validation failed", "detail": "Missing X-CSRF-Token header.", "correlation_id": correlation_id},
                        headers={"X-Correlation-ID": correlation_id},
                    )

        # 4. Payload size check
        content_length = request.headers.get("content-length")
        max_bytes = settings.max_upload_mb * 1024 * 1024
        if content_length and int(content_length) > max_bytes:
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={
                    "error": "Payload too large",
                    "detail": f"Request body exceeds maximum allowed size of {settings.max_upload_mb} MB.",
                    "correlation_id": correlation_id,
                },
                headers={"X-Correlation-ID": correlation_id},
            )

        # 5. Rate Limiting Check
        is_auth_endpoint = "/auth/login" in request.url.path or "/auth/register" in request.url.path
        allowed, retry_after = rate_limiter.is_allowed(client_ip, is_auth=is_auth_endpoint)

        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "Rate limit exceeded",
                    "detail": f"Too many requests. Please retry in {retry_after} seconds.",
                    "correlation_id": correlation_id,
                },
                headers={"Retry-After": str(retry_after), "X-Correlation-ID": correlation_id},
            )

        # 6. Process Request and Measure Latency
        start_time = time.time()
        response = await call_next(request)
        latency_ms = round((time.time() - start_time) * 1000, 2)

        # 7. Audit Logging of Authentication Events
        if "/auth/" in request.url.path:
            auth_audit_logger.info(
                f"AUTH_EVENT path={request.url.path} method={request.method} ip={client_ip} status={response.status_code} corr={correlation_id}"
            )

        # Record observability metrics
        try:
            from api.metrics import record_request_metric
            record_request_metric(request.method, request.url.path, response.status_code, latency_ms)
        except Exception:
            pass

        # 8. Inject Production Security Headers
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Response-Time-Ms"] = str(latency_ms)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        return response


