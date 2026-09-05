"""Strict contract shared by fine-tuning, inference, and evaluation.

The model is allowed to propose an accounting classification only through this
small schema.  Taxonomy validation remains a separate deterministic control:
valid JSON alone never makes a classification safe to post.
"""

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class FinancialModelResponse(BaseModel):
    """The only response shape accepted from a financial classifier."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: str = Field(min_length=1, max_length=100)
    account_code: str = Field(pattern=r"^\d{4}$")
    confidence: float = Field(ge=0.0, le=1.0)
    tax_notes: Optional[str] = Field(default=None, max_length=500)
    reasoning: List[str] = Field(min_length=1, max_length=3)


def financial_response_json_schema() -> dict:
    """Return the inference grammar used for constrained decoding."""
    return FinancialModelResponse.model_json_schema()
