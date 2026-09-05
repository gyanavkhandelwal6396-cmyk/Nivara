"""Plain-language close progress helpers."""

from typing import Dict, Optional
import streamlit as st

STATES_ORDERED = [
    "IDLE", "ASSESSING_PERIOD", "INGESTING", "NORMALIZING_VENDORS",
    "ANALYZING_TRANSACTIONS", "AUTO_RESOLVING", "ESCALATING_EXCEPTIONS",
    "RUNNING_RECONCILIATION", "RUNNING_TAX_CONTROLS", "CHECKING_SUBLEDGERS",
    "VERIFYING_LEDGER", "EVALUATING_CLOSE_CONTROLS", "REMEDIATING_ALLOWED_ISSUES",
    "REVALIDATING", "READY_FOR_CERTIFICATION", "CERTIFIED", "LOCKED",
]

STATE_LABELS = {
    "IDLE": "Ready to start",
    "ASSESSING_PERIOD": "Preparing the close",
    "INGESTING": "Reading your statement",
    "NORMALIZING_VENDORS": "Matching vendors",
    "ANALYZING_TRANSACTIONS": "Classifying transactions",
    "AUTO_RESOLVING": "Posting routine items",
    "ESCALATING_EXCEPTIONS": "Preparing items for review",
    "RUNNING_RECONCILIATION": "Reconciling balances",
    "RUNNING_TAX_CONTROLS": "Checking tax treatment",
    "CHECKING_SUBLEDGERS": "Checking supporting records",
    "VERIFYING_LEDGER": "Verifying the ledger",
    "EVALUATING_CLOSE_CONTROLS": "Checking close controls",
    "REMEDIATING_ALLOWED_ISSUES": "Resolving allowed issues",
    "REVALIDATING": "Rechecking the close",
    "READY_FOR_CERTIFICATION": "Ready for certification",
    "CERTIFIED": "Certified",
    "LOCKED": "Locked",
}

NEXT_ACTIONS = {
    "IDLE": "Upload a bank statement to begin.",
    "ESCALATING_EXCEPTIONS": "Review the items that need a human decision.",
    "READY_FOR_CERTIFICATION": "A CFO or Administrator can certify this period.",
    "CERTIFIED": "Lock the period when final immutability is required.",
    "LOCKED": "This period is complete and permanently locked.",
}


def get_close_progress_label(current_state: str) -> str:
    if current_state == "IDLE":
        return "Not started"
    index = STATES_ORDERED.index(current_state) + 1 if current_state in STATES_ORDERED else 1
    return f"Step {min(index, 16)} of 16 · {STATE_LABELS.get(current_state, 'Processing close')}"


def get_close_guidance(current_state: str, review_count: int = 0) -> str:
    """Plain-language status and the one next action that matters."""
    if review_count:
        return f"{review_count} item{'s' if review_count != 1 else ''} require review before this close can be certified."
    return NEXT_ACTIONS.get(current_state, "The close is progressing through its accounting controls.")


def render_executive_stepper(current_state: str, timestamps: Optional[Dict[str, str]] = None) -> None:
    index = STATES_ORDERED.index(current_state) if current_state in STATES_ORDERED else 0
    st.progress(min(index / 16, 1.0), text=get_close_progress_label(current_state))
