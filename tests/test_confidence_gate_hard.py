"""Tests for Confidence Gate Hard Decision Boundary & Anti-Bypass Protections."""

from datetime import date
from decimal import Decimal
import pytest

from src.confidence_gate import ConfidenceGate
from src.ensemble_llm import EnsembleLLM
from src.llm_engine import LocalFinancialSLM
from src.models import (
    ClassificationTier,
    EvidenceFactors,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
    RiskPenalties,
)
from src.money import Money


def test_confidence_gate_hard_conditions():
    """Verify: AUTO_RESOLVE only when S_final >= 0.85 AND delta_risk == 0.00 AND Amount < Rs 5,00,000."""
    gate = ConfidenceGate(threshold=0.85, high_value_limit=Money("500000.00"))

    txn_ok = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD",
        debit=Money("45000.00"),
    )

    factors_high = EvidenceFactors(
        f1_vendor_history=1.0,
        f2_sample_size=1.0,
        f3_semantic_similarity=0.95,
        f4_narration_fit=1.0,
        f5_amount_baseline=1.0,
        f6_payment_mode=0.95,
        f7_recurrence=1.0,
        f8_margin_gap=1.0,
        f9_tax_consistency=1.0,
        f10_override_rate=1.0,
        f11_batch_agreement=1.0,
    )
    risks_zero = RiskPenalties(novelty=0.0, anomaly=0.0, ambiguity=0.0, contradiction=0.0)

    # 1. Meets all 3 conditions -> AUTO_RESOLVED
    p1 = gate.score(txn_ok, factors_high, risks_zero, "Software & SaaS", "6110", ClassificationTier.TIER3_HEURISTIC)
    assert p1.status == ResolutionStatus.AUTO_RESOLVED
    assert p1.final_score >= 0.85

    # 2. Risk penalty present (delta_risk > 0) -> EXCEPTION_QUEUE
    risks_nonzero = RiskPenalties(novelty=0.15, anomaly=0.0, ambiguity=0.0, contradiction=0.0)
    p2 = gate.score(txn_ok, factors_high, risks_nonzero, "Software & SaaS", "6110", ClassificationTier.TIER3_HEURISTIC)
    assert p2.status == ResolutionStatus.EXCEPTION_QUEUE
    assert p2.risk_delta == 0.15

    # 3. High value (Amount >= 5,00,000) -> EXCEPTION_QUEUE
    txn_high_value = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD ENTERPRISE ANNUAL",
        debit=Money("650000.00"),
    )
    p3 = gate.score(txn_high_value, factors_high, risks_zero, "Software & SaaS", "6110", ClassificationTier.TIER3_HEURISTIC)
    assert p3.status == ResolutionStatus.EXCEPTION_QUEUE
    assert any("High-value" in w for w in p3.why_chosen)

    # 4. Low score (final < 0.85) -> EXCEPTION_QUEUE
    factors_low = EvidenceFactors(
        f1_vendor_history=0.5,
        f2_sample_size=0.0,
        f3_semantic_similarity=0.2,
        f4_narration_fit=0.4,
        f5_amount_baseline=0.5,
        f6_payment_mode=0.5,
        f7_recurrence=0.3,
        f8_margin_gap=0.5,
        f9_tax_consistency=0.5,
        f10_override_rate=0.5,
        f11_batch_agreement=0.5,
    )
    p4 = gate.score(txn_ok, factors_low, risks_zero, "Miscellaneous", "6990", ClassificationTier.TIER3_HEURISTIC)
    assert p4.status == ResolutionStatus.EXCEPTION_QUEUE


def test_slm_and_ensemble_cannot_bypass_confidence_gate():
    """Verify that neither LocalFinancialSLM nor EnsembleLLM can auto-resolve on their own."""
    slm = LocalFinancialSLM()
    ensemble = EnsembleLLM()

    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="LEGAL RETAINER ADVISORY SHARDUL AMARCHAND",
        debit=Money("35000.00"),
        vendor_raw="SHARDUL AMARCHAND",
    )

    p_slm = slm.classify_transaction(txn)
    assert p_slm.status == ResolutionStatus.EXCEPTION_QUEUE
    assert p_slm.tier == ClassificationTier.TIER4_LLM_RAG

    p_ens = ensemble.classify_transaction(txn)
    assert p_ens.status == ResolutionStatus.EXCEPTION_QUEUE
    assert p_ens.tier == ClassificationTier.TIER4_LLM_RAG
