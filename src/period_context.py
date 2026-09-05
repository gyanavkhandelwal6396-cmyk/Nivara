"""Multi-period context manager persisting learning loops, statistics, and period states."""

import json
from pathlib import Path
from typing import Any, Dict, Optional
from src.config import settings


class PeriodContextManager:
    """Saves and restores learning context across consecutive financial periods."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or settings.data_dir / "contexts"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _get_path(self, company_id: str) -> Path:
        return self.base_dir / f"{company_id}_context.json"

    def save_context(self, agent: Any, period: str) -> Dict[str, Any]:
        """Save statistical baselines, Bayesian priors, and learning state."""
        path = self._get_path(agent.company_id)

        # Extract Welford stats
        vendor_stats = {}
        for v, s in agent.anomaly_detector._stats.items():
            vendor_stats[v] = {
                "count": s.count,
                "mean": s.mean,
                "m2": s.m2,
            }

        context = {
            "company_id": agent.company_id,
            "last_closed_period": period,
            "vendor_stats": vendor_stats,
            "bayesian_priors": agent.learning.loop1_bayesian.vendor_priors,
            "bayesian_counts": agent.learning.loop1_bayesian.vendor_counts,
            "consecutive_overrides": agent.learning.loop7_drift.consecutive_overrides,
            "rule_weights": agent.learning.loop2_rules.rule_weights,
            "pid_threshold": agent.learning.loop5_pid.current_threshold,
            "pid_history": list(agent.learning.loop5_pid.history),
        }

        with open(path, "w", encoding="utf-8") as f:
            json.dump(context, f, indent=2)

        return context

    def load_context(self, agent: Any) -> bool:
        """Load and hydrate prior learning context into agent."""
        path = self._get_path(agent.company_id)
        if not path.exists():
            return False

        try:
            with open(path, "r", encoding="utf-8") as f:
                context = json.load(f)

            # Hydrate Welford anomaly stats
            for v, s_data in context.get("vendor_stats", {}).items():
                stats = agent.anomaly_detector._get_stats(v)
                stats.count = s_data.get("count", 0)
                stats.mean = s_data.get("mean", 0.0)
                stats.m2 = s_data.get("m2", 0.0)

            # Hydrate Bayesian priors
            for v, p in context.get("bayesian_priors", {}).items():
                agent.learning.loop1_bayesian.vendor_priors[v] = p

            for v, c in context.get("bayesian_counts", {}).items():
                agent.learning.loop1_bayesian.vendor_counts[v] = c

            # Hydrate Drift counters
            for v, o in context.get("consecutive_overrides", {}).items():
                agent.learning.loop7_drift.consecutive_overrides[v] = o

            # Hydrate Rule weights
            for r, w in context.get("rule_weights", {}).items():
                agent.learning.loop2_rules.rule_weights[r] = w

            # Hydrate PID
            if "pid_threshold" in context:
                agent.learning.loop5_pid.current_threshold = context["pid_threshold"]
                agent.gate.set_dynamic_threshold(context["pid_threshold"])

            return True
        except Exception:
            return False
