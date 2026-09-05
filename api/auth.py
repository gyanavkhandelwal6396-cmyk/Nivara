import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional, Set
from uuid import uuid4

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, APIKeyHeader

from api.auth_models import (
    RegisterRequest,
    TokenResponse,
    UserPublic,
    UserRecord,
    UserRole,
)
from src.config import settings

# Security Contexts
security_bearer = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# Legacy API-Key map for backward compatibility with scripts & existing tests
_LEGACY_KEYS = {
    "nivara-demo-key-2026": ("admin@nivara.ai", UserRole.ADMIN, "demo_company"),
    "nivara-test-key-2026": ("tester@nivara.ai", UserRole.CFO, "test_company"),
}


class TokenBlacklist:
    """In-memory revoked token set (can be extended to Redis for distributed deployments)."""

    def __init__(self):
        self._revoked: Set[str] = set()

    def revoke(self, token: str) -> None:
        self._revoked.add(token)

    def is_revoked(self, token: str) -> bool:
        return token in self._revoked


token_blacklist = TokenBlacklist()


def validate_password(password: str) -> None:
    """Validate enterprise password policy: min 8 chars, 1 uppercase, 1 lowercase, 1 digit, 1 special char."""
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long.",
        )
    if not re.search(r"[A-Z]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one uppercase letter.",
        )
    if not re.search(r"[a-z]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one lowercase letter.",
        )
    if not re.search(r"\d", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one digit.",
        )
    if not re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>\/?~`]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one special character.",
        )



def hash_password(password: str) -> str:
    """Hash password using bcrypt with automatic salt."""
    pw_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against stored bcrypt hash."""
    try:
        pw_bytes = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(pw_bytes, hashed_password.encode("utf-8"))
    except Exception:
        return False


class UserStore:
    """SQLite-backed user identity and tenant registry."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or (settings.data_dir / "users.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._seed_default_users()

    def _get_conn(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        """Create users table with email index."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    hashed_password TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _seed_default_users(self) -> None:
        """Seed local-development identities only; production requires provisioning."""
        if settings.env.lower() in ("production", "prod", "staging"):
            return
        defaults = [
            (
                "USR_ADMIN_01",
                settings.admin_default_email,
                settings.admin_default_password,
                "System Administrator",
                UserRole.ADMIN,
                "demo_company",
            ),
            (
                "USR_CFO_01",
                "cfo@nivara.ai",
                "NivaraCFO2026!",
                "Sarah Jenkins (CFO)",
                UserRole.CFO,
                "demo_company",
            ),
            (
                "USR_CONTROLLER_01",
                "controller@nivara.ai",
                "NivaraController2026!",
                "Alex Vance (Senior Controller)",
                UserRole.CONTROLLER,
                "demo_company",
            ),
            (
                "USR_VIEWER_01",
                "auditor@nivara.ai",
                "NivaraAuditor2026!",
                "External Statutory Auditor",
                UserRole.VIEWER,
                "demo_company",
            ),
        ]

        with self._get_conn() as conn:
            cursor = conn.cursor()
            for uid, email, password, name, role, comp in defaults:
                cursor.execute("SELECT user_id FROM users WHERE email = ?", (email,))
                if not cursor.fetchone():
                    hashed = hash_password(password)
                    cursor.execute(
                        """
                        INSERT INTO users (user_id, email, hashed_password, full_name, role, company_id, is_active, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                        """,
                        (uid, email, hashed, name, role.value, comp, datetime.now(timezone.utc).isoformat()),
                    )
            conn.commit()

    def create_user(self, req: RegisterRequest) -> UserRecord:
        """Register a new user in the system."""
        validate_password(req.password)
        user_id = f"USR_{uuid4().hex[:10].upper()}"
        hashed = hash_password(req.password)
        now = datetime.now(timezone.utc).isoformat()

        with self._get_conn() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    INSERT INTO users (user_id, email, hashed_password, full_name, role, company_id, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (user_id, req.email.lower(), hashed, req.full_name, req.role.value, req.company_id, now),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise HTTPException(status_code=400, detail=f"User with email '{req.email}' already exists.")

        return UserRecord(
            user_id=user_id,
            email=req.email.lower(),
            hashed_password=hashed,
            full_name=req.full_name,
            role=req.role,
            company_id=req.company_id,
            is_active=True,
            created_at=now,
        )

    def get_by_email(self, email: str) -> Optional[UserRecord]:
        """Fetch user record by email."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT user_id, email, hashed_password, full_name, role, company_id, is_active, created_at FROM users WHERE email = ?",
                (email.lower(),),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return UserRecord(
                user_id=row[0],
                email=row[1],
                hashed_password=row[2],
                full_name=row[3],
                role=UserRole(row[4]),
                company_id=row[5],
                is_active=bool(row[6]),
                created_at=row[7],
            )

    def get_by_id(self, user_id: str) -> Optional[UserRecord]:
        """Fetch user record by user_id."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT user_id, email, hashed_password, full_name, role, company_id, is_active, created_at FROM users WHERE user_id = ?",
                (user_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return UserRecord(
                user_id=row[0],
                email=row[1],
                hashed_password=row[2],
                full_name=row[3],
                role=UserRole(row[4]),
                company_id=row[5],
                is_active=bool(row[6]),
                created_at=row[7],
            )

    def list_all(self, company_id: Optional[str] = None) -> List[UserRecord]:
        """List all users, optionally filtered by company."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            if company_id:
                cursor.execute(
                    "SELECT user_id, email, hashed_password, full_name, role, company_id, is_active, created_at FROM users WHERE company_id = ?",
                    (company_id,),
                )
            else:
                cursor.execute("SELECT user_id, email, hashed_password, full_name, role, company_id, is_active, created_at FROM users")
            rows = cursor.fetchall()
            return [
                UserRecord(
                    user_id=r[0],
                    email=r[1],
                    hashed_password=r[2],
                    full_name=r[3],
                    role=UserRole(r[4]),
                    company_id=r[5],
                    is_active=bool(r[6]),
                    created_at=r[7],
                )
                for r in rows
            ]

    def update_password(self, user_id: str, new_password_plain: str) -> None:
        """Validate and update password for user."""
        validate_password(new_password_plain)
        new_hashed = hash_password(new_password_plain)
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET hashed_password = ? WHERE user_id = ?", (new_hashed, user_id))
            conn.commit()


# Global Singleton User Store
user_store = UserStore()


# Token Creation & Verification Utilities
def create_tokens(user: UserRecord) -> TokenResponse:
    """Generate signed JWT access token and refresh token with unique JTI."""
    now = datetime.now(timezone.utc)
    access_exp = now + timedelta(minutes=settings.access_token_expire_minutes)
    refresh_exp = now + timedelta(days=settings.refresh_token_expire_days)

    access_payload = {
        "jti": str(uuid4()),
        "sub": user.user_id,
        "email": user.email,
        "role": user.role.value,
        "company_id": user.company_id,
        "token_type": "access",
        "exp": int(access_exp.timestamp()),
        "iat": int(now.timestamp()),
    }

    refresh_payload = {
        "jti": str(uuid4()),
        "sub": user.user_id,
        "token_type": "refresh",
        "exp": int(refresh_exp.timestamp()),
        "iat": int(now.timestamp()),
    }

    access_token = jwt.encode(access_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    refresh_token = jwt.encode(refresh_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserPublic(
            user_id=user.user_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            company_id=user.company_id,
            is_active=user.is_active,
            created_at=user.created_at,
        ),
    )


def get_current_user(
    bearer: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    api_key: Optional[str] = Security(api_key_header),
) -> UserRecord:
    """FastAPI dependency resolving current authenticated user from Bearer JWT or API-Key."""
    # 1. Check Bearer Token
    if bearer and bearer.credentials:
        token = bearer.credentials
        if token_blacklist.is_revoked(token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked or session ended. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
            if payload.get("token_type") != "access":
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
            user_id = payload.get("sub")
            user = user_store.get_by_id(user_id)
            if not user or not user.is_active:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
            return user
        except jwt.ExpiredSignatureError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token expired")
        except jwt.InvalidTokenError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")

    # 2. Check Legacy API Key (for backward compatibility)
    if api_key and api_key in _LEGACY_KEYS:
        email, role, comp = _LEGACY_KEYS[api_key]
        user = user_store.get_by_email(email)
        if user:
            return user
        return UserRecord(
            user_id=f"KEY_{api_key[:8]}",
            email=email,
            hashed_password="",
            full_name="API Service Account",
            role=role,
            company_id=comp,
            is_active=True,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    # 3. No credentials provided or invalid
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )



def require_role(*allowed_roles: UserRole) -> Callable:
    """Dependency factory enforcing Role-Based Access Control on endpoints."""

    def _role_checker(user: UserRecord = Depends(get_current_user)) -> UserRecord:
        if user.role not in allowed_roles and user.role != UserRole.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Operation requires one of {[r.value for r in allowed_roles]}. Current role: {user.role.value}",
            )
        return user

    return _role_checker


def get_tenant(user: UserRecord = Depends(get_current_user)) -> str:
    """Extract tenant company_id from authenticated user context."""
    return user.company_id
