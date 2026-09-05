"""Tests for JWT authentication, bcrypt password hashing, and user registration."""

import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.auth import user_store, verify_password
from api.auth_models import RegisterRequest, UserRole


@pytest.fixture
def client():
    return TestClient(app)


def test_default_users_seeded():
    admin = user_store.get_by_email("admin@nivara.ai")
    assert admin is not None
    assert admin.role == UserRole.ADMIN
    assert verify_password("NivaraAdmin2026!", admin.hashed_password)

    cfo = user_store.get_by_email("cfo@nivara.ai")
    assert cfo is not None
    assert cfo.role == UserRole.CFO


def test_login_success(client):
    res = client.post("/api/v1/auth/login", json={"email": "cfo@nivara.ai", "password": "NivaraCFO2026!"})
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["user"]["email"] == "cfo@nivara.ai"
    assert data["user"]["role"] == "CFO"


def test_login_invalid_password(client):
    res = client.post("/api/v1/auth/login", json={"email": "cfo@nivara.ai", "password": "WrongPassword!"})
    assert res.status_code == 401
    assert "Invalid email or password" in res.json()["detail"]


from uuid import uuid4

def test_user_registration_and_token_flow(client):
    unique_email = f"testuser_{uuid4().hex[:6]}@testco.com"
    reg_payload = {
        "full_name": "Test User",
        "email": unique_email,
        "password": "Password123!",
        "role": "CONTROLLER",
        "company_id": f"test_co_{uuid4().hex[:6]}",
    }
    res = client.post("/api/v1/auth/register", json=reg_payload)
    assert res.status_code == 201
    data = res.json()
    assert data["user"]["email"] == unique_email
    token = data["access_token"]

    # Use access token on /auth/me
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == unique_email
    assert me_res.json()["role"] == "CONTROLLER"



def test_refresh_token_endpoint(client):
    login_res = client.post("/api/v1/auth/login", json={"email": "controller@nivara.ai", "password": "NivaraController2026!"})
    refresh_token = login_res.json()["refresh_token"]

    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_res.status_code == 200
    assert "access_token" in ref_res.json()
