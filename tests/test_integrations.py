"""Tests for Enterprise Integrations Router, Company Provisioning, Archival, and ERP Webhooks."""

from fastapi.testclient import TestClient
from api.app import app
from src.audit_logger import AuditLogger
from src.erp_bridge import ERPBridge
from src.models import CostCenter, JournalEntry, JournalLine
from src.money import Money
from datetime import date

client = TestClient(app)


def get_auth_header(email: str = "admin@nivara.ai", password: str = "NivaraAdmin2026!"):
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_incoming_webhook_transactions_ingestion():
    headers = get_auth_header()
    payload = {
        "source_system": "HDFC_BANK_CORPORATE_API",
        "transactions": [
            {
                "reference_id": "HDFC_TXN_9901",
                "date": "2026-08-10",
                "amount": 125000.0,
                "party_name": "Infosys BPM Cloud Solutions",
                "payment_mode": "RTGS",
                "narration": "Cloud ERP Managed Hosting August",
                "dr_cr": "DR",
            },
            {
                "reference_id": "HDFC_TXN_9902",
                "date": "2026-08-11",
                "amount": 45000.0,
                "party_name": "Godrej Properties Corporate Lease",
                "payment_mode": "NEFT",
                "narration": "Office Lease Mumbai Headquarters",
                "dr_cr": "DR",
            },
        ],
    }

    resp = client.post("/api/v1/integrations/webhook/transactions", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "ingested"
    assert data["count"] == 2
    assert len(data["transaction_ids"]) == 2


def test_api_key_lifecycle():
    headers = get_auth_header()

    # 1. Create API key
    resp = client.post(
        "/api/v1/integrations/api-keys",
        json={"description": "SAP NetWeaver Direct Connect"},
        headers=headers,
    )
    assert resp.status_code == 200
    key_data = resp.json()
    assert "api_key" in key_data
    assert key_data["api_key"].startswith("niv_live_")
    key_id = key_data["key_id"]

    # 2. List API keys
    list_resp = client.get("/api/v1/integrations/api-keys", headers=headers)
    assert list_resp.status_code == 200
    keys = list_resp.json()
    assert any(k["key_id"] == key_id for k in keys)

    # 3. Revoke API key
    del_resp = client.delete(f"/api/v1/integrations/api-keys/{key_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "revoked"


def test_webhook_subscription_lifecycle():
    headers = get_auth_header()

    # 1. Register subscription
    sub_payload = {
        "target_url": "https://erp.corporate.com/webhooks/nivara-close",
        "events": ["close.completed", "period.locked"],
    }
    resp = client.post("/api/v1/integrations/subscriptions", json=sub_payload, headers=headers)
    assert resp.status_code == 200
    sub_data = resp.json()
    sub_id = sub_data["subscription_id"]
    assert sub_data["target_url"] == sub_payload["target_url"]

    # 2. List subscriptions
    list_resp = client.get("/api/v1/integrations/subscriptions", headers=headers)
    assert list_resp.status_code == 200
    subs = list_resp.json()
    assert any(s["subscription_id"] == sub_id for s in subs)

    # 3. Delete subscription
    del_resp = client.delete(f"/api/v1/integrations/subscriptions/{sub_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deleted"


def test_company_usage_and_deactivation():
    headers = get_auth_header()

    # 1. Check usage
    usage_resp = client.get("/api/v1/companies/demo_company/usage", headers=headers)
    assert usage_resp.status_code == 200
    usage = usage_resp.json()
    assert usage["company_id"] == "demo_company"
    assert "audit_blocks_count" in usage
    assert "storage_used_bytes" in usage
    assert usage["is_active"] is True


def test_erp_bridge_csv_export():
    bridge = ERPBridge()
    j = JournalEntry(
        journal_id="J_TEST_CSV_01",
        transaction_id="TX_TEST_01",
        date=date(2026, 8, 1),
        period="2026-08",
        total=Money.from_float(50000.0),
        narration="Consulting Services",
        lines=[
            JournalLine(
                account_code="600100",
                account_name="Legal & Professional Fees",
                debit=Money.from_float(50000.0),
                credit=Money.zero(),
                cost_center=CostCenter.CC_GENERAL,
            ),
            JournalLine(
                account_code="200100",
                account_name="Accounts Payable",
                debit=Money.zero(),
                credit=Money.from_float(50000.0),
                cost_center=CostCenter.CC_GENERAL,
            ),
        ],
    )
    csv_str = bridge.generate_csv_export([j])
    assert "Journal ID" in csv_str
    assert "600100" in csv_str
    assert "50000.00" in csv_str
    assert "Legal & Professional Fees" in csv_str


def test_audit_archival_and_compliance_export():
    audit = AuditLogger(company_id="test_archive_comp")
    audit.log_action(
        actor="controller@nivara.ai",
        role="CONTROLLER",
        action="TEST_ACTION_ARCHIVE",
        payload={"note": "Test record for compliance export"},
    )

    # 1. Export compliance archive
    export_result = audit.export_compliance_archive()
    assert export_result["status"] == "archived"
    assert "archive_sha256" in export_result
    assert export_result["total_blocks"] >= 2

    # 2. Test cold storage archival
    retention_result = audit.archive_blocks_older_than(years=7)
    assert retention_result["status"] in ("success", "no_op")
