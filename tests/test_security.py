"""Security regression, authentication enforcement, and vulnerability prevention tests."""

from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.auth import user_store


@pytest.fixture
def client():
    return TestClient(app)


def test_unauthenticated_request_rejected_without_fallback(client):
    """Verify that unauthenticated requests to protected endpoints return 401 and not default demo user."""
    # Transactions listing requires authentication
    res = client.get("/api/v1/transactions/")
    assert res.status_code == 401
    assert "Missing or invalid authentication credentials" in res.json()["detail"]

    # Close status requires authentication
    res = client.get("/api/v1/close/status")
    assert res.status_code == 401

    # Audit chain requires authentication
    res = client.get("/api/v1/audit/chain")
    assert res.status_code == 401


def test_password_policy_enforcement(client):
    """Verify weak passwords lacking digits, uppercase, or special characters are rejected with 400."""
    weak_passwords = [
        "short",                # < 8 chars
        "alllowercase123!",     # No uppercase
        "ALLUPPERCASE123!",     # No lowercase
        "NoDigitsHereSpecial!", # No digits
        "NoSpecialChar12345",   # No special char
    ]

    for wp in weak_passwords:
        unique_email = f"user_{uuid4().hex[:6]}@test.com"
        res = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Test User",
                "email": unique_email,
                "password": wp,
                "role": "CONTROLLER",
                "company_id": "demo_company",
            },
        )
        assert res.status_code == 400, f"Expected 400 for password: {wp}"
        assert "Password must contain" in res.json()["detail"] or "Password must be at least" in res.json()["detail"]


def test_token_revocation_on_logout(client):
    """Verify that logged out tokens are immediately blacklisted and cannot be reused."""
    login_res = client.post("/api/v1/auth/login", json={"email": "cfo@nivara.ai", "password": "NivaraCFO2026!"})
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Verify token works before logout
    me_res = client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200

    # Logout and blacklist token
    logout_res = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["status"] == "logged_out"

    # Attempt to reuse revoked token -> 401
    me_revoked = client.get("/api/v1/auth/me", headers=headers)
    assert me_revoked.status_code == 401
    assert "revoked" in me_revoked.json()["detail"].lower()


def test_security_headers_present(client):
    """Verify enterprise security headers are injected in all HTTP responses."""
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["X-XSS-Protection"] == "1; mode=block"
    assert "Strict-Transport-Security" in res.headers
    assert "X-Correlation-ID" in res.headers
    assert "X-Response-Time-Ms" in res.headers


def test_payload_size_limit(client):
    """Verify oversized payloads exceed max_upload_mb threshold and return 413."""
    # Send fake huge content-length header
    res = client.post(
        "/api/v1/transactions/ingest",
        json=[],
        headers={"Content-Length": str(20 * 1024 * 1024)},  # 20MB > 10MB limit
    )
    assert res.status_code == 413
    assert "Payload too large" in res.json()["error"]
