"""Durable, tamper-evident snapshots for an active tenant close.

The cryptographic audit ledger remains the authoritative event record.  This
store persists the live working state needed to resume Close, Review, Ledger,
and Reconciliation after a process restart without replaying the entire close.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional

from src.config import settings
from src.errors import AuditIntegrityError
from src.models import ClassificationProposal, ControllerState, JournalEntry, RawTransaction
from src.money import Money
from src.reconciliation_engine import MatchStatus, ReconciliationReport
from src.statutory_compliance import Form16ACertificate


class CloseStateStore:
    """Save and restore one integrity-checked live close per tenant."""

    _SAFE_COMPANY_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

    def __init__(self, company_id: str, base_dir: Optional[Path] = None):
        if not self._SAFE_COMPANY_ID.fullmatch(company_id):
            raise ValueError("Unsafe tenant identifier")
        root = base_dir or settings.companies_dir
        self.company_id = company_id
        self.path = Path(root) / company_id / "close_state.json"
        self._lock = RLock()

    @staticmethod
    def _canonical(value: Dict[str, Any]) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def _digest(cls, payload: Dict[str, Any]) -> str:
        return hashlib.sha256(cls._canonical(payload).encode("utf-8")).hexdigest()

    @staticmethod
    def _reconciliation_to_dict(report: ReconciliationReport) -> Dict[str, Any]:
        return {
            "status": report.status.value,
            "bank_amount": report.bank_amount.to_json(),
            "invoice_amount": report.invoice_amount.to_json() if report.invoice_amount else None,
            "gstr2b_tax": report.gstr2b_tax.to_json() if report.gstr2b_tax else None,
            "variance": report.variance.to_json(),
            "notes": report.notes,
            "bank_txn_id": report.bank_txn_id,
            "invoice_ref": report.invoice_ref,
            "po_ref": report.po_ref,
            "grn_ref": report.grn_ref,
        }

    @staticmethod
    def _reconciliation_from_dict(value: Dict[str, Any]) -> ReconciliationReport:
        return ReconciliationReport(
            status=MatchStatus(value["status"]),
            bank_amount=Money(value["bank_amount"]),
            invoice_amount=Money(value["invoice_amount"]) if value.get("invoice_amount") is not None else None,
            gstr2b_tax=Money(value["gstr2b_tax"]) if value.get("gstr2b_tax") is not None else None,
            variance=Money(value["variance"]),
            notes=str(value["notes"]),
            bank_txn_id=str(value["bank_txn_id"]),
            invoice_ref=value.get("invoice_ref"),
            po_ref=value.get("po_ref"),
            grn_ref=value.get("grn_ref"),
        )

    def _payload(self, agent: Any) -> Dict[str, Any]:
        return {
            "schema_version": 1,
            "company_id": self.company_id,
            "period": agent.period,
            "state": agent.state.value,
            "transactions": [item.model_dump(mode="json") for item in agent.transactions],
            "proposals": [item.model_dump(mode="json") for item in agent.proposals],
            "exceptions": [item.model_dump(mode="json") for item in agent.exceptions],
            "journals": [item.model_dump(mode="json") for item in agent.journals],
            "reconciliations": [self._reconciliation_to_dict(item) for item in agent.reconciliations],
            "blocked_txn_ids": list(agent.blocked_txn_ids),
            "form_26q_report": agent.form_26q_report,
            "form_16a_certificates": [
                {
                    "certificate_id": certificate.certificate_id,
                    "vendor_name": certificate.vendor_name,
                    "vendor_pan": certificate.vendor_pan,
                    "total_paid": certificate.total_paid.to_json(),
                    "total_tds": certificate.total_tds.to_json(),
                    "section": certificate.section,
                    "period": certificate.period,
                }
                for certificate in agent.form_16a_certificates
            ],
            "erp_exports": agent.erp_exports,
            "subledger_status": agent.subledger_status,
            "trial_balance_status": agent.trial_balance_status,
            "state_timestamps": agent.state_timestamps,
        }

    def save(self, agent: Any) -> Dict[str, Any]:
        """Atomically persist a complete working-state snapshot."""
        if agent.company_id != self.company_id:
            raise ValueError("Cannot persist close state for another tenant")
        payload = self._payload(agent)
        envelope = {
            "payload": payload,
            "payload_sha256": self._digest(payload),
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(envelope, indent=2, sort_keys=True), encoding="utf-8")
            temp.replace(self.path)
        return {"saved_at": envelope["saved_at"], "payload_sha256": envelope["payload_sha256"]}

    def load(self, agent: Any) -> bool:
        """Hydrate the live controller only from a valid tenant snapshot."""
        if not self.path.exists():
            return False
        with self._lock:
            try:
                envelope = json.loads(self.path.read_text(encoding="utf-8"))
                payload = envelope["payload"]
                if payload.get("company_id") != self.company_id or envelope.get("payload_sha256") != self._digest(payload):
                    raise AuditIntegrityError("Close state integrity check failed; snapshot was changed or belongs to another tenant")
                if int(payload.get("schema_version", 0)) != 1:
                    raise AuditIntegrityError("Unsupported close-state snapshot version")

                agent.period = payload.get("period")
                agent.state = ControllerState(payload["state"])
                agent.transactions = [RawTransaction.model_validate(item) for item in payload.get("transactions", [])]
                agent.proposals = [ClassificationProposal.model_validate(item) for item in payload.get("proposals", [])]
                agent.exceptions = [ClassificationProposal.model_validate(item) for item in payload.get("exceptions", [])]
                agent.journals = [JournalEntry.model_validate(item) for item in payload.get("journals", [])]
                agent.reconciliations = [self._reconciliation_from_dict(item) for item in payload.get("reconciliations", [])]
                agent.blocked_txn_ids = list(payload.get("blocked_txn_ids", []))
                agent.form_26q_report = payload.get("form_26q_report")
                agent.form_16a_certificates = [
                    Form16ACertificate(
                        certificate_id=item["certificate_id"],
                        vendor_name=item["vendor_name"],
                        vendor_pan=item["vendor_pan"],
                        total_paid=Money(item["total_paid"]),
                        total_tds=Money(item["total_tds"]),
                        section=item["section"],
                        period=item["period"],
                    )
                    for item in payload.get("form_16a_certificates", [])
                ]
                agent.erp_exports = list(payload.get("erp_exports", []))
                agent.subledger_status = dict(payload.get("subledger_status", {}))
                agent.trial_balance_status = dict(payload.get("trial_balance_status", {}))
                agent.state_timestamps = dict(payload.get("state_timestamps", {}))
                if agent.period:
                    agent.period_lock.set_state(agent.period, agent.state)
                return True
            except AuditIntegrityError:
                raise
            except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as exc:
                raise AuditIntegrityError("Close state could not be restored safely") from exc

    def status(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {"exists": False, "integrity": "NOT_STARTED"}
        try:
            envelope = json.loads(self.path.read_text(encoding="utf-8"))
            payload = envelope["payload"]
            verified = payload.get("company_id") == self.company_id and envelope.get("payload_sha256") == self._digest(payload)
            return {
                "exists": True,
                "integrity": "VERIFIED" if verified else "COMPROMISED",
                "saved_at": envelope.get("saved_at"),
                "period": payload.get("period") if verified else None,
                "state": payload.get("state") if verified else None,
            }
        except (KeyError, TypeError, OSError, json.JSONDecodeError):
            return {"exists": True, "integrity": "COMPROMISED"}
