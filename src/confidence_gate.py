"""Confidence gate for automated resolution vs exception queue routing.

This is the SINGLE decision authority in the Nivara architecture.
Rule: LLM/SLM confidence scores are NEVER used for auto-posting decisions.
Only the 11-factor deterministic Evidence Score minus 4 Risk Penalties decides AUTO_RESOLVE.
Hard gate condition: S_final >= 0.85 AND delta_risk == 0.00 AND Amount < Rs 5,00,000.
"""

from typing import Any, Dict, List, Optional
from src.config import settings
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    EvidenceFactors,
    RawTransaction,
    ResolutionStatus,
    RiskPenalties,
)
from src.money import Money


class ConfidenceGate:
    """Evaluates multi-signal evidence factors and risk penalties against strict threshold gates."""

    def __init__(
        self,
        threshold: float = settings.auto_resolve_threshold,
        high_value_limit: Money = Money(settings.high_value_limit_inr),
    ):
        self.threshold: float = threshold
        self.base_threshold: float = threshold
        self.high_value_limit: Money = high_value_limit

    def set_dynamic_threshold(self, calibrated_threshold: float) -> None:
        """Dynamically update auto-resolve threshold from PID calibration loop (clamped [0.80, 0.98])."""
        self.threshold = max(0.80, min(0.98, float(calibrated_threshold)))

    def score(
        self,
        txn: RawTransaction,
        factors: EvidenceFactors,
        risks: RiskPenalties,
        category: str,
        account_code: str,
        tier: ClassificationTier,
        why: Optional[List[str]] = None,
        why_not: Optional[List[Dict[str, Any]]] = None,
        tax_notes: Optional[str] = None,
    ) -> ClassificationProposal:
        """Calculate final confidence score and determine resolution status strictly via deterministic gates."""
        e_score = factors.weighted_score()
        delta = risks.delta
        final = max(0.0, min(1.0, e_score - delta))

        # CONSTITUTIONAL GATE:
        # AUTO_RESOLVE only when: S_final >= threshold AND delta_risk == 0.00 AND Amount < Rs 5,00,000
        can_auto = (
            (final >= self.threshold)
            and (delta == 0.0)
            and (abs(txn.amount) < self.high_value_limit)
        )
        status = ResolutionStatus.AUTO_RESOLVED if can_auto else ResolutionStatus.EXCEPTION_QUEUE

        why_chosen_list = list(why) if why else []
        if can_auto:
            why_chosen_list.append(
                f"Confidence gate passed: Final Score {final:.4f} >= {self.threshold:.2f}, "
                f"Risk Delta {delta:.2f} == 0, Amount {txn.amount} < {self.high_value_limit}"
            )
        else:
            if final < self.threshold:
                why_chosen_list.append(
                    f"Deterministic evidence score {final:.4f} below gate threshold {self.threshold:.2f}"
                )
            if delta > 0.0:
                why_chosen_list.append(f"Risk penalty delta {delta:.2f} present (Requires human review)")
            if abs(txn.amount) >= self.high_value_limit:
                why_chosen_list.append(
                    f"High-value transaction {txn.amount} exceeds threshold {self.high_value_limit}"
                )

        return ClassificationProposal(
            transaction_id=txn.transaction_id,
            category=category,
            account_code=account_code,
            tier=tier,
            evidence_score=round(e_score, 4),
            risk_delta=round(delta, 4),
            final_score=round(final, 4),
            why_chosen=why_chosen_list,
            why_not=why_not or [],
            status=status,
            tax_notes=tax_notes,
        )

    def apply_risks(
        self,
        is_new_vendor: bool = False,
        z_score: float = 0.0,
        amount_ratio: float = 1.0,
        is_ambiguous: bool = False,
        is_contradictory: bool = False,
    ) -> RiskPenalties:
        """Compute strict 4-dimension risk penalty components."""
        novelty = 0.15 if is_new_vendor else 0.0
        anomaly = 0.20 if (z_score >= 3.0 and amount_ratio >= 2.5) else 0.0
        ambiguity = 0.20 if is_ambiguous else 0.0
        contradiction = 0.40 if is_contradictory else 0.0

        return RiskPenalties(
            novelty=novelty,
            anomaly=anomaly,
            ambiguity=ambiguity,
            contradiction=contradiction,
        )
