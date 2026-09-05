"""Unit tests for duplicate transaction detection module."""

from datetime import date
from src.duplicate_detector import DuplicateDetector
from src.models import PaymentMode, RawTransaction
from src.money import Money


def test_duplicate_detector_exact_and_near_date():
    detector = DuplicateDetector(date_window_days=1)

    t1 = RawTransaction(
        date=date(2026, 8, 10),
        particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026",
        debit=Money("74210.00"),
        payment_mode=PaymentMode.UPI,
        vendor_canonical="AWS",
    )
    # Duplicate 1 day later with same vendor & amount
    t2 = RawTransaction(
        date=date(2026, 8, 11),
        particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026 (RETRY)",
        debit=Money("74210.00"),
        payment_mode=PaymentMode.UPI,
        vendor_canonical="AWS",
    )
    # Different transaction
    t3 = RawTransaction(
        date=date(2026, 8, 10),
        particulars="OFFICE RENT",
        debit=Money("185000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_canonical="WEWORK",
    )

    groups, flagged_ids = detector.detect_duplicates([t1, t2, t3])
    assert len(groups) == 1
    assert groups[0].anchor.transaction_id == t1.transaction_id
    assert groups[0].duplicates[0].transaction_id == t2.transaction_id
    assert t2.transaction_id in flagged_ids
    assert t1.transaction_id not in flagged_ids
    assert t3.transaction_id not in flagged_ids


def test_no_duplicates():
    detector = DuplicateDetector(date_window_days=1)
    t1 = RawTransaction(
        date=date(2026, 8, 10),
        particulars="AWS INVOICE 1",
        debit=Money("5000.00"),
        payment_mode=PaymentMode.UPI,
        vendor_canonical="AWS",
    )
    t2 = RawTransaction(
        date=date(2026, 8, 20),  # 10 days later
        particulars="AWS INVOICE 2",
        debit=Money("5000.00"),
        payment_mode=PaymentMode.UPI,
        vendor_canonical="AWS",
    )

    groups, flagged_ids = detector.detect_duplicates([t1, t2])
    assert len(groups) == 0
    assert len(flagged_ids) == 0
