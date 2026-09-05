"""Governed access to tenant-scoped supervised-training exports."""

from fastapi import APIRouter, Depends, HTTPException, Response

from api.auth import require_role
from api.auth_models import UserRecord, UserRole
from api.routes_close import _get_agent
from src.model_governance import (
    CandidateRegistration,
    EvaluationRegistration,
    ModelGovernanceStore,
    PromotionApproval,
)

router = APIRouter(prefix="/learning", tags=["Learning Governance"])


def _governance(company_id: str) -> ModelGovernanceStore:
    return ModelGovernanceStore(company_id)


def _audit_model_action(company_id: str, actor: UserRecord, action: str, payload: dict) -> None:
    _get_agent(company_id).audit.log(
        actor=actor.email,
        role=actor.role.value,
        action=action,
        payload=payload,
    )


@router.get("/training-dataset")
def training_dataset_status(
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Return the reviewed-example count without exposing training records."""
    agent = _get_agent(current_user.company_id)
    return agent.learning.get_training_dataset_stats()


@router.get("/training-dataset/export")
def export_training_dataset(
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Download a tenant's redacted, human-reviewed JSONL training dataset."""
    agent = _get_agent(current_user.company_id)
    payload = agent.learning.export_training_dataset()
    return Response(
        content=payload,
        media_type="application/jsonl",
        headers={
            "Content-Disposition": "attachment; filename=verified_corrections.jsonl",
            "Cache-Control": "no-store",
        },
    )


@router.get("/model-status")
def model_status(
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Return tenant-local model registry and governance-ledger integrity."""
    return _governance(current_user.company_id).status()


@router.post("/model-candidates", status_code=201)
def register_model_candidate(
    request: CandidateRegistration,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Register immutable metadata from a completed offline training run."""
    try:
        result = _governance(current_user.company_id).register_candidate(request, current_user.email)
        _audit_model_action(current_user.company_id, current_user, "MODEL_CANDIDATE_REGISTERED", {
            "candidate_id": request.candidate_id,
            "event_id": result["event_id"],
            "dataset_sha256": request.manifest.get("dataset_sha256"),
        })
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/model-evaluations", status_code=201)
def register_model_evaluation(
    request: EvaluationRegistration,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Register a schema-enforced evaluation report for a known candidate."""
    try:
        result = _governance(current_user.company_id).register_evaluation(request, current_user.email)
        _audit_model_action(current_user.company_id, current_user, "MODEL_EVALUATION_REGISTERED", {
            "candidate_id": request.candidate_id,
            "event_id": result["event_id"],
            "dataset_sha256": request.report.get("dataset_sha256"),
        })
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/model-promotions", status_code=201)
def promote_model_candidate(
    request: PromotionApproval,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN)),
):
    """Promote only an evaluated tenant adapter that passes every policy gate."""
    try:
        result = _governance(current_user.company_id).promote(request, current_user.email)
        _audit_model_action(current_user.company_id, current_user, "MODEL_PROMOTED", {
            "candidate_id": request.candidate_id,
            "evaluation_id": request.evaluation_id,
            "event_id": result["event_id"],
            "model_version": result["model_version"],
            "approval_id": request.approval_id,
            "rollback_target": request.rollback_target,
        })
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
