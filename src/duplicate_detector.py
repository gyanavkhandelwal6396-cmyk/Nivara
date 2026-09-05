"""Duplicate transaction detection by vendor, amount, and date proximity."""

from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from src.models import RawTransaction


class DuplicateGroup:
    """A group of potentially duplicate transactions."""

    def __init__(self, anchor: RawTransaction):
        self.anchor = anchor
        self.duplicates: List[RawTransaction] = []

    @property
    def all_txns(self) -> List[RawTransaction]:
        return [self.anchor] + self.duplicates

    @property
    def count(self) -> int:
        return 1 + len(self.duplicates)


class DuplicateDetector:
    """Detects suspected duplicate transactions by vendor + amount + date ± window."""

    def __init__(self, date_window_days: int = 1):
        self.date_window = timedelta(days=date_window_days)

    def detect_duplicates(
        self, txns: List[RawTransaction]
    ) -> Tuple[List[DuplicateGroup], List[str]]:
        """Find duplicate transaction groups.

        Returns:
            (duplicate_groups, list of flagged transaction_ids)
        """
        if not txns:
            return [], []

        seen: Dict[str, List[RawTransaction]] = {}
        for txn in txns:
            vendor = (txn.vendor_canonical or txn.vendor_raw or "").upper().strip()
            key = f"{vendor}|{txn.amount.to_json()}"
            if key not in seen:
                seen[key] = []
            seen[key].append(txn)

        groups: List[DuplicateGroup] = []
        flagged_ids: List[str] = []

        for key, cluster in seen.items():
            if len(cluster) < 2:
                continue

            cluster_sorted = sorted(cluster, key=lambda t: t.date)
            processed = set()

            for i, anchor in enumerate(cluster_sorted):
                if anchor.transaction_id in processed:
                    continue

                group = DuplicateGroup(anchor=anchor)
                processed.add(anchor.transaction_id)

                for j in range(i + 1, len(cluster_sorted)):
                    candidate = cluster_sorted[j]
                    if candidate.transaction_id in processed:
                        continue

                    date_diff = abs((candidate.date - anchor.date).days)
                    if date_diff <= self.date_window.days:
                        group.duplicates.append(candidate)
                        processed.add(candidate.transaction_id)

                if group.count > 1:
                    groups.append(group)
                    for dup in group.duplicates:
                        flagged_ids.append(dup.transaction_id)

        return groups, flagged_ids
