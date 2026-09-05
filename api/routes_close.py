"""Month-end close trigger, async background execution, certification, locking, and status endpoints with RBAC."""

import asyncio
from datetime import datetime, timezone
import logging
from collections import OrderedDict
from threading import Lock
from typing import Any, Dict, Optional
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel

from api.auth import get_current_user, require_role
from api.auth_models import UserRecord, UserRole
from src.errors import ControllerStateError, PeriodLockError
from src.close_state_store import CloseStateStore

logger = logging.getLogger("nivara.api.close")
router = APIRouter(prefix="/close", tags=["Month-End Close"])


class TenantAgentCache:
    """Thread-safe LRU cache for multi-tenant financial controller agent instances."""

    def __init__(self, capacity: int = 64):
        self.capacity = capacity
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._lock = Lock()

    def get(self, company_id: str):
        with self._lock:
            if company_id in self._cache:
                self._cache.move_to_end(company_id)
                return self._cache[company_id]
            from src.controller_agent import FinancialControllerAgent
            agent = FinancialControllerAgent(company_id=company_id)
            restored = CloseStateStore(company_id).load(agent)
            if not restored and company_id in ("demo_company", "NIVARA_CORP") and len(agent.transactions) == 0:
                from datetime import date
                from src.models import RawTransaction, PaymentMode
                from src.money import Money
                demo_txns = [
                    RawTransaction(date=date(2026, 8, 5), particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026", debit=Money("74210.00"), payment_mode=PaymentMode.UPI, vendor_raw="AWS CLOUD EMEA", company_id=company_id),
                    RawTransaction(date=date(2026, 8, 12), particulars="NEFT-OFFICE RENT AUG WEWORK", debit=Money("185000.00"), payment_mode=PaymentMode.NEFT, vendor_raw="WEWORK INDIA", company_id=company_id),
                    RawTransaction(date=date(2026, 8, 18), particulars="SHARDUL AMARCHAND CORP TAX ADVISORY RETAINER", debit=Money("75000.00"), payment_mode=PaymentMode.NEFT, vendor_raw="SHARDUL AMARCHAND", company_id=company_id),
                    RawTransaction(date=date(2026, 8, 20), particulars="SALARY PAYROLL AUGUST 2026", debit=Money("1250000.00"), payment_mode=PaymentMode.NEFT, vendor_raw="INTERNAL PAYROLL", company_id=company_id),
                    RawTransaction(date=date(2026, 8, 22), particulars="AMAZON INDIA APPLE MACBOOK PRO M3 MAX 64GB", debit=Money("249900.00"), payment_mode=PaymentMode.NEFT, vendor_raw="AMAZON INDIA", company_id=company_id),
                    RawTransaction(date=date(2026, 8, 25), particulars="UNKNOWN VENDOR XYZ SERVICES", debit=Money("45000.00"), payment_mode=PaymentMode.UPI, vendor_raw="XYZ SERVICES", company_id=company_id),
                ]
                agent.run_month_end("2026-08", demo_txns)
                CloseStateStore(company_id).save(agent)
            if len(self._cache) >= self.capacity:
                evicted_company_id, evicted_agent = self._cache.popitem(last=False)
                CloseStateStore(evicted_company_id).save(evicted_agent)
            self._cache[company_id] = agent
            return agent

    def persist(self, company_id: str) -> Dict[str, Any]:
        """Save the cached tenant controller after a state-changing operation."""
        with self._lock:
            agent = self._cache.get(company_id)
            if agent is None:
                raise KeyError(f"No active controller for tenant '{company_id}'")
            return CloseStateStore(company_id).save(agent)


agent_cache = TenantAgentCache()


def _get_agent(company_id: str):
    return agent_cache.get(company_id)


def _persist_agent(company_id: str) -> Dict[str, Any]:
    return agent_cache.persist(company_id)


# In-memory background task registry for asynchronous close executions
_async_tasks: Dict[str, Dict[str, Any]] = {}
_tasks_lock = Lock()


class CloseRequest(BaseModel):
    period: str
    enable_tier4_llm: bool = False
    enable_ensemble: bool = False


class CertifyRequest(BaseModel):
    auditor: str = "Chief Financial Officer"
    notes: str = "Month-end close certified"


class LockRequest(BaseModel):
    actor: str = "Chief Financial Officer"


class CloseTaskCancelled(Exception):
    """Internal signal used to abort a worker at a deterministic progress boundary."""


def _queue_close_task(company_id: str, email: str, req: CloseRequest) -> str:
    task_id = f"TASK_CLOSE_{uuid4().hex[:12].upper()}"
    with _tasks_lock:
        _async_tasks[task_id] = {
            "task_id": task_id,
            "company_id": company_id,
            "period": req.period,
            "enable_tier4_llm": req.enable_tier4_llm,
            "enable_ensemble": req.enable_ensemble,
            "status": "PENDING",
            "progress": 0.0,
            "current_step": "Queued for execution",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "created_by": email,
            "cancel_requested": False,
        }
    return task_id


def _restore_last_verified_snapshot(company_id: str, agent: Any) -> None:
    """Best-effort rollback for a cancelled or failed worker."""
    try:
        CloseStateStore(company_id).load(agent)
    except Exception:
        logger.exception("Could not restore the last verified close state for tenant %s", company_id)


def _run_close_background(task_id: str, company_id: str, req: CloseRequest):
    """Worker function for async background close."""
    with _tasks_lock:
        if _async_tasks[task_id].get("cancel_requested"):
            _async_tasks[task_id]["status"] = "CANCELLED"
            _async_tasks[task_id]["completed_at"] = datetime.now(timezone.utc).isoformat()
            return
        _async_tasks[task_id]["status"] = "RUNNING"
        _async_tasks[task_id]["started_at"] = datetime.now(timezone.utc).isoformat()

    agent = None
    try:
        agent = _get_agent(company_id)
        def progress_cb(info_or_pct: Any, msg: Optional[str] = None):
            with _tasks_lock:
                if task_id in _async_tasks:
                    if _async_tasks[task_id].get("cancel_requested"):
                        raise CloseTaskCancelled()
                    if isinstance(info_or_pct, dict):
                        _async_tasks[task_id]["progress"] = round(info_or_pct.get("progress", 0.0) * 100, 1)
                        _async_tasks[task_id]["current_step"] = info_or_pct.get("message", "")
                    else:
                        _async_tasks[task_id]["progress"] = round(float(info_or_pct) * 100, 1)
                        _async_tasks[task_id]["current_step"] = msg or ""

        result = agent.run_month_end(
            period=req.period,
            raw_txns=agent.transactions if agent.transactions else [],
            enable_tier4_llm=req.enable_tier4_llm,
            enable_ensemble=req.enable_ensemble,
            progress_callback=progress_cb,
        )
        persistence = _persist_agent(company_id)
        with _tasks_lock:
            _async_tasks[task_id]["status"] = "COMPLETED"
            _async_tasks[task_id]["progress"] = 100.0
            _async_tasks[task_id]["result"] = result
            _async_tasks[task_id]["persistence"] = persistence
            _async_tasks[task_id]["completed_at"] = datetime.now(timezone.utc).isoformat()
    except CloseTaskCancelled:
        # The preceding verified snapshot includes any uploaded statement and
        # remains the source of truth; never retain an in-memory partial run.
        if agent is not None:
            _restore_last_verified_snapshot(company_id, agent)
        with _tasks_lock:
            _async_tasks[task_id]["status"] = "CANCELLED"
            _async_tasks[task_id]["current_step"] = "Cancelled; restored the last verified close state"
            _async_tasks[task_id]["completed_at"] = datetime.now(timezone.utc).isoformat()
    except Exception as e:
        logger.exception(f"Background close task {task_id} failed: {e}")
        # A failed worker must not become an unverified in-memory source of truth.
        if agent is not None:
            _restore_last_verified_snapshot(company_id, agent)
        with _tasks_lock:
            _async_tasks[task_id]["status"] = "FAILED"
            _async_tasks[task_id]["error"] = str(e)
            _async_tasks[task_id]["completed_at"] = datetime.now(timezone.utc).isoformat()


@router.post("/run")
def run_close(
    req: CloseRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Synchronously trigger 16-state month-end close for a period (Controller/CFO/Admin)."""
    agent = _get_agent(current_user.company_id)
    try:
        result = agent.run_month_end(
            period=req.period,
            raw_txns=agent.transactions if agent.transactions else [],
            enable_tier4_llm=req.enable_tier4_llm,
            enable_ensemble=req.enable_ensemble,
        )
        _persist_agent(current_user.company_id)
        return result
    except (ControllerStateError, PeriodLockError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/run-async")
def run_close_async(
    req: CloseRequest,
    background_tasks: BackgroundTasks,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Asynchronously trigger 16-state month-end close in background and return task tracker ID."""
    task_id = _queue_close_task(current_user.company_id, current_user.email, req)

    background_tasks.add_task(_run_close_background, task_id, current_user.company_id, req)

    return {
        "status": "queued",
        "task_id": task_id,
        "period": req.period,
        "company_id": current_user.company_id,
        "check_status_url": f"/api/v1/close/tasks/{task_id}",
    }


@router.post("/tasks/{task_id}/cancel")
def cancel_close_task(task_id: str, current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER))):
    """Request safe cancellation at the next deterministic close progress boundary."""
    with _tasks_lock:
        task = _async_tasks.get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Close task '{task_id}' not found.")
        if task["company_id"] != current_user.company_id and current_user.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Access denied to other tenant's task.")
        if task["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
            raise HTTPException(status_code=409, detail=f"Close task is already {task['status'].lower()}.")
        task["cancel_requested"] = True
        task["current_step"] = "Cancellation requested"
    return {"task_id": task_id, "status": "CANCELLATION_REQUESTED"}


@router.post("/tasks/{task_id}/retry")
def retry_close_task(
    task_id: str,
    background_tasks: BackgroundTasks,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO, UserRole.CONTROLLER)),
):
    """Retry a cancelled or failed close from its last verified tenant snapshot."""
    with _tasks_lock:
        previous = _async_tasks.get(task_id)
        if not previous:
            raise HTTPException(status_code=404, detail=f"Close task '{task_id}' not found.")
        if previous["company_id"] != current_user.company_id and current_user.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Access denied to other tenant's task.")
        if previous["status"] not in ("FAILED", "CANCELLED"):
            raise HTTPException(status_code=409, detail="Only failed or cancelled close tasks can be retried.")
        req = CloseRequest(
            period=previous["period"],
            enable_tier4_llm=previous.get("enable_tier4_llm", False),
            enable_ensemble=previous.get("enable_ensemble", False),
        )
    retry_task_id = _queue_close_task(current_user.company_id, current_user.email, req)
    background_tasks.add_task(_run_close_background, retry_task_id, current_user.company_id, req)
    return {"status": "queued", "task_id": retry_task_id, "retry_of": task_id, "period": req.period}


@router.get("/tasks/{task_id}")
def get_close_task_status(
    task_id: str,
    current_user: UserRecord = Depends(get_current_user),
):
    """Poll progress status and result of asynchronous close execution."""
    with _tasks_lock:
        task = _async_tasks.get(task_id)

    if not task:
        raise HTTPException(status_code=404, detail=f"Close task '{task_id}' not found.")
    if task["company_id"] != current_user.company_id and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied to other tenant's task.")

    return task


@router.get("/stream/{task_id}")
async def stream_close_progress(
    task_id: str,
    current_user: UserRecord = Depends(get_current_user),
):
    """Server-Sent Events (SSE) streaming progress of background month-end close execution."""
    from fastapi.responses import StreamingResponse
    import json

    with _tasks_lock:
        task = _async_tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Close task '{task_id}' not found.")
    if task["company_id"] != current_user.company_id and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied to other tenant's task.")

    async def event_generator():
        last_progress = -1.0
        while True:
            with _tasks_lock:
                current_task = _async_tasks.get(task_id, {})
                t_status = current_task.get("status", "UNKNOWN")
                t_progress = current_task.get("progress", 0.0)
                t_step = current_task.get("current_step", "")
                t_error = current_task.get("error")

            # Emit update if progress changed or terminal status
            if t_progress != last_progress or t_status in ("COMPLETED", "FAILED"):
                last_progress = t_progress
                payload = {
                    "task_id": task_id,
                    "status": t_status,
                    "progress": t_progress,
                    "step": t_step,
                    "error": t_error,
                }
                yield f"data: {json.dumps(payload)}\n\n"

            if t_status in ("COMPLETED", "FAILED"):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/history")
def get_close_history(current_user: UserRecord = Depends(get_current_user)):
    """List historical asynchronous close task executions for the authenticated tenant."""
    with _tasks_lock:
        history = [
            t for t in _async_tasks.values()
            if t["company_id"] == current_user.company_id or current_user.role == UserRole.ADMIN
        ]
    return sorted(history, key=lambda x: x.get("created_at", ""), reverse=True)


@router.post("/certify")
def certify_close(
    req: CertifyRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """State 15: Human CFO certification of month-end close (CFO/Admin only)."""
    agent = _get_agent(current_user.company_id)
    try:
        result = agent.certify_period(auditor=req.auditor or current_user.full_name, notes=req.notes)
        _persist_agent(current_user.company_id)
        return result
    except ControllerStateError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/lock")
def lock_close(
    req: LockRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """State 16: Terminal immutable seal of accounting period (CFO/Admin only)."""
    agent = _get_agent(current_user.company_id)
    try:
        result = agent.lock_period(actor=req.actor or current_user.full_name)
        _persist_agent(current_user.company_id)
        return result
    except ControllerStateError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/status")
def close_status(current_user: UserRecord = Depends(get_current_user)):
    """Get current close status (All authenticated roles)."""
    agent = _get_agent(current_user.company_id)
    return {
        "company_id": current_user.company_id,
        "state": agent.state.value,
        "period": agent.period,
        "auto_resolved_count": len(agent.journals),
        "exceptions_count": len(agent.exceptions),
        "persistence": CloseStateStore(current_user.company_id).status(),
    }


@router.get("/summary/{period}")
def close_summary(period: str, current_user: UserRecord = Depends(get_current_user)):
    """Get full close summary for a period (All authenticated roles)."""
    agent = _get_agent(current_user.company_id)
    return {
        "period": period,
        "company_id": current_user.company_id,
        "state": agent.state.value,
        "auto_resolved_count": len(agent.journals),
        "exceptions_count": len(agent.exceptions),
        "reconciliations_count": len(agent.reconciliations),
        "rolling_accuracy": agent.learning.get_rolling_accuracy(),
        "audit_chain_ok": agent.audit.verify_chain(),
    }


@router.get("/reconciliation/{period}")
def reconciliation_results(period: str, current_user: UserRecord = Depends(get_current_user)):
    """Return the durable reconciliation outcome for the active tenant close."""
    agent = _get_agent(current_user.company_id)
    reports = agent.reconciliations if agent.period == period else []
    clear_statuses = {"MATCHED", "MATCHED_4WAY", "MICRO_VARIANCE"}
    return {
        "company_id": current_user.company_id,
        "period": period,
        "count": len(reports),
        "clear_count": sum(report.status.value in clear_statuses for report in reports),
        "attention_count": sum(report.status.value not in clear_statuses for report in reports),
        "reports": [
            {
                "status": report.status.value,
                "bank_transaction_id": report.bank_txn_id,
                "bank_amount": report.bank_amount.to_json(),
                "invoice_amount": report.invoice_amount.to_json() if report.invoice_amount else None,
                "variance": report.variance.to_json(),
                "invoice": report.invoice_ref,
                "purchase_order": report.po_ref,
                "goods_receipt": report.grn_ref,
                "notes": report.notes,
            }
            for report in reports
        ],
    }
