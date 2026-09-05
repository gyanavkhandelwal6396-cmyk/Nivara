"""Tests for efficiency optimizations and production enhancements:
1. Incremental RAG indexing (BM25 + TF-IDF dense)
2. Audit Logger batch insertion and SHA-256 chain verification
3. Tier 1 Learned Classification via Bayesian priors and historical memory
4. Dynamic PID threshold feedback loop to Confidence Gate
5. Expanded Heuristics and Vendor Normalization
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest

from src.audit_logger import AuditLogger
from src.controller_agent import FinancialControllerAgent
from src.hybrid_rag import BM25Retriever, HybridRAG, TFIDFDenseRetriever
from src.models import (
    ClassificationTier,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money
from src.vendor_normalizer import VendorNormalizer


def test_incremental_rag_indexing(tmp_path):
    db_file = tmp_path / "test_rag.db"
    rag = HybridRAG(db_path=db_file)
    initial_count = len(rag.documents)

    # Test incremental addition
    mem = {
        "transaction_id": "TXN_INC_1",
        "counterparty": "ZOHO CORP INDIA",
        "canonical_vendor": "Zoho",
        "particulars": "ZOHO ONE SUBSCRIPTION ANNUAL",
        "category": "Software & SaaS",
        "account_code": "6110",
    }
    rag.add_memory_entry(mem)

    assert len(rag.documents) == initial_count + 1
    assert rag.documents[-1]["canonical_vendor"] == "Zoho"

    # Query using incremental index
    results = rag.retrieve("Zoho one subscription", top_k=1)
    assert len(results) == 1
    assert "Zoho" in results[0]["canonical_vendor"]
    assert results[0]["rrf_score"] > 0.0


def test_audit_logger_batch_logging(tmp_path):
    cid = f"test_batch_{uuid4().hex[:8]}"
    db_file = str(tmp_path / f"audit_{cid}.db")
    audit = AuditLogger(company_id=cid, db_path=db_file)

    entries = [
        {
            "actor": "CONTROLLER_AGENT",
            "role": "BATCH_WORKER",
            "action": f"PROCESS_ITEM_{i}",
            "transaction_id": f"TXN_{i}",
            "payload": {"item_index": i, "status": "OK"},
        }
        for i in range(10)
    ]

    blocks = audit.log_batch(entries)
    assert len(blocks) == 10
    assert blocks[0].block_id == 1
    assert blocks[-1].block_id == 10

    # Verify cryptographic chain is 100% valid
    assert audit.verify_chain() is True


def test_tier1_learned_classification(tmp_path):
    cid = f"test_tier1_{uuid4().hex[:8]}"
    agent = FinancialControllerAgent(company_id=cid)

    # Train learning loops with a vendor
    vendor_name = "Freshworks"
    for _ in range(5):
        agent.learning.record_auto_resolution(
            vendor=vendor_name,
            category="Software & SaaS",
            payment_mode="NEFT",
            amount=Money("15000.00"),
        )

    # Add verified historical memory to RAG
    agent.rag.add_memory_entry({
        "transaction_id": "TXN_LEARNED_REF",
        "counterparty": "FRESHWORKS TECHNOLOGIES",
        "canonical_vendor": vendor_name,
        "particulars": "FRESHWORKS CRM ANNUAL LICENSE",
        "category": "Software & SaaS",
        "account_code": "6110",
    })

    # Ingest a new transaction from the same vendor
    txn = RawTransaction(
        date=date(2026, 8, 15),
        particulars="FRESHWORKS CRM RENEWAL",
        debit=Money("15000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_raw="FRESHWORKS",
    )

    result = agent.run_month_end("2026-08", [txn])
    assert result["auto_resolved_count"] == 1
    prop = agent.proposals[0]
    assert prop.tier == ClassificationTier.TIER1_LEARNED
    assert prop.category == "Software & SaaS"
    assert prop.status == ResolutionStatus.AUTO_RESOLVED
    assert "Tier 1 Learned" in prop.why_chosen[0]


def test_dynamic_pid_gate_feedback():
    agent = FinancialControllerAgent(company_id=f"test_pid_{uuid4().hex[:8]}")
    initial_threshold = agent.gate.threshold

    # Simulate human overrides to trigger PID error tightening
    for i in range(5):
        agent.learning.loop5_pid.record_decision(is_correct=False)

    calibrated = agent.learning.loop5_pid.current_threshold
    assert calibrated > initial_threshold  # Gate tightened due to error rate

    # Run month end and verify gate synced
    agent.run_month_end("2026-08", [])
    assert agent.gate.threshold == calibrated


def test_expanded_vendor_normalization_and_heuristics():
    norm = VendorNormalizer()
    assert norm.normalize("UPI-RZP*FRESHWORKS TECH") == "Freshworks"
    assert norm.normalize("NEFT-MAKEMYTRIP INDIA PVT LTD") == "MakeMyTrip"
    assert norm.normalize("PAYTM PAYMENT GATEWAY") == "Paytm"

    agent = FinancialControllerAgent(company_id=f"test_heur_{uuid4().hex[:8]}")

    # Test Marketing heuristic
    txn_mkt = RawTransaction(
        date=date(2026, 8, 1),
        particulars="GOOGLE ADS PROMOTION CAMPAIGN",
        debit=Money("25000.00"),
    )
    cat, gl = agent._heuristic_classify(txn_mkt)
    assert cat == "Marketing"
    assert gl == "6120"

    # Test Travel heuristic
    txn_trv = RawTransaction(
        date=date(2026, 8, 2),
        particulars="MAKEMYTRIP FLIGHT TICKETS",
        debit=Money("12000.00"),
    )
    cat, gl = agent._heuristic_classify(txn_trv)
    assert cat == "Travel"
    assert gl == "6150"
