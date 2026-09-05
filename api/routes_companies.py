"""Multi-tenant company onboarding and profile management endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from api.auth import get_current_user, require_role
from api.auth_models import UserRecord, UserRole
from src.company_profile import CompanyProfile
from src.config import settings

router = APIRouter(prefix="/companies", tags=["Tenant & Company Administration"])


@router.get("/", response_model=List[CompanyProfile])
def list_companies(current_user: UserRecord = Depends(require_role(UserRole.ADMIN))):
    """List all registered corporate tenant profiles (Admin only)."""
    companies = []
    comp_dir = settings.companies_dir
    comp_dir.mkdir(parents=True, exist_ok=True)

    for p in comp_dir.iterdir():
        if p.is_dir() and (p / "config.json").exists():
            companies.append(CompanyProfile.load(company_id=p.name))

    if not companies:
        companies.append(CompanyProfile.load("demo_company"))

    return companies


@router.get("/current", response_model=CompanyProfile)
def get_current_company_profile(current_user: UserRecord = Depends(get_current_user)):
    """Get company profile for the authenticated tenant."""
    return CompanyProfile.load(company_id=current_user.company_id)


@router.post("/onboard", response_model=CompanyProfile, status_code=status.HTTP_201_CREATED)
def onboard_company(
    profile: CompanyProfile,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Onboard a new corporate tenant with legal credentials, audit ledger, and welcome alerts (Admin only)."""
    profile.save()

    # 1. Provision isolated tenant directory
    comp_dir = settings.companies_dir / profile.company_id
    comp_dir.mkdir(parents=True, exist_ok=True)

    # 2. Initialize isolated cryptographic audit ledger (Genesis block)
    from src.audit_logger import AuditLogger
    audit = AuditLogger(company_id=profile.company_id)
    audit.log_action(
        actor=current_user.email,
        role=current_user.role.value,
        action="TENANT_PROVISIONED",
        payload={"company_id": profile.company_id, "legal_name": profile.legal_name, "cin": profile.cin},
    )

    # 3. Emit welcome notification
    try:
        from src.notifications import NotificationService
        notif = NotificationService(company_id=profile.company_id)
        notif.send_alert(
            title="Tenant Provisioned",
            message=f"Corporate tenant '{profile.legal_name}' ({profile.company_id}) successfully onboarded to Nivara Cloud.",
            level="INFO",
        )
    except Exception:
        pass

    return profile


@router.put("/current", response_model=CompanyProfile)
def update_current_company_profile(
    profile: CompanyProfile,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Update statutory settings, PAN, TAN, GSTIN, or thresholds for the tenant."""
    profile.company_id = current_user.company_id  # Ensure tenant cannot overwrite other companies
    profile.save()
    return profile


@router.delete("/{company_id}")
def deactivate_company(
    company_id: str,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Soft-deactivate a corporate tenant while retaining cryptographic audit ledger."""
    from datetime import datetime, timezone
    comp_dir = settings.companies_dir / company_id
    if not comp_dir.exists():
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found.")

    marker_file = comp_dir / ".deactivated"
    marker_file.write_text(f"Deactivated by {current_user.email} at {datetime.now(timezone.utc).isoformat()}")
    return {"status": "deactivated", "company_id": company_id, "data_retained": True}


@router.get("/{company_id}/usage")
def get_company_usage(
    company_id: str,
    current_user: UserRecord = Depends(get_current_user),
):
    """Get tenant resource usage statistics: journal count, audit blocks, storage footprint."""
    from pathlib import Path
    if company_id != current_user.company_id and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied to tenant metrics.")

    from src.audit_logger import AuditLogger
    audit = AuditLogger(company_id=company_id)
    blocks = audit.get_all_blocks()

    comp_dir = settings.companies_dir / company_id
    storage_bytes = 0
    if comp_dir.exists():
        storage_bytes += sum(f.stat().st_size for f in comp_dir.glob("**/*") if f.is_file())

    db_file = Path(audit.db_path)
    if db_file.exists():
        storage_bytes += db_file.stat().st_size

    is_active = True
    if comp_dir.exists() and (comp_dir / ".deactivated").exists():
        is_active = False

    return {
        "company_id": company_id,
        "is_active": is_active,
        "audit_blocks_count": len(blocks),
        "storage_used_bytes": storage_bytes,
        "storage_used_kb": round(storage_bytes / 1024, 2),
        "last_audit_timestamp": blocks[-1].timestamp if blocks else None,
    }
