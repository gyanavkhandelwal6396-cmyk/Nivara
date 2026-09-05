"""Tests for Cryptographic SHA-256 Audit Chain Verification as First-Class Close Control."""

from datetime import date
from decimal import Decimal
import pytest

from src.accounting_event import JournalDrafter
from src.audit_logger import AuditLogger, compute_journal_hash
from src.controller_agent import FinancialControllerAgent
from src.errors import AuditIntegrityError
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    JournalEntry,
    JournalLine,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money


def test_journal_line_level_hash():
    drafter = JournalDrafter()
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD",
        debit=Money("5000.00"),
    )
    prop = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Software & SaaS",
        account_code="6110",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )
    je = drafter.draft_payment(txn, prop)
    h1 = compute_journal_hash(je)
    assert len(h1) == 64  # Valid SHA-256 hex string

    # Same journal entry object generates identical deterministic hash
    assert compute_journal_hash(je) == h1

    # Different transaction amount produces different hash
    txn2 = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD",
        debit=Money("9000.00"),
    )
    je2 = drafter.draft_payment(txn2, prop)
    h2 = compute_journal_hash(je2)
    assert h1 != h2


def test_audit_chain_tampering_caught_by_close_controls():
    from uuid import uuid4
    cid = f"test_tamper_{uuid4().hex[:8]}"
    agent = FinancialControllerAgent(company_id=cid)

    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="AWS CLOUD",
        debit=Money("5000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_raw="AWS",
    )
    agent.run_month_end("2026-08", [txn])
    assert agent.audit.verify_chain() is True

    # Tamper with the database directly
    with agent.audit._get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE audit_blocks SET payload = '{\"tampered\": true}' WHERE block_id = 1")
        conn.commit()

    # Close controls or verify_chain must detect tampering and raise AuditIntegrityError
    with pytest.raises(AuditIntegrityError):
        agent.audit.verify_chain()
