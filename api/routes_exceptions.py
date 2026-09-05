"""Exception queue CRUD endpoints with RBAC guards."""

from typing import Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException

from api.auth import get_current_user, require_role
from api.auth_models import UserRecord, UserRole
from api.routes_close import _get_agent, _persist_agent

router = APIRouter(prefix="/exceptions", tags=["Exception Queue"])


@router.get("/")
def list_exceptions(current_user: UserRecord = Depends(get_current_user)):
    """List all exception queue items (All roles)."""
    agent = _get_agent(current_user.company_id)
    transactions = {transaction.transaction_id: transaction for transaction in agent.transactions}
    items = []
    for exc in agent.exceptions:
        transaction = transactions.get(exc.transaction_id)
        items.append({
            "transaction_id": exc.transaction_id,
            "category": exc.category,
            "account_code": exc.account_code,
            "status": exc.status.value,
            "evidence_score": exc.evidence_score,
            "risk_delta": exc.risk_delta,
            "final_score": exc.final_score,
            "why_chosen": exc.why_chosen,
            "tax_notes": exc.tax_notes,
            "vendor": (transaction.vendor_canonical or transaction.vendor_raw) if transaction else "Unknown vendor",
            "date": str(transaction.date) if transaction else None,
            "particulars": transaction.particulars if transaction else "",
            "amount": str(transaction.amount.amount) if transaction else "0.00",
            "reference": transaction.reference if transaction else None,
        })
    return {"count": len(items), "exceptions": items}


class ApproveRequest(BaseModel):
    auditor: Optional[str] = None


@router.post("/{txn_id}/approve")
def approve_exception(
    txn_id: str,
    req: ApproveRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Accept AI proposal and post the journal (Controller/CFO/Admin)."""
    agent = _get_agent(current_user.company_id)
    try:
        auditor_name = req.auditor or current_user.full_name
        result = agent.approve_exception(txn_id=txn_id, auditor=auditor_name)
        _persist_agent(current_user.company_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


class OverrideRequest(BaseModel):
    corrected_category: str
    corrected_gl_code: str
    reason: str = Field(min_length=3, max_length=500)
    auditor: Optional[str] = None


@router.post("/{txn_id}/override")
def override_exception(
    txn_id: str,
    req: OverrideRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Human override: correct category and GL code, triggers learning loop (Controller/CFO/Admin)."""
    agent = _get_agent(current_user.company_id)
    try:
        auditor_name = req.auditor or current_user.full_name
        result = agent.override_exception(
            txn_id=txn_id,
            corrected_category=req.corrected_category,
            corrected_gl_code=req.corrected_gl_code,
            auditor=auditor_name,
            reason=req.reason,
        )
        _persist_agent(current_user.company_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


class RejectRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/{txn_id}/reject")
def reject_exception(
    txn_id: str,
    req: RejectRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Block and reject a transaction (Controller/CFO/Admin)."""
    agent = _get_agent(current_user.company_id)
    try:
        result = agent.reject_transaction(txn_id=txn_id, auditor=current_user.full_name, reason=req.reason)
        _persist_agent(current_user.company_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
