"""Tests for CoVe post-gate adversarial validation integration."""

from datetime import date
from decimal import Decimal
import pytest
from src.chain_of_verification import ChainOfVerification
from src.controller_agent import FinancialControllerAgent
from src.models import ClassificationProposal, ClassificationTier, PaymentMode, RawTransaction, ResolutionStatus
from src.money import Money


def test_cove_catches_invalid_taxonomy_proposal():
    cove = ChainOfVerification()
    txn = RawTransaction(
        date=date(2026, 8, 1),
        particulars="TEST VENDOR",
        debit=Money("10000.00"),
    )
    bad_proposal = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Invalid Category",
        account_code="9999",  # Non-existent GL code
        tier=ClassificationTier.TIER4_LLM_RAG,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )

    res = cove.verify(txn, bad_proposal)
    assert res.is_valid is False
    assert len(res.failed_checks) > 0
    assert any("not found in taxonomy" in f for f in res.failed_checks)
