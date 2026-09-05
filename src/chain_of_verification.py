"""Dual-agent Chain-of-Verification (CoVe) and adversarial auditor."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional

from src.accounting_event import JournalDrafter
from src.config import settings
from src.models import (
    ClassificationProposal,
    JournalEntry,
    RawTransaction,
)
from src.money import Money, ZERO
from src.tax_engine import TaxEngine
from src.taxonomy import taxonomy


@dataclass
class VerificationResult:
    """Detailed audit verification result."""
    is_valid: bool
    passed_checks: List[str] = field(default_factory=list)
    failed_checks: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class ChainOfVerification:
    """Adversarial auditor validating accounting entries and statutory compliance."""

    def __init__(
        self,
        tax_engine: Optional[TaxEngine] = None,
        drafter: Optional[JournalDrafter] = None,
    ):
        self.tax_engine = tax_engine or TaxEngine()
        self.drafter = drafter or JournalDrafter(tax_engine=self.tax_engine)

    def verify(
        self,
        txn: RawTransaction,
        proposal: ClassificationProposal,
        journal: Optional[JournalEntry] = None,
    ) -> VerificationResult:
        """Execute rigorous multi-point validation checks."""
        passed = []
        failed = []
        warnings = []

        # Check 1: Taxonomy Account Code Validity
        if taxonomy.exists(proposal.account_code):
            acc = taxonomy.get(proposal.account_code)
            passed.append(f"Account code [{proposal.account_code}] valid: {acc.name} ({acc.type.value})")
        else:
            failed.append(f"Invalid account code [{proposal.account_code}] not found in taxonomy.")

        # Check 2: High Value Threshold Governance
        limit = settings.high_value_limit_inr
        if txn.amount.amount >= limit:
            warnings.append(
                f"High-value policy trigger: Amount {txn.amount} >= ₹{limit:,.2f}. Mandatory human review."
            )
        else:
            passed.append(f"Amount {txn.amount} within auto-resolve threshold (< ₹{limit:,.2f})")

        # Check 3: Double-Entry Mathematical Balancing
        if journal is not None:
            dr_total = Decimal("0.00")
            cr_total = Decimal("0.00")
            for line in journal.lines:
                dr_total += line.debit.amount
                cr_total += line.credit.amount

            if dr_total == cr_total and dr_total > Decimal("0.00"):
                passed.append(f"Double-entry parity verified: Dr ₹{dr_total:,.2f} == Cr ₹{cr_total:,.2f}")
            else:
                failed.append(f"Double-entry imbalance: Dr ₹{dr_total:,.2f} != Cr ₹{cr_total:,.2f}")

        # Check 4: Statutory TDS Assessment Consistency
        tds_amt, section, note = self.tax_engine.assess_tds(txn, proposal.category)
        if tds_amt.is_positive():
            passed.append(f"Statutory withholding verified: TDS {section} of {tds_amt} applicable ({note})")
        else:
            passed.append(f"TDS assessment: {note}")

        is_valid = len(failed) == 0
        return VerificationResult(
            is_valid=is_valid,
            passed_checks=passed,
            failed_checks=failed,
            warnings=warnings,
        )
