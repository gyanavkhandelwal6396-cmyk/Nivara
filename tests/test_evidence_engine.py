"""Tests for 11-Factor Deterministic Evidence Scoring Engine and Exact Piecewise Formulations."""

from datetime import date
from decimal import Decimal
import pytest

from src.models import EvidenceFactors, PaymentMode, RawTransaction
from src.money import Money
from src.multi_signal_scorer import MultiSignalScorer


def test_11_factors_weights_sum_to_one():
    """Verify that all 11 factor weights sum exactly to 1.00."""
    factors = EvidenceFactors(
        f1_vendor_history=1.0,
        f2_sample_size=1.0,
        f3_semantic_similarity=1.0,
        f4_narration_fit=1.0,
        f5_amount_baseline=1.0,
        f6_payment_mode=1.0,
        f7_recurrence=1.0,
        f8_margin_gap=1.0,
        f9_tax_consistency=1.0,
        f10_override_rate=1.0,
        f11_batch_agreement=1.0,
    )
    score = factors.weighted_score()
    assert abs(score - 1.0) < 1e-6


def test_piecewise_vendor_history_f1():
    scorer = MultiSignalScorer()
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD COMPUTING",
        debit=Money("25000.00"),
        vendor_raw="AWS",
    )

    # Known vendor with >= 5 sample size
    f_known_5 = scorer.score(txn, category="Software & SaaS", is_known_vendor=True, historical_sample_size=5)
    assert f_known_5.f1_vendor_history == 1.00
    assert f_known_5.f2_sample_size == 1.00

    # Known vendor with 2 samples
    f_known_2 = scorer.score(txn, category="Software & SaaS", is_known_vendor=True, historical_sample_size=2)
    assert f_known_2.f1_vendor_history == 0.70
    assert f_known_2.f2_sample_size == 0.40

    # Unknown vendor
    f_unknown = scorer.score(txn, category="Miscellaneous", is_known_vendor=False, historical_sample_size=0)
    assert f_unknown.f1_vendor_history == 0.00
    assert f_unknown.f2_sample_size == 0.00


def test_piecewise_payment_modes_f6():
    scorer = MultiSignalScorer()

    def get_f6(mode: PaymentMode) -> float:
        t = RawTransaction(
            date=date(2026, 8, 1),
            particulars="TEST PAYMENT",
            debit=Money("1000.00"),
            payment_mode=mode,
        )
        return scorer.score(t).f6_payment_mode

    assert get_f6(PaymentMode.NEFT) == 0.95
    assert get_f6(PaymentMode.RTGS) == 0.95
    assert get_f6(PaymentMode.CORPORATE_CARD) == 0.90
    assert get_f6(PaymentMode.UPI) == 0.80
    assert get_f6(PaymentMode.IMPS) == 0.60
    assert get_f6(PaymentMode.CHEQUE) == 0.60
    assert get_f6(PaymentMode.CASH) == 0.40
    assert get_f6(PaymentMode.OTHER) == 0.50


def test_piecewise_amount_baseline_f5():
    scorer = MultiSignalScorer()
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD",
        debit=Money("10000.00"),
        vendor_raw="AWS",
    )

    # Exactly at mean
    f_perfect = scorer.score(txn, is_known_vendor=True, vendor_mean=10000.0, vendor_std=1000.0)
    assert f_perfect.f5_amount_baseline == 1.00

    # 1 std deviation away
    f_1std = scorer.score(txn, is_known_vendor=True, vendor_mean=11000.0, vendor_std=1000.0)
    assert abs(f_1std.f5_amount_baseline - 0.6667) < 0.01

    # > 3 std deviations away
    f_far = scorer.score(txn, is_known_vendor=True, vendor_mean=20000.0, vendor_std=1000.0)
    assert f_far.f5_amount_baseline == 0.00
