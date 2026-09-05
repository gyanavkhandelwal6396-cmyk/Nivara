"""Tenant-scoped, tamper-evident governance for offline model artifacts.

The API never trains or accepts model weights.  It records the immutable
metadata produced by an offline ML environment, independently enforces the
promotion policy, and writes the runtime registry atomically.
"""

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from src.config import settings
from src.model_schema import financial_response_json_schema


_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class CandidateRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(min_length=1, max_length=80)
    manifest: Dict[str, Any]


class EvaluationRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(min_length=1, max_length=80)
    report: Dict[str, Any]


class PromotionApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(min_length=1, max_length=80)
    evaluation_id: str = Field(min_length=1, max_length=80)
    approval_id: str = Field(min_length=3, max_length=160)
    rollback_target: str = Field(min_length=1, max_length=160)


class ModelGovernanceStore:
    """Append-only SQLite artifact ledger plus atomic tenant registry writer."""

    def __init__(self, company_id: str, base_dir: Optional[Path] = None):
        if not _SAFE_ID.fullmatch(company_id):
            raise ValueError("Unsafe tenant identifier")
        self.company_id = company_id
        self.root = (base_dir or settings.data_dir) / "models" / "financial_classifier" / "tenants" / company_id
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "governance.db"
        self.registry_path = self.root / "current.json"
        self._lock = RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS model_governance_events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    event_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL
                )"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_model_events_type ON model_governance_events(event_type)")

    @staticmethod
    def _canonical(value: Dict[str, Any]) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def _event_hash(cls, previous_hash: str, event_type: str, created_at: str, actor: str, payload: Dict[str, Any]) -> str:
        material = "|".join([previous_hash, event_type, created_at, actor, cls._canonical(payload)])
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    @staticmethod
    def _require_safe_id(value: str, label: str) -> str:
        if not _SAFE_ID.fullmatch(value):
            raise ValueError(f"{label} may contain only letters, numbers, underscores, and hyphens")
        return value

    @staticmethod
    def _require_sha(value: Any, label: str) -> str:
        text = str(value or "")
        if not _SHA256.fullmatch(text):
            raise ValueError(f"{label} must be a lowercase SHA-256 hash")
        return text

    def _append(self, event_type: str, actor: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT event_hash FROM model_governance_events ORDER BY sequence DESC LIMIT 1").fetchone()
            previous_hash = row["event_hash"] if row else "0" * 64
            created_at = datetime.now(timezone.utc).isoformat()
            event_id = f"MGE_{uuid4().hex[:16].upper()}"
            event_hash = self._event_hash(previous_hash, event_type, created_at, actor, payload)
            conn.execute(
                """INSERT INTO model_governance_events
                   (event_id,event_type,created_at,actor,payload_json,previous_hash,event_hash)
                   VALUES (?,?,?,?,?,?,?)""",
                (event_id, event_type, created_at, actor, self._canonical(payload), previous_hash, event_hash),
            )
            return {"event_id": event_id, "event_type": event_type, "created_at": created_at, "event_hash": event_hash}

    def _events(self, event_type: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT event_id,event_type,created_at,actor,payload_json,previous_hash,event_hash FROM model_governance_events"
        params: tuple = ()
        if event_type:
            query += " WHERE event_type = ?"
            params = (event_type,)
        query += " ORDER BY sequence ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [{**dict(row), "payload": json.loads(row["payload_json"])} for row in rows]

    def _find_event(self, event_type: str, artifact_id: str) -> Optional[Dict[str, Any]]:
        for event in reversed(self._events(event_type)):
            if event["payload"].get("candidate_id") == artifact_id or event["event_id"] == artifact_id:
                return event
        return None

    def register_candidate(self, request: CandidateRegistration, actor: str) -> Dict[str, Any]:
        candidate_id = self._require_safe_id(request.candidate_id, "candidate_id")
        manifest = request.manifest
        if manifest.get("status") != "candidate" or manifest.get("tenant_id") != self.company_id:
            raise ValueError("Candidate manifest must be a candidate for the authenticated tenant")
        dataset_hash = self._require_sha(manifest.get("dataset_sha256"), "dataset_sha256")
        if manifest.get("human_override_only") is not True:
            raise ValueError("Candidate manifest must certify human_override_only")
        if manifest.get("split_strategy") != "vendor_holdout_all_time_periods":
            raise ValueError("Candidate manifest must use the approved vendor holdout split")
        if manifest.get("target_schema") != financial_response_json_schema():
            raise ValueError("Candidate manifest must use the approved strict financial response schema")
        if not manifest.get("base_model"):
            raise ValueError("Candidate manifest requires base_model")
        if self._find_event("CANDIDATE_REGISTERED", candidate_id):
            raise ValueError("Candidate identifier is already registered")
        adapter_path = self.root / "candidates" / candidate_id
        payload = {
            "candidate_id": candidate_id,
            "tenant_id": self.company_id,
            "base_model": str(manifest["base_model"]),
            "dataset_sha256": dataset_hash,
            "adapter_path": str(adapter_path.resolve()),
            "manifest": manifest,
        }
        return {**self._append("CANDIDATE_REGISTERED", actor, payload), "candidate_id": candidate_id, "adapter_present": adapter_path.exists()}

    def register_evaluation(self, request: EvaluationRegistration, actor: str) -> Dict[str, Any]:
        candidate_id = self._require_safe_id(request.candidate_id, "candidate_id")
        candidate = self._find_event("CANDIDATE_REGISTERED", candidate_id)
        if not candidate:
            raise ValueError("Candidate must be registered before its evaluation")
        report = request.report
        candidate_payload = candidate["payload"]
        if report.get("tenant_id") != self.company_id:
            raise ValueError("Evaluation belongs to a different tenant")
        if report.get("base_model") != candidate_payload["base_model"]:
            raise ValueError("Evaluation base model does not match the candidate")
        if self._require_sha(report.get("dataset_sha256"), "dataset_sha256") != candidate_payload["dataset_sha256"]:
            raise ValueError("Evaluation dataset hash does not match the candidate")
        if report.get("split_strategy") != "vendor_holdout_all_time_periods" or report.get("schema_enforced") is not True:
            raise ValueError("Evaluation must use approved split and schema-constrained decoding")
        required_metrics = ("exact_match_accuracy", "category_accuracy", "gl_code_accuracy", "valid_json_rate", "taxonomy_valid_rate", "unknown_vendor_accuracy", "time_period_accuracy", "adversarial_exact_match_accuracy")
        for name in required_metrics:
            value = report.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
                raise ValueError(f"Evaluation metric '{name}' must be between 0 and 1")
        for name in ("examples", "time_period_examples", "adversarial_examples"):
            if isinstance(report.get(name), bool) or not isinstance(report.get(name), int) or report[name] < 0:
                raise ValueError(f"Evaluation count '{name}' must be a non-negative integer")
        per_category = report.get("per_category")
        if not isinstance(per_category, dict) or not per_category:
            raise ValueError("Evaluation report must include non-empty per_category metrics")
        payload = {"candidate_id": candidate_id, "tenant_id": self.company_id, "report": report}
        return {**self._append("EVALUATION_REGISTERED", actor, payload), "candidate_id": candidate_id}

    @staticmethod
    def _promotion_failures(report: Dict[str, Any]) -> List[str]:
        minimums = {
            "exact_match_accuracy": 0.95, "category_accuracy": 0.95, "gl_code_accuracy": 0.95,
            "valid_json_rate": 1.0, "taxonomy_valid_rate": 1.0, "unknown_vendor_accuracy": 0.90,
            "time_period_accuracy": 0.90, "adversarial_exact_match_accuracy": 0.90,
        }
        failures = [key for key, minimum in minimums.items() if float(report.get(key, 0.0)) < minimum]
        if int(report.get("examples", 0)) < 20:
            failures.append("examples")
        if int(report.get("time_period_examples", 0)) < 20:
            failures.append("time_period_examples")
        if int(report.get("adversarial_examples", 0)) < 5:
            failures.append("adversarial_examples")
        return failures

    def promote(self, request: PromotionApproval, actor: str) -> Dict[str, Any]:
        candidate_id = self._require_safe_id(request.candidate_id, "candidate_id")
        candidate = self._find_event("CANDIDATE_REGISTERED", candidate_id)
        if not candidate:
            raise ValueError("Candidate is not registered")
        evaluation = self._find_event("EVALUATION_REGISTERED", request.evaluation_id)
        if not evaluation or evaluation["payload"].get("candidate_id") != candidate_id:
            raise ValueError("Evaluation does not belong to this candidate")
        failures = self._promotion_failures(evaluation["payload"]["report"])
        if failures:
            raise ValueError("Promotion policy failed: " + ", ".join(failures))
        candidate_payload = candidate["payload"]
        adapter_path = Path(candidate_payload["adapter_path"])
        if not adapter_path.exists() or not adapter_path.is_dir():
            raise ValueError("Candidate adapter files are not installed in the tenant candidate directory")
        version = f"lora-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        registry = {
            "status": "approved", "model_version": version, "tenant_id": self.company_id,
            "base_model": candidate_payload["base_model"], "adapter_path": str(adapter_path),
            "dataset_sha256": candidate_payload["dataset_sha256"], "evaluation_report": evaluation["event_id"],
            "metrics": evaluation["payload"]["report"], "schema_enforced": True,
            "approval_id": request.approval_id, "approval_reference": request.approval_id,
            "approved_by": actor, "approved_at": datetime.now(timezone.utc).isoformat(),
            "rollback_target": request.rollback_target,
        }
        event = self._append("MODEL_PROMOTED", actor, {"candidate_id": candidate_id, "evaluation_id": evaluation["event_id"], "registry": registry})
        tmp_path = self.registry_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")
        tmp_path.replace(self.registry_path)
        return {**event, "model_version": version, "registry_path": str(self.registry_path)}

    def integrity(self) -> Dict[str, Any]:
        previous_hash = "0" * 64
        events = self._events()
        for event in events:
            payload = event["payload"]
            expected = self._event_hash(previous_hash, event["event_type"], event["created_at"], event["actor"], payload)
            if event["previous_hash"] != previous_hash or event["event_hash"] != expected:
                return {"verified": False, "events": len(events), "failed_event_id": event["event_id"]}
            previous_hash = event["event_hash"]
        return {"verified": True, "events": len(events), "head_hash": previous_hash}

    def status(self) -> Dict[str, Any]:
        registry = None
        registry_integrity = {"verified": self.registry_path.exists(), "reason": "no_registry"}
        if self.registry_path.exists():
            try:
                registry = json.loads(self.registry_path.read_text(encoding="utf-8"))
                promoted = self._events("MODEL_PROMOTED")
                expected = promoted[-1]["payload"].get("registry") if promoted else None
                registry_integrity = {
                    "verified": expected is not None and self._canonical(registry) == self._canonical(expected),
                    "reason": "matches_promoted_event" if expected is not None and self._canonical(registry) == self._canonical(expected) else "registry_not_backed_by_latest_promotion",
                }
            except (OSError, json.JSONDecodeError):
                registry = {"status": "invalid_registry"}
                registry_integrity = {"verified": False, "reason": "invalid_registry"}
        return {"tenant_id": self.company_id, "integrity": self.integrity(), "registry_integrity": registry_integrity, "registry": registry, "registered_candidates": len(self._events("CANDIDATE_REGISTERED")), "registered_evaluations": len(self._events("EVALUATION_REGISTERED"))}
