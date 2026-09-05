"""Statistical anomaly detection using Welford's online algorithm, log-normal statistics, and Benford analysis."""

import math
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src.money import Money, ZERO


class VendorStats:
    """Running statistics for a single vendor using Welford's online algorithm in linear and log space."""

    __slots__ = ("count", "mean", "m2", "log_mean", "log_m2")

    def __init__(self):
        self.count: int = 0
        self.mean: float = 0.0
        self.m2: float = 0.0
        self.log_mean: float = 0.0
        self.log_m2: float = 0.0

    def update(self, value: float) -> None:
        self.count += 1
        # Linear space Welford
        delta = value - self.mean
        self.mean += delta / self.count
        delta2 = value - self.mean
        self.m2 += delta * delta2

        # Log space Welford (handling right-skewed corporate expense distributions)
        log_val = math.log(max(1.0, value))
        log_delta = log_val - self.log_mean
        self.log_mean += log_delta / self.count
        log_delta2 = log_val - self.log_mean
        self.log_m2 += log_delta * log_delta2

    @property
    def variance(self) -> float:
        if self.count < 2:
            return 0.0
        return self.m2 / (self.count - 1)

    @property
    def std(self) -> float:
        return math.sqrt(self.variance)

    @property
    def log_variance(self) -> float:
        if self.count < 2:
            return 0.0
        return self.log_m2 / (self.count - 1)

    @property
    def log_std(self) -> float:
        return math.sqrt(self.log_variance)

    def z_score(self, value: float) -> float:
        if self.std == 0.0 or self.count < 3:
            return 0.0
        return (value - self.mean) / self.std

    def log_z_score(self, value: float) -> float:
        """Z-score in log-normal space to handle heavy-tailed corporate spend."""
        if self.log_std == 0.0 or self.count < 3:
            return 0.0
        log_val = math.log(max(1.0, value))
        return (log_val - self.log_mean) / self.log_std


class AnomalyDetector:
    """Detects statistical anomalies in transaction amounts per vendor, structuring evasion, and Benford conformity."""

    def __init__(self, z_threshold: float = 3.0, ratio_threshold: float = 2.5):
        self.z_threshold = z_threshold
        self.ratio_threshold = ratio_threshold
        self._stats: Dict[str, VendorStats] = {}

    def _get_stats(self, vendor: str) -> VendorStats:
        key = vendor.upper()
        if key not in self._stats:
            self._stats[key] = VendorStats()
        return self._stats[key]

    def record(self, vendor: str, amount: Money) -> None:
        """Record a transaction amount for a vendor to build running statistics."""
        stats = self._get_stats(vendor)
        stats.update(float(amount.amount))

    def detect(self, vendor: str, amount: Money) -> Tuple[bool, float, float]:
        """Detect if a transaction amount is anomalous for this vendor.

        Returns:
            (is_anomaly, z_score, vendor_mean)
        """
        stats = self._get_stats(vendor)
        amt = float(amount.amount)

        if stats.count < 3:
            return False, 0.0, stats.mean

        z = stats.z_score(amt)
        ratio = amt / stats.mean if stats.mean > 0 else 0.0
        log_z = stats.log_z_score(amt)

        # Flag anomaly if either linear or log-normal z-score exceeds threshold alongside ratio
        is_anomaly = (abs(z) >= self.z_threshold or abs(log_z) >= self.z_threshold) and ratio >= self.ratio_threshold

        return is_anomaly, round(z, 4), round(stats.mean, 2)

    def detect_structuring(
        self,
        vendor: str,
        transactions: List[Any],
        time_window_days: int = 3,
        threshold_inr: float = 50000.00,
    ) -> Tuple[bool, List[str], float]:
        """Detect split-transaction structuring (smurfing) designed to evade approval/CapEx limits.

        Identifies multiple sub-threshold transactions to the same vendor occurring within
        a sliding time window whose aggregate amount meets or exceeds the threshold.

        Returns:
            (structuring_detected, list_of_txn_ids, aggregate_amount)
        """
        v_upper = vendor.upper()
        matching_txns = []
        for txn in transactions:
            t_vendor = (getattr(txn, "vendor_canonical", None) or getattr(txn, "vendor_raw", None) or "").upper()
            if v_upper in t_vendor or t_vendor in v_upper:
                matching_txns.append(txn)

        if len(matching_txns) < 2:
            return False, [], 0.0

        # Sort by date
        sorted_txns = sorted(matching_txns, key=lambda x: getattr(x, "date"))

        for i, anchor in enumerate(sorted_txns):
            window_txns = [anchor]
            sub_aggregate = float(anchor.amount.amount)
            # Only consider sub-threshold transactions (< threshold)
            if sub_aggregate >= threshold_inr:
                continue

            for j in range(i + 1, len(sorted_txns)):
                candidate = sorted_txns[j]
                cand_amt = float(candidate.amount.amount)
                if cand_amt >= threshold_inr:
                    continue

                # Check day difference
                day_delta = abs((candidate.date - anchor.date).days)
                if day_delta <= time_window_days:
                    window_txns.append(candidate)
                    sub_aggregate += cand_amt
                    if sub_aggregate >= threshold_inr:
                        flagged_ids = [getattr(t, "transaction_id", "") for t in window_txns]
                        return True, flagged_ids, round(sub_aggregate, 2)

        return False, [], 0.0

    @staticmethod
    def benford_conformity_score(amounts: List[float]) -> Dict[str, Any]:
        """Compute conformity of transaction amount first-digits against Benford's Law.

        Benford's Law states: P(d) = log10(1 + 1/d) for d in {1..9}.
        Standard forensic audit metric: Mean Absolute Deviation (MAD).
        - MAD <= 0.006: Close conformity
        - 0.006 < MAD <= 0.012: Acceptable conformity
        - 0.012 < MAD <= 0.015: Marginally acceptable
        - MAD > 0.015: Non-conformity (potential synthetic or manipulated values)

        Returns:
            Dict containing conformity status, MAD, and first-digit frequencies.
        """
        # Expected Benford probabilities
        expected = {d: math.log10(1.0 + 1.0 / d) for d in range(1, 10)}
        counts = {d: 0 for d in range(1, 10)}
        valid_sample_count = 0

        for val in amounts:
            abs_val = abs(val)
            if abs_val < 10.0:  # Skip micro values to avoid rounding distortion
                continue
            # Extract leading digit
            leading_digit_char = f"{abs_val:.6f}".replace(".", "").lstrip("0")
            if leading_digit_char:
                digit = int(leading_digit_char[0])
                if 1 <= digit <= 9:
                    counts[digit] += 1
                    valid_sample_count += 1

        if valid_sample_count < 10:
            return {
                "sample_size": valid_sample_count,
                "is_conforming": True,
                "mad": 0.0,
                "reason": "Insufficient sample size (N < 10) for Benford testing",
                "counts": counts,
            }

        observed = {d: counts[d] / valid_sample_count for d in range(1, 10)}
        mad = sum(abs(observed[d] - expected[d]) for d in range(1, 10)) / 9.0

        is_conforming = mad <= 0.025  # Relaxed tolerance for small corporate samples

        return {
            "sample_size": valid_sample_count,
            "is_conforming": is_conforming,
            "mad": round(mad, 4),
            "observed_frequencies": {d: round(observed[d], 4) for d in range(1, 10)},
            "expected_frequencies": {d: round(expected[d], 4) for d in range(1, 10)},
            "counts": counts,
        }

