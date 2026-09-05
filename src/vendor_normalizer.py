"""Vendor normalization and PII redaction service."""

import re
from typing import Dict
from rapidfuzz import fuzz


class VendorNormalizer:
    """Normalizes raw counterparty and vendor strings, stripping payment noise and aliases."""

    ALIAS_MAP: Dict[str, str] = {
        "AWS": "AWS Cloud",
        "AMAZON WEB SERVICES": "AWS Cloud",
        "RAZORPAY": "Razorpay",
        "RZP": "Razorpay",
        "CLEVERTAP": "CleverTap",
        "GOOGLE CLOUD": "Google Cloud",
        "GCP": "Google Cloud",
        "MICROSOFT": "Microsoft Azure",
        "AZURE": "Microsoft Azure",
        "ZOOM": "Zoom",
        "SLACK": "Slack",
        "NOTION": "Notion",
        "TALLY": "Tally Solutions",
        "FRESHWORKS": "Freshworks",
        "ZOHO": "Zoho",
        "FLIPKART": "Flipkart",
        "SWIGGY": "Swiggy",
        "ZOMATO": "Zomato",
        "INDIAMART": "IndiaMart",
        "REGUS": "Regus",
        "PAYTM": "Paytm",
        "PHONEPE": "PhonePe",
        "MAKEMYTRIP": "MakeMyTrip",
        "MMT": "MakeMyTrip",
        "URBAN COMPANY": "Urban Company",
        "ZERODHA": "Zerodha",
        "SHARDUL": "Shardul Amarchand Mangaldas",
        "CYRIL AMARCHAND": "Cyril Amarchand Mangaldas",
        "KHATABOOK": "Khatabook",
    }

    PREFIX_PATTERN = re.compile(r"^(?:UPI|NEFT|IMPS|RTGS|RZP)[-*]+", re.IGNORECASE)
    CARD_PATTERN = re.compile(r"\b(?:\d[ -]*?){16}\b")
    ACCT_PATTERN = re.compile(r"\b\d{9,18}\b")
    IFSC_PATTERN = re.compile(r"\b[A-Za-z]{4}0[A-Za-z0-9]{6}\b")

    def redact_pii(self, text: str) -> str:
        """Redact card numbers, bank account numbers, and IFSC codes."""
        if not text:
            return ""
        result = self.CARD_PATTERN.sub("[CARD]", text)
        result = self.ACCT_PATTERN.sub("[ACCT]", result)
        result = self.IFSC_PATTERN.sub("[IFSC]", result)
        return result

    def normalize(self, raw: str) -> str:
        """Normalize vendor string by stripping noise and resolving aliases."""
        if not raw or not raw.strip():
            return "Unknown Vendor"

        cleaned = raw.strip().upper()

        # Iteratively strip noise prefixes like UPI-, NEFT-, RZP*, etc.
        while True:
            new_cleaned = self.PREFIX_PATTERN.sub("", cleaned).strip()
            if new_cleaned == cleaned:
                break
            cleaned = new_cleaned

        # Remove non-alphanumeric characters (replace with space)
        cleaned = re.sub(r"[^A-Z0-9\s]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        if not cleaned:
            return "Unknown Vendor"

        # Check exact alias match
        if cleaned in self.ALIAS_MAP:
            return self.ALIAS_MAP[cleaned]

        # Check token membership for known aliases
        tokens = cleaned.split()
        for alias_key, canonical in self.ALIAS_MAP.items():
            if alias_key in tokens or alias_key == cleaned:
                return canonical

        # RapidFuzz token_sort_ratio check >= 85
        best_match = None
        best_ratio = 0.0
        for alias_key, canonical in self.ALIAS_MAP.items():
            ratio = fuzz.token_sort_ratio(cleaned, alias_key)
            if ratio > best_ratio:
                best_ratio = ratio
                best_match = canonical

            canonical_ratio = fuzz.token_sort_ratio(cleaned, canonical.upper())
            if canonical_ratio > best_ratio:
                best_ratio = canonical_ratio
                best_match = canonical

        if best_match and best_ratio >= 85.0:
            return best_match

        # If it's explicitly UNKNOWN or similar, normalize to Unknown Vendor
        if cleaned == "UNKNOWN" or cleaned == "UNKNOWN VENDOR":
            return "Unknown Vendor"

        return cleaned.title()
