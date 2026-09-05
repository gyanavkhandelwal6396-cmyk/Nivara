"""Configuration settings and environment audit for Nivara Autonomous Corporate Financial Controller."""

from decimal import Decimal
import os
from pathlib import Path
import sys
from typing import Any, Dict, List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """System settings with exact statutory, threshold, security, and auth defaults."""

    model_config = SettingsConfigDict(
        env_prefix="NIVARA_",
        env_file=".env",
        extra="ignore",
    )

    project_root: Path = Path(__file__).resolve().parent.parent
    data_dir: Path = Path(__file__).resolve().parent.parent / "data"
    companies_dir: Path = Path(__file__).resolve().parent.parent / "data" / "companies"

    # Financial & Policy Thresholds
    auto_resolve_threshold: float = 0.85
    high_value_limit_inr: Decimal = Decimal("500000.00")
    micro_variance_limit_inr: Decimal = Decimal("1.00")
    capex_threshold_inr: Decimal = Decimal("50000.00")
    drift_override_trigger: int = 5
    pid_window: int = 20
    bayesian_eta: float = 0.02
    tds_194j_threshold: Decimal = Decimal("30000")
    tds_194c_single: Decimal = Decimal("30000")
    tds_194c_aggregate: Decimal = Decimal("100000")
    tds_194i_threshold: Decimal = Decimal("240000")
    genesis_hash_seed: str = "GENESIS_BLOCK_NIVARA_FINANCE_CLOUD"

    # Environment & Deployment
    env: str = "development"
    max_upload_mb: int = 10

    # SaaS Authentication & Security
    jwt_secret_key: str = "NIVARA_ENTERPRISE_SECRET_KEY_SUPER_SECURE_2026_9X8Y7Z"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7
    cors_origins: str = "*"
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 10
    admin_default_email: str = "admin@nivara.ai"
    admin_default_password: str = "NivaraAdmin2026!"

    # Enterprise Network & Access Control
    ip_allowlist: str = ""
    ip_blocklist: str = ""
    csrf_protection: bool = False

    # Optional locally hosted, promoted LoRA adapter. The safe default keeps
    # deterministic classification active until a model passes evaluation.
    llm_backend: str = "deterministic"
    llm_local_files_only: bool = True
    llm_max_new_tokens: int = 160
    llm_min_exact_match_accuracy: float = 0.95
    llm_require_schema_enforcement: bool = True
    llm_review_confidence_threshold: float = 0.90

    @field_validator("auto_resolve_threshold")
    @classmethod
    def validate_threshold(cls, v: float) -> float:
        if not (0.50 <= v <= 1.00):
            raise ValueError("auto_resolve_threshold must be between 0.50 and 1.00")
        return v

    @field_validator(
        "high_value_limit_inr",
        "micro_variance_limit_inr",
        "capex_threshold_inr",
        "tds_194j_threshold",
        "tds_194c_single",
        "tds_194c_aggregate",
        "tds_194i_threshold",
    )
    @classmethod
    def validate_positive_decimal(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("Financial threshold amounts must be non-negative")
        return v

    @field_validator("max_upload_mb")
    @classmethod
    def validate_upload_limit(cls, v: int) -> int:
        if not (1 <= v <= 100):
            raise ValueError("max_upload_mb must be between 1 and 100 MB")
        return v

    def audit_environment(self) -> Dict[str, Any]:
        """Perform comprehensive health, security, and directory integrity check."""
        is_prod = self.env.lower() in ("production", "prod", "staging")
        checks: List[Dict[str, Any]] = []

        # 1. JWT Secret check
        is_placeholder_jwt = (
            self.jwt_secret_key == "NIVARA_ENTERPRISE_SECRET_KEY_SUPER_SECURE_2026_9X8Y7Z"
            or "replace" in self.jwt_secret_key.lower()
        )
        if is_prod and is_placeholder_jwt:
            checks.append({
                "category": "Security",
                "name": "JWT Secret Key",
                "passed": False,
                "severity": "CRITICAL",
                "message": "Production detected with placeholder JWT secret key.",
            })
        elif is_placeholder_jwt:
            checks.append({
                "category": "Security",
                "name": "JWT Secret Key",
                "passed": True,
                "severity": "INFO",
                "message": "Using development placeholder secret (acceptable for non-production).",
            })
        elif len(self.jwt_secret_key) < 32:
            checks.append({
                "category": "Security",
                "name": "JWT Secret Key",
                "passed": False,
                "severity": "CRITICAL" if is_prod else "WARNING",
                "message": f"JWT secret key length ({len(self.jwt_secret_key)}) is shorter than recommended 32 chars.",
            })
        else:
            checks.append({
                "category": "Security",
                "name": "JWT Secret Key",
                "passed": True,
                "severity": "INFO",
                "message": f"High-entropy secret configured ({len(self.jwt_secret_key)} characters).",
            })

        # 2. Admin password check
        is_default_admin_pw = (
            self.admin_default_password == "NivaraAdmin2026!"
            or "replace" in self.admin_default_password.lower()
        )
        if is_prod and is_default_admin_pw:
            checks.append({
                "category": "Security",
                "name": "Admin Password",
                "passed": False,
                "severity": "CRITICAL",
                "message": "Production detected with default administrator password.",
            })
        else:
            checks.append({
                "category": "Security",
                "name": "Admin Password",
                "passed": True,
                "severity": "INFO",
                "message": "Admin credentials configured.",
            })

        # 3. CORS origins check
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        if is_prod:
            if not origins or "*" in origins or any(origin.startswith("http://") for origin in origins):
                checks.append({
                    "category": "Network",
                    "name": "CORS Origins",
                    "passed": False,
                    "severity": "CRITICAL",
                    "message": "Production CORS must contain explicit HTTPS origins; wildcard or HTTP forbidden.",
                })
            else:
                checks.append({
                    "category": "Network",
                    "name": "CORS Origins",
                    "passed": True,
                    "severity": "INFO",
                    "message": f"Explicit production origins configured: {', '.join(origins)}",
                })
        else:
            checks.append({
                "category": "Network",
                "name": "CORS Origins",
                "passed": True,
                "severity": "INFO",
                "message": f"Development CORS origins: {self.cors_origins}",
            })

        # 4. Storage directories check
        for dir_name, dir_path in [("Data Directory", self.data_dir), ("Companies Directory", self.companies_dir)]:
            try:
                dir_path.mkdir(parents=True, exist_ok=True)
                test_file = dir_path / ".perm_check"
                test_file.write_text("ok", encoding="utf-8")
                test_file.unlink()
                checks.append({
                    "category": "Storage",
                    "name": dir_name,
                    "passed": True,
                    "severity": "INFO",
                    "message": f"Writable directory verified: {dir_path}",
                })
            except Exception as e:
                checks.append({
                    "category": "Storage",
                    "name": dir_name,
                    "passed": False,
                    "severity": "CRITICAL",
                    "message": f"Storage directory not writable ({dir_path}): {e}",
                })

        # 5. Financial thresholds sanity check
        checks.append({
            "category": "Financial",
            "name": "Confidence Threshold",
            "passed": 0.50 <= self.auto_resolve_threshold <= 1.00,
            "severity": "CRITICAL",
            "message": f"Auto-resolve threshold: {self.auto_resolve_threshold:.2f}",
        })
        checks.append({
            "category": "Financial",
            "name": "Statutory Standards",
            "passed": True,
            "severity": "INFO",
            "message": f"TDS 194J: INR {self.tds_194j_threshold:,.0f}, Capex: INR {self.capex_threshold_inr:,.0f}",
        })

        # 6. ML / LLM Classifier check
        checks.append({
            "category": "AI / Pipeline",
            "name": "LLM Classifier",
            "passed": True,
            "severity": "INFO",
            "message": f"Backend: {self.llm_backend} (min accuracy threshold: {self.llm_min_exact_match_accuracy * 100:.0f}%)",
        })

        all_critical_passed = not any(not c["passed"] and c["severity"] == "CRITICAL" for c in checks)
        return {
            "environment": self.env,
            "all_passed": all_critical_passed,
            "checks": checks,
        }

    def validate_startup(self) -> None:
        """Validate critical configuration settings at application boot."""
        audit = self.audit_environment()
        failures = [c for c in audit["checks"] if not c["passed"] and c["severity"] == "CRITICAL"]
        if failures:
            messages = "\n - ".join(f"[{f['name']}] {f['message']}" for f in failures)
            raise ValueError(f"Application startup validation failed:\n - {messages}")


settings = Settings()


if __name__ == "__main__":
    report = settings.audit_environment()
    print("\n" + "=" * 76)
    print(f"  Nivara SaaS -- Environment Configuration Audit ({report['environment'].upper()})")
    print("=" * 76)
    for c in report["checks"]:
        badge = "[PASS]" if c["passed"] else f"[{c['severity']}]"
        print(f"  {badge:<10} {c['category']:<12} {c['name']:<24} {c['message']}")
    print("-" * 76)
    if report["all_passed"]:
        print("  Result: Configuration verified. Ready for operation.\n")
        sys.exit(0)
    else:
        print("  Result: CRITICAL configuration errors found. Please resolve before booting.\n")
        sys.exit(1)
