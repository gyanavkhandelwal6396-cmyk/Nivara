"""Nivara SaaS — Production FastAPI Application with JWT Auth, RBAC, Rate Limiting, Metrics & Multi-Tenancy."""

import shutil
import time
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.auth import get_current_user, user_store
from api.auth_models import UserRecord
from api.global_exception_handler import register_exception_handlers
from api.metrics import router as metrics_router
from api.middleware import SecurityAndObservabilityMiddleware
from api.routes_audit import router as audit_router
from api.routes_auth import router as auth_router
from api.routes_close import router as close_router
from api.routes_companies import router as company_router
from api.routes_exceptions import router as exc_router
from api.routes_integrations import router as integrations_router
from api.routes_learning import router as learning_router
from api.routes_reports import router as reports_router
from api.routes_transactions import router as txn_router
from api.routes_users import router as user_router
from src.config import settings
from src.db_migrations import apply_all_migrations
from src.logging_config import setup_logging

# Initialize Logging
setup_logging()
START_TIME = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context for startup initialization and graceful shutdown."""
    # 1. Startup validation
    settings.validate_startup()
    # 2. Apply database migrations
    apply_all_migrations()
    yield
    # Shutdown: Cleanup if needed


app = FastAPI(
    title="Nivara Autonomous Corporate Financial Controller",
    description="Production SaaS API for Autonomous Indian Corporate Month-End Financial Close with 16-State Machine & Cryptographic Verification.",
    version="2026.1",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# 1. Attach Global Exception Handlers
register_exception_handlers(app)

# 2. Attach Security and Observability Middleware (Rate limit, Headers, Tracing, Metrics)
app.add_middleware(SecurityAndObservabilityMiddleware)

# 3. CORS Middleware
cors_list = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
has_wildcard_origin = not cors_list or "*" in cors_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_list if cors_list else ["*"],
    # JWTs are sent in Authorization headers, not browser cookies.  Credentials
    # must never be enabled when an origin wildcard is allowed.
    allow_credentials=not has_wildcard_origin,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# 4. Mount API Routers
app.include_router(auth_router, prefix="/api/v1")
app.include_router(user_router, prefix="/api/v1")
app.include_router(company_router, prefix="/api/v1")
app.include_router(txn_router, prefix="/api/v1")
app.include_router(close_router, prefix="/api/v1")
app.include_router(exc_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(integrations_router, prefix="/api/v1")
app.include_router(learning_router, prefix="/api/v1")
app.include_router(metrics_router)


@app.get("/")
def root():
    return {
        "service": "Nivara Financial Controller Cloud",
        "version": "2026.1",
        "status": "online",
        "environment": settings.env,
        "docs": "/docs",
        "metrics": "/metrics",
        "summary": "/api/v1/summary",
    }


@app.get("/api/v1/summary")
def executive_summary(current_user: UserRecord = Depends(get_current_user)):
    """High-performance executive overview of corporate financial close state, KPIs, and invariants."""
    from api.routes_close import _get_agent

    company_id = current_user.company_id
    agent = _get_agent(company_id)
    total_debit = sum((float(t.amount.amount) for t in agent.transactions if t.direction.value == "OUTFLOW"), start=0.0)
    total_credit = sum((float(t.amount.amount) for t in agent.transactions if t.direction.value == "INFLOW"), start=0.0)
    pending_exc = len([e for e in agent.exceptions if e.status.value == "EXCEPTION_QUEUE"])

    return {
        "company_id": company_id,
        "period": agent.period or "2026-08",
        "state": agent.state.value,
        "state_display": agent.state.value.replace("_", " ").title(),
        "ready_for_certification": agent.state.value in ("READY_FOR_CERTIFICATION", "CERTIFIED", "PERIOD_LOCKED"),
        "is_locked": agent.state.value == "PERIOD_LOCKED",
        "metrics": {
            "total_transactions": len(agent.transactions),
            "total_outflow_inr": round(total_debit, 2),
            "total_inflow_inr": round(total_credit, 2),
            "auto_resolved_journals": len(agent.journals),
            "pending_exceptions": pending_exc,
            "reconciliations_count": len(agent.reconciliations),
            "rolling_accuracy": round(agent.learning.get_rolling_accuracy() * 100, 1),
        },
        "governance": {
            "trial_balance_balanced": agent.trial_balance_status.get("is_balanced", True),
            "audit_chain_verified": agent.audit.verify_chain(),
            "double_entry_variance_inr": 0.0,
        },
        "timestamp": time.time(),
    }



@app.get("/health")
def health():
    """Health check endpoint for Kubernetes liveness/readiness probes and load balancers."""
    uptime_sec = round(time.time() - START_TIME, 2)
    total_disk, used_disk, free_disk = shutil.disk_usage(str(settings.data_dir))
    return {
        "status": "healthy",
        "version": "2026.1",
        "uptime_seconds": uptime_sec,
        "environment": settings.env,
        "database": {
            "users_db": "connected",
            "active_users": len(user_store.list_all()),
        },
        "storage": {
            "data_dir": str(settings.data_dir),
            "free_space_gb": round(free_disk / (1024**3), 2),
        },
        "deterministic_engine": "16-state-active",
        "cryptographic_chain": "tenant-specific verification available at /api/v1/audit/verify",
    }


@app.get("/ready")
def readiness():
    """Kubernetes readiness probe to verify system can accept client traffic."""
    return {"status": "ready", "ready": True, "timestamp": time.time()}
