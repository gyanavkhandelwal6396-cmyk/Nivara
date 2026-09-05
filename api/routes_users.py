from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel


from api.auth import get_current_user, require_role, user_store
from api.auth_models import UserPublic, UserRecord, UserRole

router = APIRouter(prefix="/users", tags=["User Administration"])


class UpdateUserRoleRequest(BaseModel):
    role: UserRole
    is_active: Optional[bool] = None


@router.get("/", response_model=List[UserPublic])
def list_users(
    company_id: Optional[str] = None,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """List all registered corporate users."""
    target_company = company_id or (current_user.company_id if current_user.role != UserRole.ADMIN else None)
    users = user_store.list_all(company_id=target_company)
    return [
        UserPublic(
            user_id=u.user_id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            company_id=u.company_id,
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in users
    ]


@router.get("/{user_id}", response_model=UserPublic)
def get_user_by_id(
    user_id: str,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Get single user profile by user_id."""
    u = user_store.get_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    if current_user.role != UserRole.ADMIN and u.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="Access denied to a different tenant's user profile.")
    return UserPublic(
        user_id=u.user_id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        company_id=u.company_id,
        is_active=u.is_active,
        created_at=u.created_at,
    )


@router.put("/{user_id}/role", response_model=UserPublic)
def update_user_role(
    user_id: str,
    req: UpdateUserRoleRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Update role or active status for a user (Admin only)."""
    u = user_store.get_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="User not found")

    with user_store._get_conn() as conn:
        cursor = conn.cursor()
        is_act = 1 if (req.is_active if req.is_active is not None else u.is_active) else 0
        cursor.execute(
            "UPDATE users SET role = ?, is_active = ? WHERE user_id = ?",
            (req.role.value, is_act, user_id),
        )
        conn.commit()

    updated = user_store.get_by_id(user_id)
    return UserPublic(
        user_id=updated.user_id,
        email=updated.email,
        full_name=updated.full_name,
        role=updated.role,
        company_id=updated.company_id,
        is_active=updated.is_active,
        created_at=updated.created_at,
    )
