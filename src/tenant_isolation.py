"""Tenant data isolation and security boundary enforcement."""

import os
import re
from pathlib import Path
from typing import Optional
from fastapi import HTTPException, status
from src.config import settings


def sanitize_tenant_id(tenant_id: str) -> str:
    """Sanitize tenant identifier to prevent directory traversal and injection attacks."""
    if not tenant_id or not isinstance(tenant_id, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tenant identifier.",
        )

    clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "", tenant_id.strip())
    if not clean_id or len(clean_id) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant identifier must be 1-64 alphanumeric characters, hyphens, or underscores.",
        )

    return clean_id


def get_tenant_storage_path(tenant_id: str, subfolder: Optional[str] = None) -> Path:
    """Resolve and isolate tenant data directory under settings.data_dir/companies/{tenant_id}."""
    clean_id = sanitize_tenant_id(tenant_id)
    base = settings.companies_dir / clean_id

    if subfolder:
        clean_sub = re.sub(r"[^a-zA-Z0-9_\-]", "", subfolder)
        path = base / clean_sub
    else:
        path = base

    path.mkdir(parents=True, exist_ok=True)
    return path


def assert_tenant_access(requested_tenant_id: str, authenticated_tenant_id: str, user_role: str) -> None:
    """Enforce strict cross-tenant boundary unless user possesses ADMIN privileges."""
    if user_role.upper() == "ADMIN":
        return

    clean_req = sanitize_tenant_id(requested_tenant_id)
    clean_auth = sanitize_tenant_id(authenticated_tenant_id)

    if clean_req != clean_auth:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Cross-tenant data access is prohibited.",
        )
