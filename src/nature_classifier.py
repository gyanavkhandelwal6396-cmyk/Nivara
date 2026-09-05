"""Semantic nature classifier enforcing Ind AS 16 CapEx capitalization and substance-over-form rules."""

from decimal import Decimal
from typing import Optional, Tuple
from src.config import settings
from src.models import RawTransaction


class NatureClassifier:
    """Classifies nature of transactions into CapEx (Fixed Assets / PPE) vs OpEx under Ind AS 16.

    Philosophy: Economic substance overrides vendor name and narration.
    Even if a vendor name suggests an OpEx supplier (e.g. Amazon, Croma, Office Supplies Ltd),
    if the economic substance is a tangible asset > Rs 50,000 threshold with multi-year utility,
    it MUST be classified as CapEx (GL 1500 Fixed Assets).
    """

    CAPEX_KEYWORDS = (
        "LAPTOP",
        "MACBOOK",
        "SERVER",
        "HARDWARE",
        "EQUIPMENT",
        "WORKSTATION",
        "MACHINERY",
        "FURNITURE",
        "DESKTOP",
        "MONITOR",
        "VEHICLE",
        "MOTOR",
        "AIR CONDITIONER",
        "HVAC",
        "GENERATOR",
        "LEASEHOLD IMPROVEMENT",
        "DATA CENTER RACK",
        "ROUTER",
        "SWITCHBOARD",
        "OFFICE FITOUT",
        "INFRASTRUCTURE ASSET",
    )

    OPEX_SUPPLIES_KEYWORDS = (
        "CABLE",
        "MOUSE",
        "KEYBOARD",
        "STAND",
        "COVER",
        "ADAPTER",
        "PAPER",
        "STATIONERY",
        "PEN",
        "CARTRIDGE",
        "ACCESSORY",
    )

    def is_capex(self, txn: RawTransaction) -> bool:
        """Deterministically determine if transaction is an Ind AS 16 CapEx item."""
        p_upper = f"{txn.particulars} {txn.vendor_raw} {txn.vendor_canonical or ''}".upper()
        amount_dec = txn.amount.amount
        capex_limit = settings.capex_threshold_inr

        is_asset_keyword = any(kw in p_upper for kw in self.CAPEX_KEYWORDS)
        is_above_threshold = amount_dec >= capex_limit

        # If it's a small accessory or supply, OpEx regardless of keywords
        is_small_accessory = any(kw in p_upper for kw in self.OPEX_SUPPLIES_KEYWORDS) and not is_above_threshold

        return (is_asset_keyword or is_above_threshold and ("DEVICE" in p_upper or "ASSET" in p_upper)) and is_above_threshold and not is_small_accessory

    def classify(self, txn: RawTransaction) -> Tuple[str, str, str]:
        """Classify transaction as CapEx or OpEx according to Ind AS 16 substance-over-form."""
        p_upper = f"{txn.particulars} {txn.vendor_raw} {txn.vendor_canonical or ''}".upper()
        amount_dec = txn.amount.amount
        capex_limit = settings.capex_threshold_inr

        is_asset_keyword = any(kw in p_upper for kw in self.CAPEX_KEYWORDS)
        is_above_threshold = amount_dec >= capex_limit

        if is_asset_keyword and is_above_threshold:
            return (
                "Fixed Assets",
                "1500",
                f"CapEx (Ind AS 16 PPE): Unit spend ₹{amount_dec:,.2f} exceeds capitalization threshold ₹{capex_limit:,.2f} with qualifying physical asset substance.",
            )
        elif is_asset_keyword and not is_above_threshold:
            return (
                "Miscellaneous",
                "6990",
                f"OpEx: Physical asset keywords present but unit spend ₹{amount_dec:,.2f} below CapEx capitalization threshold ₹{capex_limit:,.2f}.",
            )

        return (
            "OpEx",
            "6000",
            f"OpEx: Standard operating expenditure (Amount ₹{amount_dec:,.2f}).",
        )
