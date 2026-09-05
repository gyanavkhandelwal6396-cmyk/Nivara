"""Authentication API endpoints: Login, Register, Token Refresh, and User Profile."""

from datetime import datetime, timezone
import jwt
from fastapi import APIRouter, Depends, HTTPException, status

from api.auth import (
    create_tokens,
    get_current_user,
    hash_password,
    security_bearer,
    token_blacklist,
    user_store,
    validate_password,
    verify_password,
)
from api.auth_models import (
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UpdatePasswordRequest,
    UserPublic,
    UserRecord,
    UserRole,
)
from src.config import settings

router = APIRouter(prefix="/auth", tags=["Authentication & Identity"])


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest):
    """Authenticate with corporate email and password to receive JWT access and refresh tokens."""
    user = user_store.get_by_email(req.email)
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended. Contact your financial system administrator.",
        )

    return create_tokens(user)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest):
    """Bootstrap a new tenant's first corporate user and return JWT tokens.

    Joining an existing tenant is intentionally not public: an unauthenticated
    caller must not be able to select another company's identifier and grant
    themselves a finance role.
    """
    validate_password(req.password)
    if req.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System administrator accounts must be provisioned by an existing administrator.",
        )
    tenant_config_exists = (settings.companies_dir / req.company_id / "config.json").exists()
    if tenant_config_exists or user_store.list_all(company_id=req.company_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This tenant already exists. Ask a tenant administrator to provision your account.",
        )
    user = user_store.create_user(req)
    return create_tokens(user)


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(req: RefreshTokenRequest):
    """Exchange a valid refresh token for a new access token pair."""
    if token_blacklist.is_revoked(req.refresh_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token has been revoked")

    try:
        payload = jwt.decode(req.refresh_token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        if payload.get("token_type") != "refresh":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token type")

        user_id = payload.get("sub")
        user = user_store.get_by_id(user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")

        # Invalidate old refresh token (refresh token rotation)
        token_blacklist.revoke(req.refresh_token)
        return create_tokens(user)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired. Re-authenticate.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")


@router.get("/me", response_model=UserPublic)
def get_current_user_profile(user: UserRecord = Depends(get_current_user)):
    """Retrieve profile and RBAC role of currently logged-in user."""
    return UserPublic(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        company_id=user.company_id,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/logout")
def logout(
    user: UserRecord = Depends(get_current_user),
    bearer = Depends(security_bearer),
):
    """Log out current session and revoke the access token."""
    if bearer and bearer.credentials:
        token_blacklist.revoke(bearer.credentials)
    return {"status": "logged_out", "message": "Session terminated and token revoked successfully"}


@router.put("/update-password")
def update_password(req: UpdatePasswordRequest, user: UserRecord = Depends(get_current_user)):
    """Update current user password with strength validation."""
    if not verify_password(req.current_password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password incorrect")

    user_store.update_password(user.user_id, req.new_password)
    return {"status": "success", "message": "Password updated successfully"}
