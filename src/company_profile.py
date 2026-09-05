"""Configurable multi-tenant company profile management."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
from src.config import settings


class CompanyProfile(BaseModel):
    """Company legal, statutory, and accounting policy profile."""

    company_id: str = "demo_company"
    legal_name: str = "Nivara Cloud Technologies Private Limited"
    cin: str = "U72200KA2026PTC123456"
    pan: str = "AAACN1234F"
    tan: str = "BLRN12345E"
    gstin: str = "29AAACN1234F1Z5"
    fy_start_month: int = 4  # April
    currency: str = "INR"
    auto_resolve_threshold: float = settings.auto_resolve_threshold
    high_value_limit_inr: Decimal = settings.high_value_limit_inr
    capex_threshold_inr: Decimal = settings.capex_threshold_inr
    default_cost_center: str = "CC_GENERAL"
    slack_webhook_url: Optional[str] = None
    notification_email: Optional[str] = None

    @classmethod
    def load(cls, company_id: str, base_dir: Optional[Path] = None) -> "CompanyProfile":
        """Load company profile from JSON or return default profile."""
        profile_dir = (base_dir or settings.companies_dir) / company_id
        profile_file = profile_dir / "config.json"

        if profile_file.exists():
            try:
                with open(profile_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return cls(**data)
            except Exception:
                pass

        return cls(company_id=company_id)

    def save(self, base_dir: Optional[Path] = None) -> None:
        """Persist company profile to storage."""
        profile_dir = (base_dir or settings.companies_dir) / self.company_id
        profile_dir.mkdir(parents=True, exist_ok=True)
        profile_file = profile_dir / "config.json"

        with open(profile_file, "w", encoding="utf-8") as f:
            f.write(self.model_dump_json(indent=2))
