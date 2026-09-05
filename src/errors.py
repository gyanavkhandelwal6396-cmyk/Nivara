"""Exception hierarchy for Nivara Autonomous Corporate Financial Controller."""

class NivaraError(Exception):
    """Base exception for all Nivara errors."""
    pass

class AccountingError(NivaraError):
    """Raised for accounting invariant and journal entry violations."""
    pass

class PeriodLockError(NivaraError):
    """Raised when attempting modifications on locked or certified periods."""
    pass

class ImmutabilityError(NivaraError):
    """Raised when attempting to mutate immutable structures."""
    pass

class TaxonomyError(NivaraError):
    """Raised when taxonomy or chart of accounts resolution fails."""
    pass

class ConfidenceGateError(NivaraError):
    """Raised when confidence gate validation or evaluation fails."""
    pass

class TaxEngineError(NivaraError):
    """Raised for statutory tax calculation and framework errors."""
    pass

class ReconciliationError(NivaraError):
    """Raised when reconciliation checks fail."""
    pass

class AuditIntegrityError(NivaraError):
    """Raised when cryptographic audit chain integrity is violated."""
    pass

class ControllerStateError(NivaraError):
    """Raised when an invalid state transition or guard violation occurs."""
    pass

