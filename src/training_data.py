"""Privacy-preserving supervised-training dataset support.

This module prepares verified human corrections for an external fine-tuning
workflow.  It deliberately does not execute model training: a financial
classification model may only be trained in a separately approved environment
with versioned data, evaluation, and promotion controls.
"""

import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Dict, List, Optional

from src.config import settings
from src.model_schema import FinancialModelResponse
from src.taxonomy import taxonomy


class TrainingExampleStore:
    """Tenant-isolated JSONL store containing only reviewed, redacted examples."""

    _SAFE_COMPANY_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
    _EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    _PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
    _LONG_NUMBER = re.compile(r"\b[0-9]{8,}\b")

    def __init__(self, company_id: str, base_dir: Optional[Path] = None):
        if not self._SAFE_COMPANY_ID.fullmatch(company_id):
            raise ValueError("company_id must contain only letters, numbers, underscores, or hyphens")
        root = base_dir or settings.companies_dir
        self.company_id = company_id
        self.path = Path(root) / company_id / "training" / "verified_corrections.jsonl"
        self._lock = RLock()

    @classmethod
    def redact(cls, value: str) -> str:
        """Remove common direct identifiers while retaining accounting context."""
        text = " ".join(str(value or "").split())
        text = cls._EMAIL.sub("[EMAIL]", text)
        text = cls._PAN.sub("[PAN]", text)
        return cls._LONG_NUMBER.sub("[NUMBER]", text)

    def record_human_correction(
        self,
        *,
        transaction_id: str,
        particulars: str,
        payment_mode: str,
        corrected_category: str,
        corrected_gl_code: str,
        canonical_vendor: str = "",
        transaction_date: Optional[date] = None,
        tax_notes: Optional[str] = None,
        reasoning: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Append an approved correction in OpenAI-compatible chat JSONL form."""
        created_at = datetime.now(timezone.utc).isoformat()
        redacted_particulars = self.redact(particulars)
        example_id = hashlib.sha256(
            f"{self.company_id}:{transaction_id}:{created_at}".encode("utf-8")
        ).hexdigest()[:20]
        vendor_key = hashlib.sha256(
            f"{self.company_id}:{(canonical_vendor or 'UNKNOWN').strip().upper()}".encode("utf-8")
        ).hexdigest()[:16]
        target = {
            "category": corrected_category,
            "account_code": corrected_gl_code,
            # A correction is a verified label; inference-time calibration is
            # evaluated separately and never used to bypass review.
            "confidence": 1.0,
            "tax_notes": self.redact(tax_notes) if tax_notes else None,
            "reasoning": [self.redact(item) for item in (reasoning or ["Human-reviewed correction."])][:3],
        }
        response = FinancialModelResponse.model_validate(target)
        if taxonomy.resolve_category(response.category) != response.account_code:
            raise ValueError("Human correction must use the approved category and account-code pair")
        example = {
            "schema_version": "2.0",
            "example_id": example_id,
            "tenant_id": self.company_id,
            "created_at": created_at,
            "source": "human_override",
            "privacy": "direct_identifiers_redacted",
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Classify an Indian corporate payment into the approved chart of accounts. "
                        "Return only JSON matching this exact schema: category, account_code, confidence, tax_notes, reasoning. "
                        "Do not add fields."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Particulars: {redacted_particulars}\nPayment mode: {payment_mode}",
                },
                {
                    "role": "assistant",
                    "content": json.dumps(target, separators=(",", ":")),
                },
            ],
            # The split key is salted by the tenant and does not expose a raw
            # counterparty in the training export.
            "split_metadata": {
                "vendor_key": vendor_key,
                "transaction_month": transaction_date.strftime("%Y-%m") if transaction_date else "unknown",
            },
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a", encoding="utf-8") as dataset:
            dataset.write(json.dumps(example, ensure_ascii=False, separators=(",", ":")) + "\n")
        return example

    def load_examples(self) -> List[Dict[str, Any]]:
        """Read valid JSONL entries, tolerating a partially written final line."""
        if not self.path.exists():
            return []
        examples: List[Dict[str, Any]] = []
        with self._lock, self.path.open("r", encoding="utf-8") as dataset:
            for line in dataset:
                try:
                    item = json.loads(line)
                    if isinstance(item, dict) and item.get("source") == "human_override":
                        examples.append(item)
                except json.JSONDecodeError:
                    continue
        return examples

    def export_jsonl(self) -> str:
        """Return the reviewed dataset exactly in line-delimited JSON form."""
        return "".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n" for item in self.load_examples())

    def stats(self) -> Dict[str, Any]:
        examples = self.load_examples()
        return {
            "company_id": self.company_id,
            "examples": len(examples),
            "status": "ready_for_review" if examples else "awaiting_human_corrections",
            "format": "OpenAI-compatible chat JSONL",
            "target_schema": "category, account_code, confidence, tax_notes, reasoning",
            "privacy": "direct identifiers are redacted before persistence",
            "training_note": "Export requires offline evaluation and explicit model-promotion approval.",
        }
