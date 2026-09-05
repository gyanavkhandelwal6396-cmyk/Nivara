"""Enterprise Integrations Router: Ingestion Webhooks, API Key Management, and Event Subscriptions."""

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Header, status
from pydantic import BaseModel, Field

from api.auth import get_current_user, require_role
from api.auth_models import UserRecord, UserRole
from src.config import settings
from src.models import PaymentMode, RawTransaction
from src.money import Money

router = APIRouter(prefix="/integrations", tags=["Integrations & Webhooks"])

_db_lock = Lock()


def _get_integrations_db() -> sqlite3.Connection:
    data_dir = settings.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "nivara_integrations.db"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            key_id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            key_hash TEXT NOT NULL,
            prefix TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS webhook_subscriptions (
            subscription_id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            target_url TEXT NOT NULL,
            events TEXT NOT NULL,
            secret TEXT NOT NULL,
            created_at TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.commit()
    return conn


class IncomingTransactionPayload(BaseModel):
    reference_id: str = Field(..., description="External banking or ERP reference ID")
    date: str = Field(..., description="ISO transaction date (YYYY-MM-DD)")
    amount: float = Field(..., gt=0, description="Transaction amount in INR")
    party_name: str = Field(..., description="Counterparty or vendor name")
    payment_mode: str = Field("NEFT", description="Payment mode (NEFT, RTGS, IMPS, UPI, CARD, CHEQUE)")
    narration: str = Field("", description="Transaction narration or line remark")
    dr_cr: str = Field("DR", description="Debit (DR) or Credit (CR)")


class WebhookTransactionBatch(BaseModel):
    source_system: str = Field("CORE_BANKING", description="Source identifier")
    transactions: List[IncomingTransactionPayload]


class APIKeyCreateRequest(BaseModel):
    description: str = Field("External ERP Sync", description="Purpose of API key")


class WebhookSubscriptionRequest(BaseModel):
    target_url: str = Field(..., description="HTTPS endpoint to receive webhook notifications")
    events: List[str] = Field(default_factory=lambda: ["close.completed", "exception.created"])


# ---------------------------------------------------------------------------
# 1. Incoming Webhook Endpoints
# ---------------------------------------------------------------------------

@router.post("/webhook/transactions", status_code=status.HTTP_201_CREATED)
def receive_incoming_transactions(
    payload: WebhookTransactionBatch,
    company_id: str = "demo_company",
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
):
    """Ingest transactions pushed by Core Banking APIs or Enterprise ERP webhooks."""
    # Validate API key if provided
    if x_api_key:
        with _db_lock:
            conn = _get_integrations_db()
            cursor = conn.cursor()
            key_hash = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()
            cursor.execute("SELECT company_id FROM api_keys WHERE key_hash = ? AND is_active = 1", (key_hash,))
            row = cursor.fetchone()
            if row:
                company_id = row[0]

    # Convert to RawTransaction domain models
    from api.routes_close import _get_agent, _persist_agent
    agent = _get_agent(company_id)

    ingested = []
    for t in payload.transactions:
        mode_val = t.payment_mode.upper()
        mode_enum = PaymentMode[mode_val] if mode_val in PaymentMode.__members__ else PaymentMode.NEFT
        is_debit = t.dr_cr.upper().startswith("D")
        money_amt = Money.from_float(t.amount)

        raw_tx = RawTransaction(
            transaction_id=f"WEBHOOK_{uuid4().hex[:8].upper()}",
            date=datetime.strptime(t.date, "%Y-%m-%d").date(),
            particulars=f"{t.party_name} - {t.narration}".strip(" -"),
            debit=money_amt if is_debit else Money(0),
            credit=Money(0) if is_debit else money_amt,
            payment_mode=mode_enum,
            reference=t.reference_id,
            company_id=company_id,
        )
        agent.transactions.append(raw_tx)
        ingested.append(raw_tx.transaction_id)

    # Log to audit trail
    agent.audit.log_action(
        actor="INTEGRATION_WEBHOOK",
        role="SYSTEM",
        action="TRANSACTIONS_INGESTED",
        payload={"source": payload.source_system, "count": len(ingested), "company_id": company_id},
    )
    _persist_agent(company_id)

    return {
        "status": "ingested",
        "company_id": company_id,
        "source": payload.source_system,
        "count": len(ingested),
        "transaction_ids": ingested,
    }


# ---------------------------------------------------------------------------
# 2. Tenant API Key Management
# ---------------------------------------------------------------------------

@router.post("/api-keys")
def create_api_key(
    req: APIKeyCreateRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Generate a high-entropy secret API key for headless system integration (CFO/Admin only)."""
    raw_key = f"niv_live_{secrets.token_urlsafe(32)}"
    key_id = f"KEY_{uuid4().hex[:10].upper()}"
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    prefix = f"{raw_key[:12]}..."
    now_iso = datetime.now(timezone.utc).isoformat()

    with _db_lock:
        conn = _get_integrations_db()
        conn.execute(
            """
            INSERT INTO api_keys (key_id, company_id, key_hash, prefix, description, created_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (key_id, current_user.company_id, key_hash, prefix, req.description, now_iso),
        )
        conn.commit()

    return {
        "key_id": key_id,
        "company_id": current_user.company_id,
        "api_key": raw_key,  # Returned only once upon creation
        "prefix": prefix,
        "description": req.description,
        "created_at": now_iso,
        "warning": "Store this API key securely. It will not be shown again.",
    }


@router.get("/api-keys")
def list_api_keys(
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """List active and revoked API keys for the current tenant."""
    with _db_lock:
        conn = _get_integrations_db()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT key_id, prefix, description, created_at, is_active
            FROM api_keys
            WHERE company_id = ?
            ORDER BY created_at DESC
            """,
            (current_user.company_id,),
        )
        rows = cursor.fetchall()

    return [
        {
            "key_id": r[0],
            "prefix": r[1],
            "description": r[2],
            "created_at": r[3],
            "is_active": bool(r[4]),
        }
        for r in rows
    ]


@router.delete("/api-keys/{key_id}")
def revoke_api_key(
    key_id: str,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Revoke an API key permanently."""
    with _db_lock:
        conn = _get_integrations_db()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE api_keys SET is_active = 0 WHERE key_id = ? AND company_id = ?",
            (key_id, current_user.company_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="API key not found.")

    return {"status": "revoked", "key_id": key_id}


# ---------------------------------------------------------------------------
# 3. Webhook Subscriptions Management
# ---------------------------------------------------------------------------

@router.post("/subscriptions")
def create_webhook_subscription(
    req: WebhookSubscriptionRequest,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Register an outgoing webhook URL to receive events (close completed, exceptions, etc.)."""
    sub_id = f"SUB_{uuid4().hex[:10].upper()}"
    secret = secrets.token_hex(20)
    now_iso = datetime.now(timezone.utc).isoformat()

    with _db_lock:
        conn = _get_integrations_db()
        conn.execute(
            """
            INSERT INTO webhook_subscriptions (subscription_id, company_id, target_url, events, secret, created_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (sub_id, current_user.company_id, req.target_url, json.dumps(req.events), secret, now_iso),
        )
        conn.commit()

    return {
        "subscription_id": sub_id,
        "company_id": current_user.company_id,
        "target_url": req.target_url,
        "events": req.events,
        "secret": secret,
        "created_at": now_iso,
    }


@router.get("/subscriptions")
def list_webhook_subscriptions(
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """List all registered webhook subscriptions for the current tenant."""
    with _db_lock:
        conn = _get_integrations_db()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT subscription_id, target_url, events, secret, created_at, is_active
            FROM webhook_subscriptions
            WHERE company_id = ?
            ORDER BY created_at DESC
            """,
            (current_user.company_id,),
        )
        rows = cursor.fetchall()

    return [
        {
            "subscription_id": r[0],
            "target_url": r[1],
            "events": json.loads(r[2]),
            "secret": f"{r[3][:6]}...",
            "created_at": r[4],
            "is_active": bool(r[5]),
        }
        for r in rows
    ]


@router.delete("/subscriptions/{sub_id}")
def delete_webhook_subscription(
    sub_id: str,
    current_user: UserRecord = Depends(require_role(UserRole.ADMIN, UserRole.CFO)),
):
    """Delete or deactivate an outgoing webhook subscription."""
    with _db_lock:
        conn = _get_integrations_db()
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM webhook_subscriptions WHERE subscription_id = ? AND company_id = ?",
            (sub_id, current_user.company_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Webhook subscription not found.")

    return {"status": "deleted", "subscription_id": sub_id}
