"""Authentication & RBAC Pydantic data models."""

from datetime import datetime, timezone
from enum import Enum
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class UserRole(str, Enum):
    """SaaS Role-Based Access Control hierarchy."""
    ADMIN = "ADMIN"            # Full system administration, user management, tenant config
    CFO = "CFO"                # CFO governance: certification, terminal locking, all approvals
    CONTROLLER = "CONTROLLER"  # Senior Controller: run close, approve/override/reject exceptions
    VIEWER = "VIEWER"          # Read-only audit access to ledgers, reports, and dashboards


class UserRecord(BaseModel):
    """User record stored in database."""
    user_id: str
    email: str
    hashed_password: str
    full_name: str
    role: UserRole
    company_id: str
    is_active: bool = True
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class UserPublic(BaseModel):
    """Public user response model without password."""
    user_id: str
    email: str
    full_name: str
    role: UserRole
    company_id: str
    is_active: bool
    created_at: str


class LoginRequest(BaseModel):
    """Login credentials payload."""
    email: str
    password: str


class RegisterRequest(BaseModel):
    """User registration payload."""
    email: str
    password: str
    full_name: str
    role: UserRole = UserRole.CONTROLLER
    company_id: str = "demo_company"

    @field_validator("company_id")
    @classmethod
    def validate_company_id(cls, company_id: str) -> str:
        """Keep tenant identifiers safe for the filesystem-backed tenant stores."""
        value = company_id.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("company_id may contain only letters, numbers, underscores, and hyphens")
        return value


class TokenResponse(BaseModel):
    """OAuth2 / JWT Token response."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class RefreshTokenRequest(BaseModel):
    """Token refresh payload."""
    refresh_token: str


class UpdatePasswordRequest(BaseModel):
    """Password update payload."""
    current_password: str
    new_password: str
