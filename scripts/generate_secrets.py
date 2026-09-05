#!/usr/bin/env python3
"""Nivara SaaS -- Automated Cryptographic Secret & Environment Profile Generator.

Generates cryptographically secure random secrets, manages key rotation
(JWT secret and admin credentials), and provisions environment profiles.
"""

import argparse
from pathlib import Path
import re
import secrets
import sys

DEFAULT_EXAMPLE_PATH = Path(__file__).resolve().parent.parent / ".env.example"
DEFAULT_TARGET_PATH = Path(__file__).resolve().parent.parent / ".env"


def generate_strong_secret(length: int = 48) -> str:
    """Generate a URL-safe cryptographically secure token."""
    return secrets.token_urlsafe(length)


def generate_strong_password(length: int = 20) -> str:
    """Generate a high-entropy password containing alphanumeric and symbols."""
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_+="
    return "".join(secrets.choice(alphabet) for _ in range(length))


def rotate_single_variable(target_path: Path, var_name: str, new_val: str, dry_run: bool = False) -> bool:
    """Safely rotate a single variable in an existing .env file preserving all comments and other settings."""
    if not target_path.exists():
        print(f"[ERROR] Target file {target_path} does not exist. Cannot rotate {var_name}.")
        return False

    with open(target_path, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = rf"^{var_name}=.*$"
    if re.search(pattern, content, flags=re.MULTILINE):
        new_content = re.sub(pattern, f"{var_name}={new_val}", content, flags=re.MULTILINE)
    else:
        new_content = content + f"\n{var_name}={new_val}\n"

    if dry_run:
        masked = new_val[:6] + "..." + new_val[-4:] if len(new_val) > 10 else "***"
        print(f"[Dry Run] Would rotate {var_name} in {target_path} to {masked}")
        return True

    with open(target_path, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"[OK] Successfully rotated {var_name} in {target_path}")
    return True


def create_production_env(
    example_path: Path,
    target_path: Path,
    environment: str = "production",
    admin_email: str = "admin@nivara.ai",
    admin_password: str | None = None,
    cors_origins: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    print_only: bool = False,
) -> dict[str, str]:
    """Read template, generate cryptographically secure secrets, and write target .env file."""
    if not example_path.exists():
        raise FileNotFoundError(f"Template not found at {example_path}")

    if target_path.exists() and not overwrite and not dry_run and not print_only:
        print(f"[!] Target file already exists at {target_path}.")
        print("    Use --force to overwrite, or --print-only to display secrets.")
        sys.exit(1)

    with open(example_path, "r", encoding="utf-8") as f:
        content = f.read()

    jwt_secret = generate_strong_secret(48)
    admin_pw = admin_password or generate_strong_password(20)
    resolved_cors = cors_origins or ("https://yourcompany.com" if environment in ("production", "prod") else "*")

    replacements = {
        r"^NIVARA_JWT_SECRET_KEY=.*$": f"NIVARA_JWT_SECRET_KEY={jwt_secret}",
        r"^NIVARA_ADMIN_DEFAULT_EMAIL=.*$": f"NIVARA_ADMIN_DEFAULT_EMAIL={admin_email}",
        r"^NIVARA_ADMIN_DEFAULT_PASSWORD=.*$": f"NIVARA_ADMIN_DEFAULT_PASSWORD={admin_pw}",
        r"^NIVARA_CORS_ORIGINS=.*$": f"NIVARA_CORS_ORIGINS={resolved_cors}",
    }

    new_content = content
    for pattern, repl in replacements.items():
        new_content = re.sub(pattern, repl, new_content, flags=re.MULTILINE)

    if "NIVARA_ENV=" in new_content:
        new_content = re.sub(r"^NIVARA_ENV=.*$", f"NIVARA_ENV={environment}", new_content, flags=re.MULTILINE)
    else:
        new_content = f"NIVARA_ENV={environment}\n" + new_content

    result_vars = {
        "NIVARA_ENV": environment,
        "NIVARA_JWT_SECRET_KEY": jwt_secret,
        "NIVARA_ADMIN_DEFAULT_EMAIL": admin_email,
        "NIVARA_ADMIN_DEFAULT_PASSWORD": admin_pw,
        "NIVARA_CORS_ORIGINS": resolved_cors,
    }

    if print_only:
        print("\n--- GENERATED PRODUCTION SECRETS ---")
        for k, v in result_vars.items():
            print(f"{k}={v}")
        print("------------------------------------\n")
        return result_vars

    if dry_run:
        print(f"[Dry Run] Generated configuration for {target_path} (not written to disk):")
        for k, v in result_vars.items():
            masked_v = v[:6] + "..." + v[-4:] if len(v) > 10 else "***"
            print(f"  {k}: {masked_v}")
        return result_vars

    with open(target_path, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"[OK] Successfully generated environment configuration: {target_path}")
    print("    Key configurations applied:")
    print(f"      * NIVARA_ENV = {environment}")
    print(f"      * NIVARA_JWT_SECRET_KEY = {jwt_secret[:8]}...{jwt_secret[-6:]} (64 chars)")
    print(f"      * NIVARA_ADMIN_DEFAULT_EMAIL = {admin_email}")
    print(f"      * NIVARA_ADMIN_DEFAULT_PASSWORD = {admin_pw}")
    print(f"      * NIVARA_CORS_ORIGINS = {resolved_cors}")
    return result_vars


def main():
    parser = argparse.ArgumentParser(
        description="Nivara SaaS -- Cryptographic Secret & Environment Profile Generator"
    )
    parser.add_argument("--example", type=Path, default=DEFAULT_EXAMPLE_PATH, help="Path to .env.example")
    parser.add_argument("--output", type=Path, default=DEFAULT_TARGET_PATH, help="Path to target .env")
    parser.add_argument(
        "--env",
        type=str,
        default="production",
        choices=["production", "staging", "development"],
        help="Target environment profile",
    )
    parser.add_argument("--cors-origins", type=str, default=None, help="Explicit CORS origins")
    parser.add_argument("--admin-email", type=str, default="admin@nivara.ai", help="Admin default email")
    parser.add_argument("--admin-password", type=str, default=None, help="Custom admin password (optional)")
    parser.add_argument("--force", action="store_true", help="Force overwrite existing target file")
    parser.add_argument("--dry-run", action="store_true", help="Simulate generation without writing")
    parser.add_argument("--print-only", action="store_true", help="Print variables to stdout without writing")
    parser.add_argument("--rotate-jwt", action="store_true", help="Rotate only NIVARA_JWT_SECRET_KEY in target .env")
    parser.add_argument(
        "--rotate-admin", action="store_true", help="Rotate only NIVARA_ADMIN_DEFAULT_PASSWORD in target .env"
    )

    args = parser.parse_args()

    if args.rotate_jwt:
        new_jwt = generate_strong_secret(48)
        rotate_single_variable(args.output, "NIVARA_JWT_SECRET_KEY", new_jwt, dry_run=args.dry_run)
        return

    if args.rotate_admin:
        new_pw = args.admin_password or generate_strong_password(20)
        rotate_single_variable(args.output, "NIVARA_ADMIN_DEFAULT_PASSWORD", new_pw, dry_run=args.dry_run)
        return

    create_production_env(
        example_path=args.example,
        target_path=args.output,
        environment=args.env,
        admin_email=args.admin_email,
        admin_password=args.admin_password,
        cors_origins=args.cors_origins,
        overwrite=args.force,
        dry_run=args.dry_run,
        print_only=args.print_only,
    )


if __name__ == "__main__":
    main()
