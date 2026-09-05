"""Unit tests for compound split journal entries and cost centers."""

from datetime import date
from decimal import Decimal
from src.accounting_event import JournalDrafter
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    CostCenter,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money


def test_compound_journal_balanced():
    drafter = JournalDrafter()

    txn = RawTransaction(
        date=date(2026, 8, 15),
        particulars="AWS CLOUD EMEA INVOICE AUGUST 2026",
        debit=Money("118000.00"),
        payment_mode=PaymentMode.CORPORATE_CARD,
        vendor_canonical="AWS",
        cost_center=CostCenter.CC_ENGINEERING,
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

    # Base: ₹1,00,000 | GST 18%: ₹18,000 | TDS 10%: ₹10,000 | Net Bank: ₹1,08,000
    base = Money("100000.00")
    gst = Money("18000.00")
    tds = Money("10000.00")

    je = drafter.draft_compound_payment(
        txn=txn,
        proposal=proposal,
        base_amount=base,
        gst_input_tax=gst,
        tds_amount=tds,
        tds_section="194J",
        cost_center=CostCenter.CC_ENGINEERING,
    )

    assert len(je.lines) == 4
    # Check debits: 6110 (₹100k) + 1350 (₹18k) = ₹118k
    # Check credits: 2310 (₹10k) + 1010 (₹108k) = ₹118k
    total_dr = sum(l.debit.amount for l in je.lines)
    total_cr = sum(l.credit.amount for l in je.lines)
    assert total_dr == total_cr == Decimal("118000.00")
    assert all(l.cost_center == CostCenter.CC_ENGINEERING for l in je.lines)
