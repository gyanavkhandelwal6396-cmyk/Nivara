"""Verification for supervised-training dataset governance."""

import json

import pytest

from src.training_data import TrainingExampleStore


def test_reviewed_correction_is_redacted_and_exportable(tmp_path):
    store = TrainingExampleStore("tenant_01", base_dir=tmp_path)
    stored = store.record_human_correction(
        transaction_id="TXN-123456789",
        particulars="Consulting invoice for jane@example.com PAN ABCDE1234F ref 1234567890",
        payment_mode="NEFT",
        corrected_category="Professional Fees",
        corrected_gl_code="6140",
    )

    user_message = stored["messages"][1]["content"]
    assert "jane@example.com" not in user_message
    assert "ABCDE1234F" not in user_message
    assert "1234567890" not in user_message
    assert "[EMAIL]" in user_message
    assert store.stats()["examples"] == 1

    exported = store.export_jsonl()
    target = json.loads(json.loads(exported)["messages"][-1]["content"])
    assert target == {
        "category": "Professional Fees",
        "account_code": "6140",
        "confidence": 1.0,
        "tax_notes": None,
        "reasoning": ["Human-reviewed correction."],
    }
    assert stored["tenant_id"] == "tenant_01"
    assert len(stored["split_metadata"]["vendor_key"]) == 16


def test_training_store_rejects_unsafe_tenant_path(tmp_path):
    with pytest.raises(ValueError):
        TrainingExampleStore("../../other", base_dir=tmp_path)


def test_training_store_rejects_unsupported_target_pair(tmp_path):
    store = TrainingExampleStore("tenant_01", base_dir=tmp_path)
    with pytest.raises(ValueError):
        store.record_human_correction(
            transaction_id="TXN-1",
            particulars="Unknown classification",
            payment_mode="NEFT",
            corrected_category="Professional Fees",
            corrected_gl_code="6110",
        )


def test_learning_export_is_admin_only(client, admin_headers):
    blocked = client.get("/api/v1/learning/training-dataset")
    assert blocked.status_code in (401, 403)

    status = client.get("/api/v1/learning/training-dataset", headers=admin_headers)
    assert status.status_code == 200
    assert "examples" in status.json()

    export = client.get("/api/v1/learning/training-dataset/export", headers=admin_headers)
    assert export.status_code == 200
    assert export.headers["cache-control"] == "no-store"


def test_public_registration_cannot_join_existing_tenant(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Uninvited User",
            "email": "uninvited@example.test",
            "password": "ValidPassword2026!",
            "role": "CFO",
            "company_id": "demo_company",
        },
    )
    assert response.status_code == 409


def test_public_registration_rejects_unsafe_tenant_identifier(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Unsafe Tenant",
            "email": "unsafe@example.test",
            "password": "ValidPassword2026!",
            "role": "CFO",
            "company_id": "../../escape",
        },
    )
    assert response.status_code == 422
