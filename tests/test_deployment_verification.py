"""Test that deployment verification logic behaves correctly against the FastAPI app."""

from fastapi.testclient import TestClient
from api.app import app
from scripts.verify_deployment import DeploymentVerifier


def test_deployment_verifier_against_testclient(monkeypatch):
    client = TestClient(app)
    verifier = DeploymentVerifier(
        api_url="http://testserver",
        dashboard_url="http://testserver",
        email="admin@nivara.ai",
        password="NivaraAdmin2026!",
    )

    # Monkeypatch the internal _http_request to route through TestClient
    def mock_http_request(url: str, method: str = "GET", headers=None, data=None):
        path = url.replace("http://testserver", "")
        if not path:
            path = "/"
        if method == "GET":
            resp = client.get(path, headers=headers)
        elif method == "POST":
            resp = client.post(path, headers=headers, json=data)
        else:
            resp = client.request(method, path, headers=headers, json=data)

        try:
            body = resp.json()
        except Exception:
            body = resp.text

        return resp.status_code, body, 1.5

    monkeypatch.setattr(verifier, "_http_request", mock_http_request)

    assert verifier.verify_liveness_health() is True
    assert verifier.verify_readiness_probe() is True
    assert verifier.verify_prometheus_metrics() is True
    assert verifier.verify_auth_and_jwt() is True
    assert verifier.verify_multi_tenant_companies() is True
