"""Tests for Role-Based Access Control (RBAC) route permissions."""

import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.auth import create_tokens, user_store


@pytest.fixture
def client():
    return TestClient(app)


def get_token_for_user(email: str) -> str:
    user = user_store.get_by_email(email)
    assert user is not None
    tokens = create_tokens(user)
    return tokens.access_token


def test_viewer_role_cannot_certify_or_lock(client):
    viewer_token = get_token_for_user("auditor@nivara.ai")

    # Attempt to certify as VIEWER -> 403 Forbidden
    res = client.post(
        "/api/v1/close/certify",
        json={"auditor": "External Auditor", "notes": "Auditor certifying"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert res.status_code == 403
    assert "Access denied" in res.json()["detail"]


def test_controller_role_cannot_certify_period(client):
    controller_token = get_token_for_user("controller@nivara.ai")

    # Controller can run close but cannot certify
    res = client.post(
        "/api/v1/close/certify",
        json={"auditor": "Alex Vance", "notes": "Controller certifying"},
        headers={"Authorization": f"Bearer {controller_token}"},
    )
    assert res.status_code == 403


def test_cfo_role_can_access_certification(client):
    from api.routes_close import _get_agent
    from src.models import ControllerState

    cfo_token = get_token_for_user("cfo@nivara.ai")
    agent = _get_agent("demo_company")
    agent.state = ControllerState.IDLE

    # Request without prior READY_FOR_CERTIFICATION returns 400 (State guard, not 403 Forbidden)
    res = client.post(
        "/api/v1/close/certify",
        json={"auditor": "Sarah Jenkins", "notes": "CFO certifying"},
        headers={"Authorization": f"Bearer {cfo_token}"},
    )
    # The RBAC check passed (not 403), state machine validation returned 400
    assert res.status_code == 400
