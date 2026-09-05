"""Period lock enforcement for certified and locked accounting periods."""

from typing import Dict, Optional

from src.errors import PeriodLockError
from src.models import ControllerState


class PeriodLockManager:
    """Manages period lock and certification lifecycle."""

    def __init__(self):
        self._period_states: Dict[str, ControllerState] = {}

    def get_state(self, period: str) -> Optional[ControllerState]:
        """Get current state for a period."""
        return self._period_states.get(period)

    def is_locked(self, period: str) -> bool:
        """Check if a period is locked or certified."""
        state = self._period_states.get(period)
        return state in (ControllerState.LOCKED, ControllerState.CERTIFIED)

    def set_state(self, period: str, state: ControllerState) -> None:
        """Set period state."""
        self._period_states[period] = state

    def certify(self, period: str) -> None:
        """Mark period as certified. No further modifications allowed."""
        self._period_states[period] = ControllerState.CERTIFIED

    def lock(self, period: str) -> None:
        """Lock period permanently. No further modifications allowed."""
        self._period_states[period] = ControllerState.LOCKED

    def assert_writable(self, period: str) -> None:
        """Raise PeriodLockError if period is locked or certified."""
        if self.is_locked(period):
            state = self._period_states[period]
            raise PeriodLockError(
                f"Period '{period}' is {state.value}. "
                f"No journal modifications permitted on locked or certified periods."
            )
