"""Tests for tenant-scoped model artifact integrity and promotion controls."""

import sqlite3

import pytest

from src.model_governance import (
    CandidateRegistration,
    EvaluationRegistration,
    ModelGovernanceStore,
    PromotionApproval,
)
from src.model_schema import financial_response_json_schema


DATASET_HASH = "a" * 64


def candidate_manifest(tenant="tenant_model"):
    return {
        "status": "candidate",
        "tenant_id": tenant,
        "base_model": "local/test-model",
        "dataset_sha256": DATASET_HASH,
        "human_override_only": True,
        "split_strategy": "vendor_holdout_all_time_periods",
        "target_schema": financial_response_json_schema(),
    }


def evaluation_report(tenant="tenant_model"):
    return {
        "tenant_id": tenant,
        "base_model": "local/test-model",
        "dataset_sha256": DATASET_HASH,
        "split_strategy": "vendor_holdout_all_time_periods",
        "schema_enforced": True,
        "exact_match_accuracy": 0.96,
        "category_accuracy": 0.96,
        "gl_code_accuracy": 0.96,
        "valid_json_rate": 1.0,
        "taxonomy_valid_rate": 1.0,
        "unknown_vendor_accuracy": 0.91,
        "time_period_accuracy": 0.91,
        "adversarial_exact_match_accuracy": 0.91,
        "examples": 24,
        "time_period_examples": 24,
        "adversarial_examples": 5,
        "per_category": {
            "Professional Fees": {
                "examples": 24,
                "category_accuracy": 0.96,
                "gl_code_accuracy": 0.96,
                "exact_match_accuracy": 0.96,
            }
        },
    }


def test_governed_promotion_is_tenant_scoped_and_auditable(tmp_path):
    store = ModelGovernanceStore("tenant_model", base_dir=tmp_path)
    candidate = store.register_candidate(
        CandidateRegistration(candidate_id="candidate_v1", manifest=candidate_manifest()), "admin@example.test"
    )
    assert candidate["adapter_present"] is False

    evaluation = store.register_evaluation(
        EvaluationRegistration(candidate_id="candidate_v1", report=evaluation_report()), "admin@example.test"
    )
    (store.root / "candidates" / "candidate_v1").mkdir(parents=True)
    promoted = store.promote(
        PromotionApproval(
            candidate_id="candidate_v1",
            evaluation_id=evaluation["event_id"],
            approval_id="MRC-2026-001",
            rollback_target="deterministic",
        ),
        "admin@example.test",
    )

    assert promoted["model_version"].startswith("lora-")
    status = store.status()
    assert status["integrity"]["verified"] is True
    assert status["registry_integrity"]["verified"] is True
    assert status["registry"]["tenant_id"] == "tenant_model"
    assert status["registry"]["approval_id"] == "MRC-2026-001"
    assert status["registry"]["rollback_target"] == "deterministic"


def test_evaluation_must_match_candidate_dataset_hash(tmp_path):
    store = ModelGovernanceStore("tenant_model", base_dir=tmp_path)
    store.register_candidate(CandidateRegistration(candidate_id="candidate_v1", manifest=candidate_manifest()), "admin@example.test")
    invalid_report = evaluation_report()
    invalid_report["dataset_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="dataset hash"):
        store.register_evaluation(
            EvaluationRegistration(candidate_id="candidate_v1", report=invalid_report), "admin@example.test"
        )


def test_model_governance_hash_chain_detects_tampering(tmp_path):
    store = ModelGovernanceStore("tenant_model", base_dir=tmp_path)
    store.register_candidate(CandidateRegistration(candidate_id="candidate_v1", manifest=candidate_manifest()), "admin@example.test")
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE model_governance_events SET event_hash = ? WHERE sequence = 1", ("0" * 64,))
        conn.commit()
    assert store.integrity()["verified"] is False


def test_model_status_is_admin_only(client, admin_headers):
    assert client.get("/api/v1/learning/model-status").status_code in (401, 403)
    response = client.get("/api/v1/learning/model-status", headers=admin_headers)
    assert response.status_code == 200
    assert "integrity" in response.json()
