"""Unit and invariant tests for Nivara Autonomous Corporate Financial Controller."""

import pytest
from datetime import date
from decimal import Decimal

from src.money import Money, ZERO
from src.errors import (
    AccountingError,
    AuditIntegrityError,
    ConfidenceGateError,
    ImmutabilityError,
    TaxEngineError,
    TaxonomyError,
)
from src.config import settings
from src.models import (
    AccountType,
    ClassificationProposal,
    ClassificationTier,
    ControllerState,
    EvidenceFactors,
    JournalEntry,
    JournalLine,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
    RiskPenalties,
)
from src.taxonomy import taxonomy, Taxonomy
from src.vendor_normalizer import VendorNormalizer
from src.confidence_gate import ConfidenceGate
from src.tax_engine import TaxEngine
from src.accounting_event import JournalDrafter
from src.audit_logger import AuditLogger
from src.controller_agent import FinancialControllerAgent


def test_money_immutability_and_operations():
    m1 = Money("100.50")
    m2 = Money(50)
    m3 = Money(Decimal("25.255"))  # round half even -> 25.26

    assert str(m1) == "₹100.50"
    assert str(m3) == "₹25.26"
    assert (m1 + m2) == Money("150.50")
    assert (m1 - m2) == Money("50.50")
    assert (m2 * 2) == Money("100.00")
    assert (m2 / 2) == Money("25.00")
    assert abs(-m1) == m1
    assert m1 > m2
    assert m2 < m1
    assert m1 >= m1
    assert m1 <= m1
    assert not m1.is_zero()
    assert ZERO.is_zero()
    assert m1.is_positive()
    assert (-m1).is_negative()

    # Reject floats
    with pytest.raises(TypeError):
        Money(10.5)

    with pytest.raises(TypeError):
        _ = m1 + 10.5

    # Test immutability
    with pytest.raises(ImmutabilityError):
        m1._amount = Decimal("200.00")


def test_taxonomy_service():
    acc_bank = taxonomy.get("1010")
    assert acc_bank.name == "Bank - Current A/c"
    assert acc_bank.type == AccountType.ASSET

    assert taxonomy.exists("6110")
    assert not taxonomy.exists("9999")

    assert taxonomy.resolve_category("Software & SaaS") == "6110"
    assert taxonomy.resolve_category("Office Rent") == "6130"

    with pytest.raises(TaxonomyError):
        taxonomy.get("9999")

    with pytest.raises(TaxonomyError):
        taxonomy.resolve_category("NonExistentCategory")

    assert taxonomy.is_expense("6110")
    assert taxonomy.is_asset("1010")


def test_vendor_normalizer():
    norm = VendorNormalizer()
    assert norm.normalize("UPI-RZP*AWS CLOUD EMEA AUG 2026") == "AWS Cloud"
    assert norm.normalize("NEFT-WEWORK INDIA") == "Wework India"
    assert norm.normalize("SLACK TECHNOLOGIES") == "Slack"
    assert norm.normalize("UNKNOWN VENDOR XYZ SERVICES") == "Unknown Vendor Xyz Services"
    assert norm.normalize("") == "Unknown Vendor"

    # Test PII Redaction
    text = "Payment 4111222233334444 to account 123456789012 with IFSC HDFC0001234"
    redacted = norm.redact_pii(text)
    assert "[CARD]" in redacted
    assert "[ACCT]" in redacted
    assert "[IFSC]" in redacted


def test_confidence_gate():
    gate = ConfidenceGate(threshold=0.85, high_value_limit=Money("500000.00"))
    txn_normal = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS Subscription",
        debit=Money("5000.00"),
    )
    factors_high = EvidenceFactors(
        f1_vendor_history=0.95,
        f2_sample_size=0.90,
        f3_semantic_similarity=0.90,
        f4_narration_fit=0.90,
        f5_amount_baseline=0.85,
        f6_payment_mode=0.90,
        f7_recurrence=0.90,
        f8_margin_gap=0.90,
        f9_tax_consistency=1.00,
        f10_override_rate=1.00,
        f11_batch_agreement=0.90,
    )
    risks_zero = RiskPenalties()

    proposal = gate.score(
        txn=txn_normal,
        factors=factors_high,
        risks=risks_zero,
        category="Software & SaaS",
        account_code="6110",
        tier=ClassificationTier.TIER3_HEURISTIC,
    )
    assert proposal.status == ResolutionStatus.AUTO_RESOLVED
    assert proposal.final_score >= 0.85

    # High value transaction exceeds limit
    txn_high = RawTransaction(
        date=date(2026, 8, 1),
        particulars="Salary",
        debit=Money("600000.00"),
    )
    proposal_high = gate.score(
        txn=txn_high,
        factors=factors_high,
        risks=risks_zero,
        category="Salaries",
        account_code="6100",
        tier=ClassificationTier.TIER3_HEURISTIC,
    )
    assert proposal_high.status == ResolutionStatus.EXCEPTION_QUEUE


def test_tax_engine_tds():
    engine = TaxEngine()
    txn_prof = RawTransaction(
        date=date(2026, 8, 1),
        particulars="Legal Advice",
        debit=Money("50000.00"),
        vendor_raw="LEGAL_COUNSEL",
    )
    tds_amt, sec, note = engine.assess_tds(txn_prof, "Professional Fees")
    assert tds_amt == Money("5000.00")  # 10% of 50k
    assert sec == "194J"

    txn_rent = RawTransaction(
        date=date(2026, 8, 1),
        particulars="Office Rent",
        debit=Money("100000.00"),
        vendor_raw="LANDLORD_X",
    )
    tds_rent, sec_rent, _ = engine.assess_tds(txn_rent, "Office Rent")
    assert tds_rent == ZERO  # 100k < 240k threshold


def test_journal_entry_invariants():
    # Balanced journal
    line1 = JournalLine(
        account_code="6110",
        account_name="Software & Cloud Subscriptions",
        debit=Money("100.00"),
        credit=ZERO,
    )
    line2 = JournalLine(
        account_code="1010",
        account_name="Bank - Current A/c",
        debit=ZERO,
        credit=Money("100.00"),
    )
    je = JournalEntry(
        transaction_id="TXN_TEST",
        date=date(2026, 8, 1),
        narration="Test",
        lines=[line1, line2],
    )
    assert je.total == Money("100.00")

    # Unbalanced journal raises AccountingError
    line_unbal = JournalLine(
        account_code="1010",
        account_name="Bank - Current A/c",
        debit=ZERO,
        credit=Money("90.00"),
    )
    with pytest.raises(AccountingError):
        JournalEntry(
            transaction_id="TXN_TEST_2",
            date=date(2026, 8, 1),
            narration="Unbalanced",
            lines=[line1, line_unbal],
        )

    # Double-sided line raises AccountingError
    with pytest.raises(AccountingError):
        JournalLine(
            account_code="1010",
            account_name="Bank",
            debit=Money("10.00"),
            credit=Money("10.00"),
        )


def test_audit_logger_integrity(tmp_path):
    db_file = str(tmp_path / "test_audit.db")
    logger = AuditLogger(company_id="test_co", db_path=db_file)

    block1 = logger.log(
        actor="TEST_ACTOR",
        role="TESTER",
        action="TEST_ACTION",
        payload={"key": "val"},
        transaction_id="TXN_1",
    )
    assert block1.block_id == 1
    assert logger.verify_chain() is True


def test_controller_agent_month_end(tmp_path):
    agent = FinancialControllerAgent(company_id="test_month_end")
    sample_txns = [
        RawTransaction(
            date=date(2026, 8, 5),
            particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026",
            debit=Money("74210.00"),
            payment_mode=PaymentMode.UPI,
            vendor_raw="AWS CLOUD EMEA",
        ),
        RawTransaction(
            date=date(2026, 8, 12),
            particulars="NEFT-OFFICE RENT AUG WEWORK",
            debit=Money("185000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="WEWORK INDIA",
        ),
        RawTransaction(
            date=date(2026, 8, 20),
            particulars="SALARY PAYROLL AUGUST 2026",
            debit=Money("1250000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="INTERNAL PAYROLL",
        ),
        RawTransaction(
            date=date(2026, 8, 25),
            particulars="UNKNOWN VENDOR XYZ SERVICES",
            debit=Money("45000.00"),
            payment_mode=PaymentMode.UPI,
            vendor_raw="XYZ SERVICES",
        ),
    ]
    result = agent.run_month_end("2026-08", sample_txns)
    assert result["period"] == "2026-08"
    assert result["state"] == ControllerState.READY_FOR_CERTIFICATION.value
    assert result["auto_resolved_count"] == 2
    assert result["exceptions_count"] == 2
    assert result["audit_chain_ok"] is True
