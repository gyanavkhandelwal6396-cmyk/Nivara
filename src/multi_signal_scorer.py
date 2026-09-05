"""Multi-signal evidence scoring engine with exact 11-factor deterministic piecewise formulations."""

import re
from typing import Dict, List, Optional, Set
from src.models import EvidenceFactors, PaymentMode, RawTransaction


class MultiSignalScorer:
    """Computes fine-grained 11-factor evidence scores combining RAG, statistical baselines, and transactional signals."""

    CATEGORY_KEYWORDS: Dict[str, Set[str]] = {
        "Software & SaaS": {
            "AWS", "AMAZON", "AZURE", "GCP", "GOOGLE", "CLOUD", "SAAS", "SLACK", "NOTION",
            "ZOOM", "GITHUB", "GITLAB", "CLEVERTAP", "MICROSOFT", "SUBSCRIPTION", "HOSTING",
            "API", "DATABASE", "SERVERLESS", "LICENSE"
        },
        "Office Rent": {
            "RENT", "LEASE", "WEWORK", "OFFICE", "PREMISES", "ESTATE", "COWORKING", "FACILITY"
        },
        "Salaries": {
            "SALARY", "PAYROLL", "STIPEND", "WAGES", "REMUNERATION", "BONUS", "STAFF"
        },
        "Gateway Fees": {
            "RAZORPAY", "STRIPE", "GATEWAY", "RZP", "PAYU", "CCAVENUE", "PROCESSING", "TRANSACTION FEE"
        },
        "Fixed Assets": {
            "LAPTOP", "MACBOOK", "SERVER", "EQUIPMENT", "APPLE", "DELL", "HARDWARE",
            "MACHINERY", "FURNITURE", "DESKTOP", "MONITOR", "WORKSTATION", "INFRASTRUCTURE"
        },
        "Professional Fees": {
            "LEGAL", "ADVISORY", "SHARDUL", "CONSULTING", "TAX", "AUDIT", "COUNSEL", "RETAINER",
            "ADVOCATE", "SOLICITOR"
        },
        "Marketing": {
            "MARKETING", "ADVERTISING", "META", "FACEBOOK", "GOOGLE ADS", "CAMPAIGN", "PROMOTION", "PR"
        },
        "Travel": {
            "FLIGHT", "HOTEL", "UBER", "OLA", "AIRBNB", "TRAVEL", "CONVEYANCE", "CAB"
        }
    }

    def _compute_narration_fit(self, particulars: str, category: str) -> float:
        """Compute f4: Narration-category fit based on keyword overlap."""
        if not particulars or not category:
            return 0.50
        tokens = set(re.findall(r"\b[A-Za-z0-9]+\b", particulars.upper()))
        keywords = self.CATEGORY_KEYWORDS.get(category, set())
        matches = len(tokens.intersection(keywords))
        if matches >= 3:
            return 1.00
        elif matches >= 1:
            return 0.85
        return 0.40

    def score(
        self,
        txn: RawTransaction,
        category: str = "Miscellaneous",
        rag_similarity: float = 0.0,
        historical_sample_size: int = 0,
        is_known_vendor: bool = False,
        vendor_mean: float = 0.0,
        vendor_std: float = 0.0,
        recurrence_months: int = 0,
        score_1st: float = 1.0,
        score_2nd: float = 0.0,
        tax_consistent: Optional[bool] = True,
        vendor_override_count: int = 0,
        vendor_total_count: int = 0,
        batch_agreement_ratio: float = 1.0,
    ) -> EvidenceFactors:
        """Calculate exact 11-factor deterministic piecewise values."""
        # f1: Vendor History Match
        if is_known_vendor and historical_sample_size >= 5:
            f1 = 1.00
        elif is_known_vendor and historical_sample_size >= 1:
            f1 = min(0.95, 0.50 + 0.10 * historical_sample_size)
        elif is_known_vendor:
            f1 = 0.90
        else:
            f1 = 0.00

        # f2: Historical Sample Size (N_min = 5)
        f2 = min(1.0, float(historical_sample_size) / 5.0)

        # f3: Semantic Similarity (RAG Cosine)
        f3 = max(0.0, min(1.0, float(rag_similarity)))

        # f4: Narration-Category Fit
        narration_score = self._compute_narration_fit(txn.particulars, category)
        if is_known_vendor and narration_score < 0.50:
            f4 = 0.75
        else:
            f4 = narration_score

        # f5: Amount Baseline Deviation (Welford stats)
        txn_amt = float(txn.amount.amount)
        if vendor_std > 0.0 and vendor_mean > 0.0:
            dev = abs(txn_amt - vendor_mean) / (3.0 * vendor_std)
            f5 = max(0.0, min(1.0, 1.0 - dev))
        elif vendor_mean > 0.0:
            ratio_dev = abs(txn_amt - vendor_mean) / vendor_mean
            f5 = max(0.20, min(1.0, 1.0 - ratio_dev))
        elif is_known_vendor:
            f5 = 0.85
        else:
            f5 = 0.50

        # f6: Payment Mode Reliability
        if txn.payment_mode in (PaymentMode.NEFT, PaymentMode.RTGS):
            f6 = 0.95
        elif txn.payment_mode == PaymentMode.CORPORATE_CARD:
            f6 = 0.90
        elif txn.payment_mode == PaymentMode.UPI:
            f6 = 0.80
        elif txn.payment_mode in (PaymentMode.IMPS, PaymentMode.CHEQUE):
            f6 = 0.60
        elif txn.payment_mode == PaymentMode.CASH:
            f6 = 0.40
        else:
            f6 = 0.50

        # f7: Recurrence Pattern
        if recurrence_months >= 3:
            f7 = 1.00
        elif recurrence_months == 2:
            f7 = 0.80
        elif recurrence_months == 1:
            f7 = 0.50
        elif is_known_vendor:
            f7 = 0.80
        else:
            f7 = 0.30

        # f8: Margin-to-Next Gap
        if score_1st > 0.0 and score_2nd >= 0.0:
            margin = 1.0 - (score_2nd / score_1st)
            f8 = max(0.0, min(1.0, margin))
        elif is_known_vendor:
            f8 = 0.90
        else:
            f8 = 0.50

        # f9: Tax Consistency
        if tax_consistent is True:
            f9 = 1.00
        elif tax_consistent is None:
            f9 = 0.50
        else:
            f9 = 0.00

        # f10: Vendor Historical Override Rate
        if vendor_total_count > 0:
            override_ratio = float(vendor_override_count) / float(vendor_total_count)
            f10 = max(0.0, min(1.0, 1.0 - override_ratio))
        else:
            f10 = 1.00

        # f11: Batch Agreement Ratio (K=3 Invariant Critic)
        f11 = max(0.0, min(1.0, float(batch_agreement_ratio)))

        return EvidenceFactors(
            f1_vendor_history=round(f1, 4),
            f2_sample_size=round(f2, 4),
            f3_semantic_similarity=round(f3, 4),
            f4_narration_fit=round(f4, 4),
            f5_amount_baseline=round(f5, 4),
            f6_payment_mode=round(f6, 4),
            f7_recurrence=round(f7, 4),
            f8_margin_gap=round(f8, 4),
            f9_tax_consistency=round(f9, 4),
            f10_override_rate=round(f10, 4),
            f11_batch_agreement=round(f11, 4),
        )
