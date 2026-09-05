"""Unit tests for statutory compliance: Form 26Q quarterly TDS returns & Form 16A."""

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
from src.statutory_compliance import StatutoryComplianceEngine


def test_form_26q_and_form_16a():
    drafter = JournalDrafter()
    compliance = StatutoryComplianceEngine()

    txn = RawTransaction(
        date=date(2026, 8, 18),
        particulars="SHARDUL AMARCHAND CORP TAX RETAINER",
        debit=Money("75000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_raw="SHARDUL AMARCHAND",
    )

    proposal = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Professional Fees",
        account_code="6140",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )

    # 10% TDS under 194J = ₹7,500
    je = drafter.draft_payment(txn, proposal, tds_amount=Money("7500.00"), tds_section="194J")
    je.posted = True
    je.period = "2026-08"

    # Generate Form 26Q
    report_26q = compliance.generate_form_26q([je], period="2026-08")
    assert report_26q["total_records"] == 1
    assert report_26q["by_section"]["194J"] == "7500.00"
    assert report_26q["total_tds_payable"] == "7500.00"

    # Generate Form 16A
    certs = compliance.generate_form_16a_certificates([je], period="2026-08")
    assert len(certs) == 1
    assert certs[0].total_tds == Money("7500.00")
    assert certs[0].section == "194J"
