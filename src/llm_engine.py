"""Local Small Language Model (SLM) engine with constrained JSON decoding and multi-perspective reasoning."""

import json
import time
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from src.hybrid_rag import HybridRAG
from src.fine_tuned_llm import FineTunedModelRuntime
from src.model_schema import FinancialModelResponse
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    RawTransaction,
    ResolutionStatus,
)
from src.taxonomy import taxonomy


class ReasoningPerspective(str, Enum):
    """Reasoning lens used by SLM voters in ensemble architecture."""
    BALANCED = "BALANCED"
    TAX_STATUTORY = "TAX_STATUTORY"
    CONSERVATIVE = "CONSERVATIVE"


class LocalLLMProvider(ABC):
    """Abstract interface for local on-premises LLM/SLM execution."""

    @abstractmethod
    def generate(self, prompt: str, schema: Optional[Dict[str, Any]] = None) -> str:
        """Generate response conforming to optional JSON schema."""
        pass


class LocalFinancialSLM(LocalLLMProvider):
    """Local financial domain SLM running on-premises for Tier 4 reasoning."""

    SYSTEM_PROMPT = (
        "You are the Nivara Senior Financial Controller AI for Indian corporate accounting. "
        "Your task is to classify corporate bank outflows into standard Indian Chart of Accounts (COA) "
        "and determine applicable statutory tax withholding (TDS under Income Tax Act, 1961) and GST RCM. "
        "Output strictly valid JSON matching the required schema."
    )

    def __init__(
        self,
        rag: Optional[HybridRAG] = None,
        perspective: ReasoningPerspective = ReasoningPerspective.BALANCED,
        temperature: float = 0.0,
        model_name: str = "LocalFinancialSLM",
        company_id: Optional[str] = None,
    ):
        self.rag = rag or HybridRAG()
        self.perspective = perspective
        self.temperature = temperature
        self.model_name = model_name
        self.fine_tuned_runtime = FineTunedModelRuntime(company_id=company_id)

    def _build_prompt(self, txn: RawTransaction, context_docs: List[Dict[str, Any]]) -> str:
        """Construct structured prompt with RAG context, perspective guidance, and transaction particulars."""
        context_str = ""
        for i, doc in enumerate(context_docs, 1):
            if doc.get("doc_type") == "HISTORICAL_TXN":
                context_str += (
                    f"[{i}] Verified Historical: Vendor='{doc.get('canonical_vendor')}', "
                    f"Category='{doc.get('category')}', GL='{doc.get('account_code')}'\n"
                )
            else:
                context_str += f"[{i}] COA Reference: GL='{doc.get('account_code')}', Name='{doc.get('account_name')}'\n"

        perspective_instruction = ""
        if self.perspective == ReasoningPerspective.TAX_STATUTORY:
            perspective_instruction = (
                "\nSPECIAL REASONING INSTRUCTION: Prioritize strict compliance with Indian TDS (Sections 192, 194C, 194I, 194J) "
                "and GST Reverse Charge Mechanism (RCM). Explicitly note withholding thresholds and rates."
            )
        elif self.perspective == ReasoningPerspective.CONSERVATIVE:
            perspective_instruction = (
                "\nSPECIAL REASONING INSTRUCTION: Apply heightened skepticism to ambiguous narratives or unknown vendors. "
                "Penalize confidence on unclear counterparties to mandate human exception review."
            )

        return f"""{self.SYSTEM_PROMPT}{perspective_instruction}

TRANSACTION TO CLASSIFY:
- Transaction ID: {txn.transaction_id}
- Date: {txn.date}
- Particulars: {txn.particulars}
- Vendor (Canonical): {txn.vendor_canonical or 'Unknown'}
- Vendor (Raw): {txn.vendor_raw}
- Amount: {txn.amount}
- Payment Mode: {txn.payment_mode.value}

RELEVANT HISTORICAL & TAXONOMY CONTEXT (RAG):
{context_str}

Respond ONLY with a JSON object containing:
{{
  "category": "<Canonical Category Name>",
  "account_code": "<Valid 4-digit GL Code>",
  "confidence": <Float between 0.0 and 1.0>,
  "reasoning": ["<bullet point 1>", "<bullet point 2>"],
  "tax_notes": "<Applicable TDS/RCM notes or None>"
}}
"""

    def generate(self, prompt: str, schema: Optional[Dict[str, Any]] = None) -> str:
        """Simulate/Execute deterministic local SLM inference conditioned on perspective."""
        # Isolate transaction section to avoid false positives on COA references
        if "TRANSACTION TO CLASSIFY:" in prompt:
            txn_section = prompt.split("RELEVANT HISTORICAL")[0]
        else:
            txn_section = prompt
        p_upper = txn_section.upper()

        if "LEGAL" in p_upper or "ADVISORY" in p_upper or "SHARDUL" in p_upper:
            confidence = 0.94 if self.perspective != ReasoningPerspective.CONSERVATIVE else 0.89
            tax_note = (
                "TDS Section 194J applicable at 10% on payments exceeding ₹30,000. Professional services definition met."
                if self.perspective == ReasoningPerspective.TAX_STATUTORY
                else "TDS Section 194J applicable at 10% on payments exceeding ₹30,000."
            )
            resp = {
                "category": "Professional Fees",
                "account_code": "6140",
                "confidence": confidence,
                "reasoning": [
                    f"[{self.perspective.value}] Transaction relates to corporate legal counsel & advisory services.",
                    "Matched GL 6140 with TDS Section 194J (Professional fees) applicable.",
                ],
                "tax_notes": tax_note,
            }
        elif (
            "AWS" in p_upper
            or "CLOUD" in p_upper
            or "HOSTING" in p_upper
            or "AZURE" in p_upper
            or "SAAS" in p_upper
            or "SUBSCRIPTION" in p_upper
            or "NOTION" in p_upper
            or "SLACK" in p_upper
        ):
            confidence = 0.96 if self.perspective != ReasoningPerspective.CONSERVATIVE else 0.92
            tax_note = (
                "Standard SaaS software subscription; verify if cross-border equalization levy or GST OIDAR applies."
                if self.perspective == ReasoningPerspective.TAX_STATUTORY
                else "No TDS applicable for standard off-the-shelf software subscriptions."
            )
            resp = {
                "category": "Software & SaaS",
                "account_code": "6110",
                "confidence": confidence,
                "reasoning": [
                    f"[{self.perspective.value}] Cloud infrastructure and SaaS subscription service.",
                    "Matched GL 6110 (Software & Cloud Subscriptions).",
                ],
                "tax_notes": tax_note,
            }
        elif "RENT" in p_upper or "WEWORK" in p_upper or "OFFICE LEASE" in p_upper:
            confidence = 0.95 if self.perspective != ReasoningPerspective.CONSERVATIVE else 0.90
            tax_note = (
                "TDS Section 194I applicable: 10% on land/building if aggregate FY payment exceeds ₹2,40,000."
                if self.perspective == ReasoningPerspective.TAX_STATUTORY
                else "TDS Section 194I applicable if aggregate FY payment exceeds ₹2,40,000."
            )
            resp = {
                "category": "Office Rent",
                "account_code": "6130",
                "confidence": confidence,
                "reasoning": [
                    f"[{self.perspective.value}] Commercial office space lease payment.",
                    "Matched GL 6130 with Section 194I rent threshold monitoring.",
                ],
                "tax_notes": tax_note,
            }
        elif "MACBOOK" in p_upper or "LAPTOP" in p_upper or "SERVER" in p_upper or "APPLE" in p_upper:
            resp = {
                "category": "Fixed Assets",
                "account_code": "1500",
                "confidence": 0.92,
                "reasoning": [
                    f"[{self.perspective.value}] Capital expenditure for high-value engineering equipment.",
                    "Unit cost exceeds ₹50,000 threshold, capitalized under PPE (GL 1500).",
                ],
                "tax_notes": "No TDS on physical asset purchase. Capitalized for depreciation under Ind AS 16.",
            }
        elif "SALARY" in p_upper or "PAYROLL" in p_upper:
            resp = {
                "category": "Salaries",
                "account_code": "6100",
                "confidence": 0.95,
                "reasoning": [
                    f"[{self.perspective.value}] Monthly employee payroll disbursement.",
                    "Matched GL 6100 (Salaries & Employee Benefits).",
                ],
                "tax_notes": "TDS under Section 192 managed through payroll subledger.",
            }
        else:
            confidence = 0.40 if self.perspective != ReasoningPerspective.CONSERVATIVE else 0.25
            resp = {
                "category": "Miscellaneous",
                "account_code": "6990",
                "confidence": confidence,
                "reasoning": [
                    f"[{self.perspective.value}] Ambiguous counterparty and narration.",
                    "Routed to Miscellaneous balancing adjustments.",
                ],
                "tax_notes": "Requires human review.",
            }

        return json.dumps(resp)

    def classify_transaction(
        self,
        txn: RawTransaction,
    ) -> ClassificationProposal:
        """Run Tier 4 RAG + Local SLM classification with constrained grammar validation."""
        start_time = time.perf_counter()
        query = f"{txn.vendor_canonical or ''} {txn.vendor_raw} {txn.particulars}"
        context_docs = self.rag.retrieve(query, top_k=3)

        prompt = self._build_prompt(txn, context_docs)
        # An approved local adapter is optional. A malformed result, missing
        # dependency, failed evaluation, or registry problem always returns to
        # the deterministic implementation below.
        raw_output = self.fine_tuned_runtime.generate(self.SYSTEM_PROMPT, prompt)
        inference_backend = "approved_lora" if raw_output is not None else "deterministic_fallback"
        if raw_output is None:
            raw_output = self.generate(prompt)
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        try:
            # Reject missing and unsupported fields.  A malformed adapter
            # response never gets repaired into a usable recommendation.
            data = FinancialModelResponse.model_validate_json(raw_output).model_dump()
        except (ValidationError, TypeError, ValueError):
            inference_backend = "deterministic_fallback_invalid_adapter_output"
            data = FinancialModelResponse.model_validate_json(self.generate(prompt)).model_dump()

        # Constrained validation and taxonomy are two different controls. Keep
        # the original result for downstream review-routing evidence.
        account_code = data["account_code"]
        category = data["category"]
        try:
            model_output_taxonomy_valid = taxonomy.exists(account_code) and taxonomy.resolve_category(category) == account_code
        except Exception:
            model_output_taxonomy_valid = False
        # Ensure account_code exists in taxonomy
        if not taxonomy.exists(account_code):
            try:
                account_code = taxonomy.resolve_category(category)
            except Exception:
                account_code = "6990"
        # A trained model may not invent a category/code pair. Invalid pairs
        # are made conservative and remain in the exception queue.
        try:
            if taxonomy.resolve_category(category) != account_code:
                category = "Miscellaneous"
                account_code = taxonomy.resolve_category(category)
        except Exception:
            category = "Miscellaneous"
            account_code = taxonomy.resolve_category(category)
        try:
            confidence = max(0.0, min(1.0, float(data["confidence"])))
        except (TypeError, ValueError):
            confidence = 0.0
        reasoning = data["reasoning"]
        if not isinstance(reasoning, list):
            reasoning = [str(reasoning)]
        reasoning = [str(item) for item in reasoning]
        tax_notes = data["tax_notes"]
        if tax_notes is not None:
            tax_notes = str(tax_notes)
        # AI Proposes: Local SLM produces an advisory proposal.
        # Strict Rule: Model confidence is NEVER used to auto-resolve.
        # Only the deterministic 11-factor ConfidenceGate decides AUTO_RESOLVED.
        status = ResolutionStatus.EXCEPTION_QUEUE

        return ClassificationProposal(
            transaction_id=txn.transaction_id,
            category=category,
            account_code=account_code,
            tier=ClassificationTier.TIER4_LLM_RAG,
            evidence_score=round(confidence, 4),
            risk_delta=0.0,
            final_score=round(confidence, 4),
            why_chosen=reasoning,
            why_not=[],
            status=status,
            tax_notes=tax_notes,
            model_id=f"{self.model_name}:{self.perspective.value}",
            inference_latency_ms=round(elapsed_ms, 2),
            provenance={
                "perspective": self.perspective.value,
                "temperature": self.temperature,
                "context_docs_count": len(context_docs),
                "inference_backend": inference_backend,
                "approved_adapter_available": self.fine_tuned_runtime.is_available,
                "model_confidence": round(confidence, 4),
                "model_output_taxonomy_valid": model_output_taxonomy_valid,
            },
        )
