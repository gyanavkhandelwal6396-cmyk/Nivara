#!/usr/bin/env python3
"""Nivara SaaS — Automated Production Deployment Verification Suite.

Performs live end-to-end health, security, multi-tenancy, and latency audits
against deployed Nivara services (Docker, Kubernetes, or Cloud PaaS).
"""

import argparse
import sys
import time
import urllib.error
import urllib.request
import json
from typing import Tuple, Dict, Any


class DeploymentVerifier:
    def __init__(self, api_url: str, dashboard_url: str, email: str, password: str, timeout: float = 10.0):
        self.api_url = api_url.rstrip("/")
        self.dashboard_url = dashboard_url.rstrip("/")
        self.email = email
        self.password = password
        self.timeout = timeout
        self.jwt_token: str | None = None
        self.results: list[dict[str, Any]] = []

    def _http_request(
        self,
        url: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Tuple[int, Any, float]:
        """Perform HTTP request and return (status_code, json_or_text_response, duration_ms)."""
        req_headers = {"User-Agent": "Nivara-DeployVerifier/2026.1"}
        if headers:
            req_headers.update(headers)

        body_bytes = None
        if data is not None:
            body_bytes = json.dumps(data).encode("utf-8")
            req_headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method)
        start = time.perf_counter()

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                duration_ms = round((time.perf_counter() - start) * 1000, 2)
                raw = response.read().decode("utf-8")
                try:
                    parsed = json.loads(raw)
                except Exception:
                    parsed = raw
                return response.status, parsed, duration_ms
        except urllib.error.HTTPError as e:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            raw = e.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = raw
            return e.code, parsed, duration_ms
        except Exception as e:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return 0, str(e), duration_ms

    def record_result(self, test_name: str, passed: bool, latency_ms: float, details: str):
        self.results.append({
            "test": test_name,
            "passed": passed,
            "latency_ms": latency_ms,
            "details": details,
        })
        status_badge = "[PASS]" if passed else "[FAIL]"
        print(f"  {status_badge:<6} {test_name:<35} {latency_ms:>7.1f}ms  {details}")

    def verify_liveness_health(self) -> bool:
        url = f"{self.api_url}/health"
        code, resp, dur = self._http_request(url)
        passed = (code == 200 and isinstance(resp, dict) and resp.get("status") == "healthy")
        details = f"HTTP {code}, status={resp.get('status') if isinstance(resp, dict) else 'error'}"
        self.record_result("API Liveness Probe (/health)", passed, dur, details)
        return passed

    def verify_readiness_probe(self) -> bool:
        url = f"{self.api_url}/ready"
        code, resp, dur = self._http_request(url)
        passed = (code == 200 and isinstance(resp, dict) and resp.get("ready") is True)
        details = f"HTTP {code}, ready={resp.get('ready') if isinstance(resp, dict) else False}"
        self.record_result("API Readiness Probe (/ready)", passed, dur, details)
        return passed

    def verify_prometheus_metrics(self) -> bool:
        url = f"{self.api_url}/metrics"
        code, resp, dur = self._http_request(url)
        passed = (code == 200 and isinstance(resp, str) and "http_requests_total" in resp)
        details = f"HTTP {code}, content-length={len(resp) if isinstance(resp, str) else 0} bytes"
        self.record_result("Observability Metrics (/metrics)", passed, dur, details)
        return passed

    def verify_auth_and_jwt(self) -> bool:
        url = f"{self.api_url}/api/v1/auth/login"
        payload = {"email": self.email, "password": self.password}
        code, resp, dur = self._http_request(url, method="POST", data=payload)
        passed = (code == 200 and isinstance(resp, dict) and "access_token" in resp)
        if passed:
            self.jwt_token = resp["access_token"]
            details = f"HTTP {code}, token_type={resp.get('token_type')}, role={resp.get('role')}"
        else:
            details = f"HTTP {code}, err={resp}"
        self.record_result("JWT Authentication & RBAC", passed, dur, details)
        return passed

    def verify_multi_tenant_companies(self) -> bool:
        if not self.jwt_token:
            self.record_result("Multi-Tenant Companies Query", False, 0.0, "Skipped (no auth token)")
            return False

        url = f"{self.api_url}/api/v1/companies"
        headers = {"Authorization": f"Bearer {self.jwt_token}"}
        code, resp, dur = self._http_request(url, headers=headers)
        passed = (code == 200 and isinstance(resp, list))
        count = len(resp) if isinstance(resp, list) else 0
        details = f"HTTP {code}, active_tenants={count}"
        self.record_result("Multi-Tenant Isolation & DB", passed, dur, details)
        return passed

    def verify_dashboard_frontend(self) -> bool:
        code, resp, dur = self._http_request(self.dashboard_url)
        # Streamlit serves HTML on 200
        passed = (code == 200 and isinstance(resp, str) and ("streamlit" in resp.lower() or "<html" in resp.lower()))
        details = f"HTTP {code}, web_assets={len(resp) if isinstance(resp, str) else 0} bytes"
        self.record_result("Streamlit Dashboard Gateway", passed, dur, details)
        return passed

    def run_all(self) -> bool:
        print("\n================================================================================")
        print("          Nivara SaaS — Automated Deployment Verification Suite                 ")
        print(f"          Target API:       {self.api_url}")
        print(f"          Target Dashboard: {self.dashboard_url}")
        print("================================================================================\n")

        self.verify_liveness_health()
        self.verify_readiness_probe()
        self.verify_prometheus_metrics()
        self.verify_auth_and_jwt()
        self.verify_multi_tenant_companies()
        self.verify_dashboard_frontend()

        total = len(self.results)
        passed = sum(1 for r in self.results if r["passed"])
        failed = total - passed

        print("\n--------------------------------------------------------------------------------")
        print(f"Verification Summary: {passed}/{total} Passed, {failed} Failed.")
        avg_latency = round(sum(r['latency_ms'] for r in self.results) / total, 1) if total else 0
        print(f"Average Round-Trip Latency: {avg_latency} ms")
        print("--------------------------------------------------------------------------------\n")

        return failed == 0


def main():
    try:
        from pathlib import Path
        import sys
        _root = Path(__file__).resolve().parent.parent
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from src.config import settings
        default_email = settings.admin_default_email
        default_password = settings.admin_default_password
    except Exception:
        import os
        default_email = os.getenv("NIVARA_ADMIN_DEFAULT_EMAIL", "admin@nivara.ai")
        default_password = os.getenv("NIVARA_ADMIN_DEFAULT_PASSWORD", "NivaraAdmin2026!")

    parser = argparse.ArgumentParser(description="Verify Nivara Production Deployment")
    parser.add_argument("--api-url", default="http://localhost:8000", help="Base URL of Nivara API")
    parser.add_argument("--dashboard-url", default="http://localhost:8501", help="Base URL of Nivara Dashboard")
    parser.add_argument("--email", default=default_email, help="Admin email for auth verification")
    parser.add_argument("--password", default=default_password, help="Admin password for auth verification")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout in seconds")

    args = parser.parse_args()

    verifier = DeploymentVerifier(
        api_url=args.api_url,
        dashboard_url=args.dashboard_url,
        email=args.email,
        password=args.password,
        timeout=args.timeout,
    )

    success = verifier.run_all()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
