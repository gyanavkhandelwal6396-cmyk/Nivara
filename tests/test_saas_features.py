"""Unit tests for Ensemble LLM and FastAPI SaaS endpoints."""

from datetime import date
import pytest
from src.ensemble_llm import EnsembleLLM
from src.hybrid_rag import HybridRAG
from src.models import PaymentMode, RawTransaction
from src.money import Money

try:
    from fastapi.testclient import TestClient
    from api.app import app
    HAS_TESTCLIENT = True
except ImportError:
    HAS_TESTCLIENT = False


def test_ensemble_llm_voting():
    rag = HybridRAG()
    ensemble = EnsembleLLM(rag=rag, n_models=3, agreement_threshold=2)

    txn = RawTransaction(
        date=date(2026, 8, 15),
        particulars="NOTION LABS WORKSPACE SUBSCRIPTION",
        debit=Money("1500.00"),
        payment_mode=PaymentMode.CORPORATE_CARD,
        vendor_raw="NOTION LABS",
    )

    proposal = ensemble.classify_transaction(txn)
    assert proposal.category in ("Software & SaaS", "Miscellaneous")
    assert len(proposal.why_chosen) > 0


@pytest.mark.skipif(not HAS_TESTCLIENT, reason="fastapi TestClient / httpx not installed")
def test_fastapi_endpoints():
    client = TestClient(app)

    # Health check (public)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"

    headers = {"X-API-Key": "nivara-demo-key-2026"}

    # Ingest transaction (authenticated)
    payload = [{
        "date": "2026-08-05",
        "particulars": "UPI-RZP*AWS CLOUD EMEA AUG 2026",
        "debit": "74210.00",
        "credit": "0.00",
        "payment_mode": "UPI",
        "vendor_raw": "AWS CLOUD EMEA",
    }]
    res = client.post("/api/v1/transactions/ingest", json=payload, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ingested"
    assert data["count"] == 1

    # Verify audit chain endpoint (authenticated)
    res = client.get("/api/v1/audit/verify", headers=headers)
    assert res.status_code == 200
    assert "integrity" in res.json()

