"""Unit tests for period lock management."""

import pytest
from src.errors import PeriodLockError
from src.models import ControllerState
from src.period_lock import PeriodLockManager


def test_period_lock_lifecycle():
    manager = PeriodLockManager()
    period = "2026-08"

    # Initially writable
    assert not manager.is_locked(period)
    manager.assert_writable(period)  # Should not raise

    # Certify period
    manager.certify(period)
    assert manager.is_locked(period)
    assert manager.get_state(period) == ControllerState.CERTIFIED

    with pytest.raises(PeriodLockError, match="CERTIFIED"):
        manager.assert_writable(period)

    # Lock period
    manager.lock(period)
    assert manager.is_locked(period)
    assert manager.get_state(period) == ControllerState.LOCKED

    with pytest.raises(PeriodLockError, match="LOCKED"):
        manager.assert_writable(period)
