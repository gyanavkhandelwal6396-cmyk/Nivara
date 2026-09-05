"""End-to-end integration tests for Nivara SaaS API lifecycle."""

import io
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from api.app import app
from api.auth import user_store


@pytest.fixture
def client():
    return TestClient(app)


def test_full_saas_api_lifecycle(client):
    # 1. Register a new tenant admin user
    unique_email = f"cfo_{uuid4().hex[:6]}@acmecorp.com"
    company_id = f"comp_{uuid4().hex[:6]}"
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Rajesh Kumar (CFO)",
            "email": unique_email,
            "password": "SuperSecretPassword2026!",
            "role": "CFO",
            "company_id": company_id,
        },
    )
    assert reg_resp.status_code == 201
    auth_data = reg_resp.json()
    token = auth_data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Verify profile endpoint
    me_resp = client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == unique_email
    assert me_resp.json()["company_id"] == company_id

    # 3. Upload bank statement CSV file
    csv_content = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "15/08/2026,UPI-RZP*AWS CLOUD EMEA AUG 2026,74210.00,,500000.00\n"
        "16/08/2026,NEFT-WEWORK INDIA MG ROAD RENT,125000.00,,375000.00\n"
        "18/08/2026,CHQ-DELL INDIA OPTIPLEX DESKTOPS,85000.00,,290000.00\n"
    )
    upload_resp = client.post(
        "/api/v1/transactions/upload",
        files={"file": ("hdfc_statement.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
        headers=headers,
    )
    assert upload_resp.status_code == 200
    assert upload_resp.json()["count"] == 3
    assert upload_resp.json()["status"] == "uploaded_and_parsed"

    # 4. List and paginate transactions
    txn_list_resp = client.get("/api/v1/transactions/?page=1&page_size=2", headers=headers)
    assert txn_list_resp.status_code == 200
    txn_data = txn_list_resp.json()
    assert txn_data["total"] == 3
    assert len(txn_data["transactions"]) == 2
    assert txn_data["total_pages"] == 2

    # 5. Trigger synchronous month-end close
    close_resp = client.post(
        "/api/v1/close/run",
        json={"period": "2026-08", "enable_tier4_llm": False, "enable_ensemble": False},
        headers=headers,
    )
    assert close_resp.status_code == 200
    close_data = close_resp.json()
    assert close_data["state"] == "READY_FOR_CERTIFICATION"
    assert close_data["auto_resolved_count"] >= 1
    assert close_data["audit_chain_ok"] is True

    # 6. Generate Trial Balance report
    tb_resp = client.get("/api/v1/reports/trial-balance/2026-08", headers=headers)
    assert tb_resp.status_code == 200
    tb_data = tb_resp.json()
    assert tb_data["is_balanced"] is True
    assert tb_data["variance"] == "0.00"

    # 7. Generate Form 26Q TDS report (JSON and CSV)
    f26_json = client.get("/api/v1/reports/form-26q/2026-08?format=json", headers=headers)
    assert f26_json.status_code == 200

    f26_csv = client.get("/api/v1/reports/form-26q/2026-08?format=csv", headers=headers)
    assert f26_csv.status_code == 200
    assert "Deductee PAN" in f26_csv.text

    # 8. Export Journal Ledger CSV
    jl_csv = client.get("/api/v1/reports/journals/2026-08?format=csv", headers=headers)
    assert jl_csv.status_code == 200
    assert "Journal ID" in jl_csv.text

    # 9. CFO Certify Month-End Close (State 15)
    cert_resp = client.post(
        "/api/v1/close/certify",
        json={"auditor": "Rajesh Kumar", "notes": "Q2 statutory compliance verified"},
        headers=headers,
    )
    assert cert_resp.status_code == 200
    assert cert_resp.json()["state"] == "CERTIFIED"

    # 10. Lock Period Immutably (State 16)
    lock_resp = client.post(
        "/api/v1/close/lock",
        json={"actor": "Rajesh Kumar (CFO)"},
        headers=headers,
    )
    assert lock_resp.status_code == 200
    assert lock_resp.json()["state"] == "LOCKED"
    assert lock_resp.json()["is_immutable"] is True

    # 11. Verify Audit Chain & Export CSV
    audit_verify = client.get("/api/v1/audit/verify", headers=headers)
    assert audit_verify.status_code == 200
    assert audit_verify.json()["integrity"] == "VERIFIED"

    audit_export = client.get("/api/v1/audit/export", headers=headers)
    assert audit_export.status_code == 200
    assert "Block Hash (SHA-256)" in audit_export.text


def test_async_close_background_task(client):
    cfo_email = "cfo@nivara.ai"
    login_resp = client.post("/api/v1/auth/login", json={"email": cfo_email, "password": "NivaraCFO2026!"})
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Queue async close
    async_resp = client.post(
        "/api/v1/close/run-async",
        json={"period": "2026-08"},
        headers=headers,
    )
    assert async_resp.status_code == 200
    task_id = async_resp.json()["task_id"]
    assert "TASK_CLOSE_" in task_id

    # Poll task status
    poll_resp = client.get(f"/api/v1/close/tasks/{task_id}", headers=headers)
    assert poll_resp.status_code == 200
    task_info = poll_resp.json()
    assert task_info["task_id"] == task_id
    assert task_info["status"] in ("PENDING", "RUNNING", "COMPLETED")
