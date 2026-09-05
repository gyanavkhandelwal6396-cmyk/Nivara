"""Tests for advanced pipeline: Hybrid RAG, Local SLM, CoVe, 3-Way Reconciliation, and Active Learning."""

from datetime import date
from decimal import Decimal
import pytest

from src.chain_of_verification import ChainOfVerification
from src.config import settings
from src.controller_agent import FinancialControllerAgent
from src.hybrid_rag import HybridRAG
from src.learning_loops import LearningLoops
from src.llm_engine import LocalFinancialSLM
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    JournalEntry,
    JournalLine,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money, ZERO
from src.nature_classifier import NatureClassifier
from src.reconciliation_engine import (
    GSTR2BRecord,
    InvoiceRecord,
    MatchStatus,
    ReconciliationEngine,
)


def test_hybrid_rag_dense_sparse_rrf():
    rag = HybridRAG()
    results = rag.retrieve("AWS Cloud infrastructure hosting", top_k=3)
    assert len(results) > 0
    top_doc = results[0]
    assert "rrf_score" in top_doc
    assert top_doc["rrf_score"] > 0.0

    # Add memory and retrieve
    rag.add_memory_entry({
        "transaction_id": "TEST_MEM_1",
        "counterparty": "KPMG India Tax Advisory",
        "canonical_vendor": "KPMG",
        "particulars": "STATUTORY AUDIT AND TAX ADVISORY",
        "category": "Professional Fees",
        "account_code": "6140",
    })
    kpmg_results = rag.retrieve("KPMG Tax Advisory fees", top_k=1)
    assert len(kpmg_results) > 0
    assert "KPMG" in kpmg_results[0]["text"]


def test_local_financial_slm():
    slm = LocalFinancialSLM()
    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="SHARDUL AMARCHAND LEGAL ADVISORY FEES",
        debit=Money("75000.00"),
        vendor_raw="SHARDUL AMARCHAND",
    )
    proposal = slm.classify_transaction(txn)
    assert proposal.category == "Professional Fees"
    assert proposal.account_code == "6140"
    assert proposal.tier == ClassificationTier.TIER4_LLM_RAG
    assert proposal.final_score >= 0.85
    assert len(proposal.why_chosen) > 0


def test_chain_of_verification_valid_and_invalid():
    cove = ChainOfVerification()
    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="AWS Cloud",
        debit=Money("5000.00"),
    )
    proposal = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Software & SaaS",
        account_code="6110",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )
    # Balanced journal
    j_lines = [
        JournalLine(account_code="6110", account_name="Software", debit=Money("5000.00"), credit=ZERO),
        JournalLine(account_code="1010", account_name="Bank", debit=ZERO, credit=Money("5000.00")),
    ]
    journal = JournalEntry(
        transaction_id=txn.transaction_id,
        date=txn.date,
        narration="AWS Cloud",
        lines=j_lines,
    )
    res = cove.verify(txn, proposal, journal)
    assert res.is_valid is True
    assert len(res.failed_checks) == 0

    # Invalid account code
    bad_proposal = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Invalid",
        account_code="9999",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
    )
    res_bad = cove.verify(txn, bad_proposal, journal)
    assert res_bad.is_valid is False
    assert len(res_bad.failed_checks) > 0


def test_nature_classifier_capex_vs_opex():
    classifier = NatureClassifier()

    # CapEx: Laptop above 50,000
    txn_capex = RawTransaction(
        date=date(2026, 8, 1),
        particulars="DELL WORKSTATION LAPTOP",
        debit=Money("75000.00"),
    )
    cat, code, note = classifier.classify(txn_capex)
    assert cat == "Fixed Assets"
    assert code == "1500"
    assert "CapEx" in note

    # OpEx: Laptop accessory below 50,000
    txn_opex = RawTransaction(
        date=date(2026, 8, 1),
        particulars="MONITOR STAND",
        debit=Money("3500.00"),
    )
    cat2, code2, note2 = classifier.classify(txn_opex)
    assert cat2 == "Miscellaneous"
    assert code2 == "6990"


def test_3way_reconciliation():
    engine = ReconciliationEngine()
    txn = RawTransaction(
        date=date(2026, 8, 5),
        particulars="AWS CLOUD INVOICE 12345",
        debit=Money("74210.00"),
    )
    inv = InvoiceRecord(
        invoice_number="INV-AWS-2026-08",
        gstin="29AAACA1234A1Z5",
        vendor_name="AWS Cloud",
        invoice_date=date(2026, 8, 4),
        total_amount=Money("74210.00"),
        tax_amount=Money("11320.00"),
    )
    gstr = GSTR2BRecord(
        invoice_number="INV-AWS-2026-08",
        supplier_gstin="29AAACA1234A1Z5",
        filing_period="2026-08",
        itc_available=True,
        taxable_value=Money("62890.00"),
        tax_amount=Money("11320.00"),
    )

    # Perfect match
    report = engine.reconcile_3way(txn, invoice=inv, gstr2b=gstr)
    assert report.status == MatchStatus.MATCHED
    assert report.variance.is_zero()

    # Micro variance within 1.00
    inv_micro = InvoiceRecord(
        invoice_number="INV-AWS-2026-08",
        gstin="29AAACA1234A1Z5",
        vendor_name="AWS Cloud",
        invoice_date=date(2026, 8, 4),
        total_amount=Money("74210.50"),
        tax_amount=Money("11320.00"),
    )
    report_micro = engine.reconcile_3way(txn, invoice=inv_micro, gstr2b=gstr)
    assert report_micro.status == MatchStatus.MICRO_VARIANCE

    # Missing invoice
    report_missing = engine.reconcile_3way(txn, invoice=None, gstr2b=gstr)
    assert report_missing.status == MatchStatus.MISSING_INVOICE


def test_bayesian_active_learning_loop():
    loop = LearningLoops()
    assert loop.get_vendor_confidence("AWS Cloud") == 0.90

    # Auto resolution increases confidence
    loop.record_auto_resolution("AWS Cloud")
    assert loop.get_vendor_confidence("AWS Cloud") > 0.90

    # Human override penalizes confidence and checks drift
    res = loop.record_human_override(
        transaction_id="TXN_OVERRIDE_1",
        counterparty="Unknown Vendor",
        canonical_vendor="Unknown Vendor",
        particulars="Legal consultation",
        original_category="Miscellaneous",
        corrected_category="Professional Fees",
        corrected_gl_code="6140",
    )
    assert res["calibrated_confidence"] < 0.90
    assert res["memory_indexed"] is True
    assert loop.get_rolling_accuracy() < 1.0
