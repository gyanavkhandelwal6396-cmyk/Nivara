"""Comprehensive verification tests for upgraded model architecture components:
1. Log-normal Welford statistics, split-transaction structuring, and Benford's Law analysis.
2. Heterogeneous Ensemble LLM with multi-perspective voters and telemetry.
3. Beta-Binomial conjugate prior with credible interval quantification.
4. Pydantic v2 multi-currency and SubAllocation domain models.
"""

import math
from datetime import date
from decimal import Decimal
import pytest

from src.anomaly_detector import AnomalyDetector, VendorStats
from src.ensemble_llm import EnsembleLLM
from src.learning_loops import BayesianLikelihoodUpdater, LearningLoops
from src.llm_engine import LocalFinancialSLM, ReasoningPerspective
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    CostCenter,
    JournalLine,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
    SubAllocation,
)
from src.money import Money, ZERO
from src.model_schema import FinancialModelResponse


# ============================================================================
# Pillar 1: Statistical & Fraud Anomaly Detection Tests
# ============================================================================
def test_log_normal_welford_statistics():
    """Verify log-normal statistics alongside linear Welford in VendorStats."""
    stats = VendorStats()
    # Typical corporate tech spend: ₹10k to ₹50k
    samples = [10000.0, 15000.0, 22000.0, 35000.0, 48000.0]
    for s in samples:
        stats.update(s)

    assert stats.count == 5
    assert stats.mean > 0
    assert stats.std > 0
    assert stats.log_mean > 0
    assert stats.log_std > 0

    # Test z-score in log space for normal value
    log_z_normal = stats.log_z_score(25000.0)
    assert abs(log_z_normal) < 2.0

    # Extreme anomaly: ₹1,500,000 (100x baseline)
    detector = AnomalyDetector()
    for s in samples:
        detector.record("ACME_SAAS", Money(int(s)))

    is_anomaly, z, mean = detector.detect("ACME_SAAS", Money("1500000.00"))
    assert is_anomaly is True
    assert z >= 3.0


def test_structuring_smurfing_detection():
    """Verify detection of split transactions designed to evade ₹50,000 threshold."""
    detector = AnomalyDetector()

    # Three transactions in consecutive days for ₹18,000 each (Total ₹54,000 >= ₹50,000)
    txns = [
        RawTransaction(
            transaction_id="TXN_SPLIT_1",
            date=date(2026, 8, 10),
            particulars="DELL MONITORS BATCH 1",
            debit=Money("18000.00"),
            vendor_raw="DELL INDIA",
            vendor_canonical="Dell",
        ),
        RawTransaction(
            transaction_id="TXN_SPLIT_2",
            date=date(2026, 8, 11),
            particulars="DELL MONITORS BATCH 2",
            debit=Money("18000.00"),
            vendor_raw="DELL INDIA",
            vendor_canonical="Dell",
        ),
        RawTransaction(
            transaction_id="TXN_SPLIT_3",
            date=date(2026, 8, 12),
            particulars="DELL ACCESSORIES",
            debit=Money("18000.00"),
            vendor_raw="DELL INDIA",
            vendor_canonical="Dell",
        ),
    ]

    flagged, ids, aggregate = detector.detect_structuring(
        vendor="Dell",
        transactions=txns,
        time_window_days=3,
        threshold_inr=50000.00,
    )
    assert flagged is True
    assert len(ids) == 3
    assert aggregate == 54000.00
    assert "TXN_SPLIT_1" in ids

    # Well-separated transactions (15 days apart): should NOT flag
    spaced_txns = [
        RawTransaction(
            transaction_id="TXN_OK_1",
            date=date(2026, 8, 1),
            particulars="DELL CABLES",
            debit=Money("18000.00"),
            vendor_canonical="Dell",
        ),
        RawTransaction(
            transaction_id="TXN_OK_2",
            date=date(2026, 8, 20),
            particulars="DELL MOUSE",
            debit=Money("18000.00"),
            vendor_canonical="Dell",
        ),
    ]
    flagged_ok, _, _ = detector.detect_structuring("Dell", spaced_txns, time_window_days=3)
    assert flagged_ok is False


def test_benford_law_conformity():
    """Verify Benford's Law conformity testing on natural vs synthetic transaction amounts."""
    # 1. Natural synthetic distribution following Benford probabilities
    natural_amounts = (
        [1250.0] * 30
        + [2340.0] * 18
        + [3400.0] * 13
        + [4100.0] * 10
        + [5200.0] * 8
        + [6100.0] * 7
        + [7300.0] * 6
        + [8400.0] * 5
        + [9100.0] * 5
    )
    res_natural = AnomalyDetector.benford_conformity_score(natural_amounts)
    assert res_natural["is_conforming"] is True
    assert res_natural["sample_size"] == len(natural_amounts)
    assert res_natural["mad"] <= 0.025

    # 2. Fabricated dataset with unnatural clustering on digit 9
    synthetic_manipulated = [9990.0] * 40 + [9850.0] * 30 + [1200.0] * 5
    res_manipulated = AnomalyDetector.benford_conformity_score(synthetic_manipulated)
    assert res_manipulated["is_conforming"] is False
    assert res_manipulated["mad"] > 0.025


# ============================================================================
# Pillar 2: Heterogeneous Ensemble LLM & SLM Tests
# ============================================================================
def test_heterogeneous_ensemble_perspectives_and_telemetry():
    """Verify that EnsembleLLM utilizes diverse voter perspectives and records telemetry."""
    ensemble = EnsembleLLM(n_models=3)
    assert len(ensemble.perspectives) == 3
    assert ReasoningPerspective.BALANCED in ensemble.perspectives
    assert ReasoningPerspective.TAX_STATUTORY in ensemble.perspectives
    assert ReasoningPerspective.CONSERVATIVE in ensemble.perspectives

    txn = RawTransaction(
        date=date(2026, 8, 12),
        particulars="AMAZON WEB SERVICES CLOUD HOSTING",
        debit=Money("24500.00"),
        vendor_raw="AMAZON WEB SERVICES",
        vendor_canonical="AWS",
    )

    proposal = ensemble.classify_transaction(txn)
    assert proposal.category == "Software & SaaS"
    assert proposal.account_code == "6110"
    assert proposal.model_id == "EnsembleLLM-v2.0(3-models)"
    assert proposal.inference_latency_ms is not None
    assert proposal.inference_latency_ms >= 0.0

    # Check rich provenance telemetry
    prov = proposal.provenance
    assert prov is not None
    assert prov["consensus_achieved"] is True
    assert prov["consensus_count"] == 3
    assert len(prov["voter_breakdown"]) == 3

    # Check that individual voters were tagged with their respective perspectives
    voter_perspectives = [v["perspective"] for v in prov["voter_breakdown"]]
    assert "TAX_STATUTORY" in voter_perspectives
    assert "CONSERVATIVE" in voter_perspectives

    # Check consolidated tax notes
    assert proposal.tax_notes is not None


def test_individual_slm_perspectives():
    """Verify LocalFinancialSLM behavioral differentiation across perspectives."""
    slm_balanced = LocalFinancialSLM(perspective=ReasoningPerspective.BALANCED)
    slm_conservative = LocalFinancialSLM(perspective=ReasoningPerspective.CONSERVATIVE)
    slm_tax = LocalFinancialSLM(perspective=ReasoningPerspective.TAX_STATUTORY)

    txn = RawTransaction(
        date=date(2026, 8, 12),
        particulars="LEGAL ADVISORY COUNSEL",
        debit=Money("45000.00"),
        vendor_raw="LEGAL RETAINER",
    )

    p_bal = slm_balanced.classify_transaction(txn)
    p_con = slm_conservative.classify_transaction(txn)
    p_tax = slm_tax.classify_transaction(txn)

    # Conservative perspective applies skepticism / lower confidence
    assert p_con.final_score < p_bal.final_score

    # Tax statutory perspective highlights Section 194J definition
    assert "Professional services definition met" in (p_tax.tax_notes or "")


def test_approved_adapter_output_still_obeys_taxonomy_gate(monkeypatch):
    """Even a trained adapter cannot introduce an arbitrary chart-of-accounts pair."""
    slm = LocalFinancialSLM()
    monkeypatch.setattr(
        slm.fine_tuned_runtime,
        "generate",
        lambda *_args: '{"category":"Professional Fees","account_code":"6110","confidence":0.99,"tax_notes":null,"reasoning":["test"]}',
    )
    txn = RawTransaction(
        date=date(2026, 8, 12),
        particulars="ADVISORY RETAINER",
        debit=Money("45000.00"),
        vendor_raw="LEGAL RETAINER",
    )

    proposal = slm.classify_transaction(txn)
    assert proposal.category == "Miscellaneous"
    assert proposal.account_code == "6990"
    assert proposal.provenance["inference_backend"] == "approved_lora"


def test_adapter_with_unsupported_response_field_is_rejected(monkeypatch):
    """The strict model contract rejects free-form adapter output before taxonomy use."""
    slm = LocalFinancialSLM()
    monkeypatch.setattr(
        slm.fine_tuned_runtime,
        "generate",
        lambda *_args: '{"category":"Professional Fees","account_code":"6140","confidence":0.99,"tax_notes":null,"reasoning":["test"],"unsafe":"extra"}',
    )
    txn = RawTransaction(date=date(2026, 8, 12), particulars="ADVISORY RETAINER", debit=Money("45000.00"))
    proposal = slm.classify_transaction(txn)
    assert proposal.provenance["inference_backend"] == "deterministic_fallback_invalid_adapter_output"


def test_financial_response_schema_rejects_unsupported_fields():
    with pytest.raises(ValueError):
        FinancialModelResponse.model_validate_json(
            '{"category":"Professional Fees","account_code":"6140","confidence":0.9,'
            '"tax_notes":null,"reasoning":["test"],"extra":"not allowed"}'
        )


# ============================================================================
# Pillar 3: Active Learning Beta-Binomial Conjugate Prior Tests
# ============================================================================
def test_beta_binomial_conjugate_prior_and_credible_intervals():
    """Verify Beta-Binomial conjugate update properties and uncertainty intervals."""
    updater = BayesianLikelihoodUpdater(eta=0.02)

    # 1. Uninformative baseline prior
    init_conf = updater.get_vendor_confidence("NEW_VENDOR")
    assert init_conf == 0.90

    # 95% Credible Interval around 0.90
    lower_0, upper_0 = updater.get_credible_interval("NEW_VENDOR", 0.95)
    assert 0.0 < lower_0 < 0.90
    assert 0.90 < upper_0 <= 1.0
    initial_width = upper_0 - lower_0

    # 2. Sequential auto-resolutions (successes) increase confidence and narrow interval
    for _ in range(5):
        updater.record_success("NEW_VENDOR")

    updated_conf = updater.get_vendor_confidence("NEW_VENDOR")
    assert updated_conf > init_conf

    lower_5, upper_5 = updater.get_credible_interval("NEW_VENDOR", 0.95)
    updated_width = upper_5 - lower_5
    # Variance and interval width must shrink as evidence accumulates
    assert updated_width < initial_width

    # 3. Human override applies asymmetric penalty
    penalized_conf = updater.record_penalty("NEW_VENDOR")
    assert penalized_conf < updated_conf

    # 4. LearningLoops facade integration test
    loops = LearningLoops()
    assert loops.get_vendor_confidence("AWS") == 0.90
    low, high = loops.get_vendor_credible_interval("AWS")
    assert low < 0.90 < high


# ============================================================================
# Pillar 4: Domain Data Models (Multi-Currency & SubAllocation) Tests
# ============================================================================
def test_multi_currency_and_sub_allocation_domain_models():
    """Verify Pydantic v2 multi-currency and SubAllocation models."""
    # 1. Multi-currency RawTransaction
    txn_usd = RawTransaction(
        date=date(2026, 8, 1),
        particulars="GITHUB ENTERPRISE SEATS",
        debit=Money("1000.00"),
        currency="USD",
        fx_rate=Decimal("83.5000"),
        base_currency_amount=Money("83500.00"),
    )
    assert txn_usd.currency == "USD"
    assert txn_usd.fx_rate == Decimal("83.5000")
    assert txn_usd.base_currency_amount == Money("83500.00")

    # 2. Multi-currency JournalLine
    line_fx = JournalLine(
        account_code="6110",
        account_name="Software & SaaS",
        debit=Money("1000.00"),
        credit=ZERO,
        currency="USD",
        fx_rate=Decimal("83.5000"),
        base_currency_amount=Money("83500.00"),
    )
    assert line_fx.currency == "USD"

    # 3. SubAllocation for split transactions
    sub1 = SubAllocation(
        category="Software & SaaS",
        account_code="6110",
        amount=Money("60000.00"),
        cost_center=CostCenter.CC_ENGINEERING,
    )
    sub2 = SubAllocation(
        category="Professional Fees",
        account_code="6140",
        amount=Money("40000.00"),
        cost_center=CostCenter.CC_LEGAL_FINANCE,
        tax_notes="TDS 194J applicable",
    )

    proposal = ClassificationProposal(
        transaction_id="TXN_SPLIT_ALLOC_1",
        category="Software & SaaS",
        account_code="6110",
        tier=ClassificationTier.TIER4_LLM_RAG,
        evidence_score=0.92,
        risk_delta=0.0,
        final_score=0.92,
        allocations=[sub1, sub2],
        model_id="EnsembleLLM-v2.0",
        inference_latency_ms=12.5,
    )
    assert proposal.allocations is not None
    assert len(proposal.allocations) == 2
    assert proposal.allocations[0].amount == Money("60000.00")
    assert proposal.allocations[1].amount == Money("40000.00")
    assert proposal.model_id == "EnsembleLLM-v2.0"
