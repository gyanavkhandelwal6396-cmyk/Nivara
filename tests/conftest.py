"""Shared pytest fixtures for Nivara test suite."""

import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.auth import user_store
from api.middleware import rate_limiter
from api.routes_close import agent_cache
from src.config import settings


@pytest.fixture(autouse=True)
def reset_test_state(tmp_path, monkeypatch):
    """Reset rate limiter and tenant agent cache before each test."""
    # The durable close repository must be isolated just like the in-memory
    # cache, otherwise an earlier test can restore a different tenant's close.
    monkeypatch.setattr(settings, "companies_dir", tmp_path / "companies")
    rate_limiter._requests.clear()
    with agent_cache._lock:
        agent_cache._cache.clear()
    yield
    rate_limiter._requests.clear()
    with agent_cache._lock:
        agent_cache._cache.clear()


@pytest.fixture
def client():
    """FastAPI test client instance."""
    return TestClient(app)


@pytest.fixture
def admin_headers():
    """Headers for default administrative user."""
    return {"X-API-Key": "nivara-demo-key-2026"}


@pytest.fixture
def cfo_headers():
    """Headers for default CFO user."""
    return {"X-API-Key": "nivara-test-key-2026"}
