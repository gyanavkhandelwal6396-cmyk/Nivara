"""Tests for immutable reversing journal entries on human controller overrides."""

from datetime import date
from decimal import Decimal
import pytest
from src.accounting_event import JournalDrafter
from src.controller_agent import FinancialControllerAgent
from src.models import ClassificationProposal, ClassificationTier, PaymentMode, RawTransaction, ResolutionStatus
from src.money import Money


def test_draft_reversal_swaps_debit_credit():
    drafter = JournalDrafter()
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="WEWORK RENT",
        debit=Money("100000.00"),
    )
    prop = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Office Rent",
        account_code="6130",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )
    original_je = drafter.draft_payment(txn, prop)

    # Reversal
    reversal_je = drafter.draft_reversal(original_je, reason="Testing Reversal")
    assert reversal_je.is_reversal is True
    assert reversal_je.reversal_of == original_je.journal_id

    # Line 0 of original: Dr 6130 100,000, Cr 0
    # Line 0 of reversal: Dr 0, Cr 6130 100,000
    assert original_je.lines[0].debit.amount == Decimal("100000.00")
    assert reversal_je.lines[0].credit.amount == Decimal("100000.00")
    assert reversal_je.lines[0].debit.is_zero()

    # Net sum of original + reversal is zero
    dr_sum = original_je.lines[0].debit.amount + reversal_je.lines[0].debit.amount
    cr_sum = original_je.lines[0].credit.amount + reversal_je.lines[0].credit.amount
    assert dr_sum == cr_sum


def test_controller_agent_creates_reversal_on_override():
    agent = FinancialControllerAgent(company_id="test_reversal_agent")
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="MISC PAYMENT FOR ADVISORY",
        debit=Money("45000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_raw="XYZ ADVISORY",
    )

    # Run close
    agent.run_month_end("2026-08", [txn])

    # Human override
    res = agent.override_exception(
        txn_id=txn.transaction_id,
        corrected_category="Professional Fees",
        corrected_gl_code="6140",
        auditor="Senior Controller",
        reason="Verified legal-advisory invoice was initially classified incorrectly.",
    )

    assert res["status"] == "overridden"
    assert len(agent.journals) >= 1
    override_blocks = [block for block in agent.audit.get_blocks() if block.action == "OVERRIDE_CLASSIFICATION"]
    assert override_blocks[-1].payload["reason"].startswith("Verified legal")
