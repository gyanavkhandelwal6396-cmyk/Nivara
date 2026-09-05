#!/usr/bin/env python3
"""Nivara SaaS -- Pre-Flight Environment Configuration Audit CLI.

Audits environment variables, secret entropy, storage permissions, and
statutory thresholds against development or production standards.
Exits with 0 on clean validation and 1 on critical security/configuration errors.
"""

import argparse
from pathlib import Path
import sys

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import Settings


def audit_file(env_file_path: Path | None = None, override_env: str | None = None) -> bool:
    """Load settings from specified file and run comprehensive environment audit."""
    if env_file_path and not env_file_path.exists():
        print(f"[ERROR] Specified configuration file does not exist: {env_file_path}")
        return False

    settings_kwargs = {}
    if env_file_path:
        settings_kwargs["_env_file"] = str(env_file_path)

    try:
        cfg = Settings(**settings_kwargs)
        if override_env:
            cfg.env = override_env
    except Exception as e:
        print(f"\n[FATAL] Schema validation failed while parsing environment settings:\n  {e}\n")
        return False

    report = cfg.audit_environment()
    target_desc = f"File: {env_file_path}" if env_file_path else "Active System Environment (.env)"
    print("\n" + "=" * 76)
    print(f"  Nivara SaaS -- Pre-Flight Environment Audit [{report['environment'].upper()}]")
    print(f"  Target: {target_desc}")
    print("=" * 76)

    for c in report["checks"]:
        badge = "[PASS]" if c["passed"] else f"[{c['severity']}]"
        print(f"  {badge:<10} {c['category']:<14} {c['name']:<24} {c['message']}")

    print("-" * 76)
    if report["all_passed"]:
        print("  [OK] Pre-flight audit passed. Configuration ready for deployment.\n")
        return True
    else:
        print("  [FAIL] Critical security or configuration errors identified. Aborting startup.\n")
        return False


def main():
    parser = argparse.ArgumentParser(description="Audit Nivara Environment Configuration")
    parser.add_argument("--file", "-f", type=Path, default=None, help="Path to specific .env file to inspect")
    parser.add_argument(
        "--env",
        "-e",
        type=str,
        choices=["development", "production", "staging", "test"],
        default=None,
        help="Simulate audit under a specific environment profile (e.g. production)",
    )
    args = parser.parse_args()

    success = audit_file(env_file_path=args.file, override_env=args.env)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
