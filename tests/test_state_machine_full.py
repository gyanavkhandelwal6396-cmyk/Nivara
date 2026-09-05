"""Comprehensive tests for the full 16-state autonomous close machine and state guards."""

from datetime import date
from decimal import Decimal
import pytest

from src.controller_agent import FinancialControllerAgent
from src.errors import ControllerStateError, PeriodLockError
from src.models import ControllerState, PaymentMode, RawTransaction
from src.money import Money


def test_full_16_state_autonomous_lifecycle():
    agent = FinancialControllerAgent(company_id="test_16_states")

    txns = [
        RawTransaction(
            date=date(2026, 8, 1),
            particulars="AWS CLOUD EMEA",
            debit=Money("74210.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="AWS",
        ),
        RawTransaction(
            date=date(2026, 8, 5),
            particulars="WEWORK INDIA OFFICE RENT",
            debit=Money("120000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="WEWORK",
        ),
    ]

    # Run month end -> transitions all the way to READY_FOR_CERTIFICATION
    res = agent.run_month_end("2026-08", txns)
    assert res["state"] == ControllerState.READY_FOR_CERTIFICATION.value
    assert res["auto_resolved_count"] == 2
    assert res["audit_chain_ok"] is True
    assert agent.trial_balance_status["is_balanced"] is True

    # State 15: CERTIFIED (Human CFO signoff)
    cert_res = agent.certify_period(auditor="CFO Jane Doe", notes="All controls passed")
    assert cert_res["state"] == ControllerState.CERTIFIED.value
    assert agent.state == ControllerState.CERTIFIED

    # State 16: LOCKED (Terminal immutable seal)
    lock_res = agent.lock_period(actor="CFO Jane Doe")
    assert lock_res["state"] == ControllerState.LOCKED.value
    assert agent.state == ControllerState.LOCKED
    assert lock_res["is_immutable"] is True

    # Any further write attempts on locked period must raise PeriodLockError
    with pytest.raises(PeriodLockError):
        agent.run_month_end("2026-08", txns)


def test_invalid_state_transition_rejected():
    agent = FinancialControllerAgent(company_id="test_invalid_transition")
    assert agent.state == ControllerState.IDLE

    # Jumping directly from IDLE to CERTIFIED without running controls must be rejected
    with pytest.raises(ControllerStateError):
        agent.transition(ControllerState.CERTIFIED)

    # Jumping from IDLE to AUTO_RESOLVING directly must be rejected
    with pytest.raises(ControllerStateError):
        agent.transition(ControllerState.AUTO_RESOLVING)
