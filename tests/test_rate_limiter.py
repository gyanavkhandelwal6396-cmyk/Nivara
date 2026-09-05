"""Tests for Token Bucket Rate Limiter and Security Headers."""

import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.middleware import TokenBucketLimiter


def test_token_bucket_allows_under_limit():
    limiter = TokenBucketLimiter(default_limit=5, window_seconds=60)
    client_ip = "192.168.1.100"

    for _ in range(5):
        allowed, _ = limiter.is_allowed(client_ip)
        assert allowed is True

    # 6th request exceeds limit
    allowed, retry_after = limiter.is_allowed(client_ip)
    assert allowed is False
    assert retry_after > 0


def test_security_headers_injected():
    client = TestClient(app)
    res = client.get("/")
    assert res.status_code == 200
    assert "x-correlation-id" in res.headers
    assert "x-content-type-options" in res.headers
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
