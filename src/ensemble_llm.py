"""Multi-model ensemble LLM with self-consistency voting and heterogeneous reasoning perspectives."""

import json
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from src.hybrid_rag import HybridRAG
from src.llm_engine import LocalFinancialSLM, ReasoningPerspective
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    RawTransaction,
    ResolutionStatus,
)
from src.taxonomy import taxonomy


class EnsembleVote:
    """Result of a single model vote."""

    def __init__(
        self,
        category: str,
        account_code: str,
        confidence: float,
        reasoning: List[str],
        perspective: str = "BALANCED",
        voter_id: str = "Voter",
        tax_notes: Optional[str] = None,
    ):
        self.category = category
        self.account_code = account_code
        self.confidence = confidence
        self.reasoning = reasoning
        self.perspective = perspective
        self.voter_id = voter_id
        self.tax_notes = tax_notes


class EnsembleLLM:
    """Multi-model ensemble with self-consistency voting across diverse reasoning perspectives."""

    def __init__(
        self,
        rag: Optional[HybridRAG] = None,
        n_models: int = 3,
        agreement_threshold: int = 2,
        perspectives: Optional[List[ReasoningPerspective]] = None,
        company_id: Optional[str] = None,
    ):
        self.rag = rag or HybridRAG()
        self.n_models = n_models
        self.agreement_threshold = agreement_threshold

        if perspectives:
            self.perspectives = perspectives[:n_models]
        else:
            default_perspectives = [
                ReasoningPerspective.BALANCED,
                ReasoningPerspective.TAX_STATUTORY,
                ReasoningPerspective.CONSERVATIVE,
            ]
            self.perspectives = [default_perspectives[i % len(default_perspectives)] for i in range(n_models)]

        self._models = [
            LocalFinancialSLM(
                rag=self.rag,
                perspective=self.perspectives[i],
                model_name=f"SLM-Voter-{i + 1}",
                company_id=company_id,
            )
            for i in range(n_models)
        ]

    def _collect_votes(self, txn: RawTransaction) -> List[EnsembleVote]:
        """Run each model persona and collect independent classification votes."""
        votes = []
        for i, model in enumerate(self._models):
            proposal = model.classify_transaction(txn)
            votes.append(
                EnsembleVote(
                    category=proposal.category,
                    account_code=proposal.account_code,
                    confidence=proposal.final_score,
                    reasoning=proposal.why_chosen,
                    perspective=self.perspectives[i].value,
                    voter_id=f"Voter-{i + 1}({self.perspectives[i].value})",
                    tax_notes=proposal.tax_notes,
                )
            )
        return votes

    def classify_transaction(self, txn: RawTransaction) -> ClassificationProposal:
        """Classify via heterogeneous ensemble voting with self-consistency."""
        start_time = time.perf_counter()
        votes = self._collect_votes(txn)
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        # Majority vote on (category, account_code) tuple
        vote_keys = [(v.category, v.account_code) for v in votes]
        counter = Counter(vote_keys)
        (winning_cat, winning_code), winning_count = counter.most_common(1)[0]

        has_consensus = winning_count >= self.agreement_threshold
        avg_confidence = sum(v.confidence for v in votes) / len(votes)

        # Collect all reasoning and tax notes from agreeing models
        agreed_reasoning = []
        disagreed_reasoning = []
        collected_tax_notes = []

        for v in votes:
            if (v.category, v.account_code) == (winning_cat, winning_code):
                agreed_reasoning.extend(v.reasoning)
                if v.tax_notes and v.tax_notes not in collected_tax_notes:
                    collected_tax_notes.append(v.tax_notes)
            else:
                disagreed_reasoning.append({
                    "voter": v.voter_id,
                    "perspective": v.perspective,
                    "category": v.category,
                    "account_code": v.account_code,
                    "reasoning": v.reasoning,
                })

        # Deduplicate reasoning
        agreed_reasoning = list(dict.fromkeys(agreed_reasoning))

        if has_consensus:
            agreed_reasoning.insert(
                0,
                f"Ensemble consensus: {winning_count}/{len(votes)} models agreed on {winning_cat} (GL {winning_code}) across {len(self.perspectives)} perspectives.",
            )
        else:
            agreed_reasoning.insert(
                0,
                f"Ensemble DISAGREEMENT: only {winning_count}/{len(votes)} models agreed. Routing to exception queue.",
            )

        # Validate account code exists in taxonomy
        if not taxonomy.exists(winning_code):
            try:
                winning_code = taxonomy.resolve_category(winning_cat)
            except Exception:
                winning_code = "6990"
                winning_cat = "Miscellaneous"

        # Deterministic Guardrail: Ensemble voting creates an AI Proposal.
        # Strict Rule: Model consensus or ensemble confidence NEVER bypasses the deterministic gate.
        # Only the 11-factor ConfidenceGate decides AUTO_RESOLVED.
        status = ResolutionStatus.EXCEPTION_QUEUE
        tax_notes_str = " | ".join(collected_tax_notes) if collected_tax_notes else None

        return ClassificationProposal(
            transaction_id=txn.transaction_id,
            category=winning_cat,
            account_code=winning_code,
            tier=ClassificationTier.TIER4_LLM_RAG,
            evidence_score=round(avg_confidence, 4),
            risk_delta=0.0 if has_consensus else 0.20,
            final_score=round(avg_confidence - (0.0 if has_consensus else 0.20), 4),
            why_chosen=agreed_reasoning,
            why_not=disagreed_reasoning,
            status=status,
            tax_notes=tax_notes_str,
            model_id=f"EnsembleLLM-v2.0({self.n_models}-models)",
            inference_latency_ms=round(elapsed_ms, 2),
            provenance={
                "n_models": len(votes),
                "consensus_count": winning_count,
                "agreement_threshold": self.agreement_threshold,
                "consensus_achieved": has_consensus,
                "voter_breakdown": [
                    {
                        "voter": v.voter_id,
                        "perspective": v.perspective,
                        "category": v.category,
                        "account_code": v.account_code,
                        "confidence": v.confidence,
                    }
                    for v in votes
                ],
            },
        )

