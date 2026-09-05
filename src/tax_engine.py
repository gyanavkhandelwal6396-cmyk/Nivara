"""Date-aware TDS and GST Reverse Charge Mechanism (RCM) tax engine."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, Optional, Tuple

from src.config import settings
from src.errors import TaxEngineError
from src.models import RawTransaction
from src.money import Money, ZERO


@dataclass(frozen=True)
class TaxFramework:
    """Statutory tax framework configuration."""
    name: str
    effective_from: date
    effective_to: Optional[date]
    rates: Dict[str, float]


IN_TAX_2026_V1 = TaxFramework(
    name="IN_TAX_2026_V1",
    effective_from=date(2026, 4, 1),
    effective_to=None,
    rates={
        "194J_PROF": 0.10,
        "194J_TECH": 0.02,
        "194C_IND": 0.01,
        "194C_CORP": 0.02,
        "194I_RENT": 0.10,
        "194I_MACH": 0.02,
        "RCM_GST": 0.18,
    },
)

IN_TAX_2025_V2 = TaxFramework(
    name="IN_TAX_2025_V2",
    effective_from=date(2025, 4, 1),
    effective_to=date(2026, 3, 31),
    rates={
        "194J_PROF": 0.10,
        "194J_TECH": 0.02,
        "194C_IND": 0.01,
        "194C_CORP": 0.02,
        "194I_RENT": 0.10,
        "194I_MACH": 0.02,
        "RCM_GST": 0.18,
    },
)


class TaxEngine:
    """Evaluates withholding tax (TDS) and GST reverse charge mechanism."""

    def __init__(self):
        self._frameworks = [IN_TAX_2026_V1, IN_TAX_2025_V2]
        self._vendor_cumulative: Dict[str, Money] = {}

    def _select_framework(self, txn_date: date) -> TaxFramework:
        """Select applicable statutory tax framework by transaction date."""
        for fw in self._frameworks:
            if fw.effective_to is None:
                if txn_date >= fw.effective_from:
                    return fw
            else:
                if fw.effective_from <= txn_date <= fw.effective_to:
                    return fw
        raise TaxEngineError(f"No tax framework configured for transaction date: {txn_date}")

    def update_cumulative(self, vendor_key: str, amount: Money) -> Money:
        """Update and return year-to-date cumulative spend for vendor."""
        current = self._vendor_cumulative.get(vendor_key, ZERO)
        updated = current + amount
        self._vendor_cumulative[vendor_key] = updated
        return updated

    def assess_tds(
        self,
        txn: RawTransaction,
        category: str,
        is_individual: bool = True,
    ) -> Tuple[Money, str, str]:
        """Assess applicable TDS withholding under Indian Income Tax Act."""
        framework = self._select_framework(txn.date)
        vendor_key = txn.vendor_canonical or txn.vendor_raw or "UNKNOWN"
        cumulative = self.update_cumulative(vendor_key, txn.amount)

        if category == "Professional Fees":
            threshold = Money(settings.tds_194j_threshold)
            if txn.amount > threshold or cumulative > threshold:
                rate = Decimal(str(framework.rates["194J_PROF"]))
                tds_amt = Money(txn.amount.amount * rate)
                return tds_amt, "194J", f"TDS 194J Professional (10%) applied on {txn.amount}"
            return ZERO, "194J", f"Below 194J threshold {threshold}"

        elif category == "Technical Services":
            threshold = Money(settings.tds_194j_threshold)
            if txn.amount > threshold or cumulative > threshold:
                rate = Decimal(str(framework.rates["194J_TECH"]))
                tds_amt = Money(txn.amount.amount * rate)
                return tds_amt, "194J", f"TDS 194J Technical (2%) applied on {txn.amount}"
            return ZERO, "194J", f"Below 194J threshold {threshold}"

        elif category == "Contractor Work":
            single_threshold = Money(settings.tds_194c_single)
            agg_threshold = Money(settings.tds_194c_aggregate)
            if txn.amount > single_threshold or cumulative > agg_threshold:
                rate_key = "194C_IND" if is_individual else "194C_CORP"
                rate = Decimal(str(framework.rates[rate_key]))
                tds_amt = Money(txn.amount.amount * rate)
                return tds_amt, "194C", f"TDS 194C ({rate*100}%) applied on {txn.amount}"
            return ZERO, "194C", "Below 194C thresholds"

        elif category == "Office Rent":
            threshold = Money(settings.tds_194i_threshold)
            if cumulative > threshold or txn.amount > threshold:
                rate = Decimal(str(framework.rates["194I_RENT"]))
                tds_amt = Money(txn.amount.amount * rate)
                return tds_amt, "194I", f"TDS 194I Rent (10%) applied on {txn.amount}"
            return ZERO, "194I", f"Below 194I annual threshold {threshold}"

        elif category == "Plant & Machinery Lease":
            threshold = Money(settings.tds_194i_threshold)
            if cumulative > threshold or txn.amount > threshold:
                rate = Decimal(str(framework.rates["194I_MACH"]))
                tds_amt = Money(txn.amount.amount * rate)
                return tds_amt, "194I", f"TDS 194I Machinery (2%) applied on {txn.amount}"
            return ZERO, "194I", f"Below 194I annual threshold {threshold}"

        return ZERO, "N/A", "No TDS applicable"

    def assess_gst_rcm(
        self,
        category: str,
        amount: Money,
        is_cross_border: bool = False,
    ) -> Tuple[Money, str]:
        """Assess GST Reverse Charge Mechanism liability."""
        if is_cross_border or category in ("Import of Services",):
            rate = Decimal(str(IN_TAX_2026_V1.rates["RCM_GST"]))
            rcm_amount = Money(amount.amount * rate)
            return rcm_amount, f"RCM GST (18%) applicable: {rcm_amount}"
        return ZERO, "No RCM applicable"
