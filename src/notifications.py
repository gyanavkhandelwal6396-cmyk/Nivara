"""Webhook & notification system for exception escalation, drift alerts, and audit events."""

import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

import httpx

from src.config import settings

logger = logging.getLogger("nivara.notifications")


class NotificationStore:
    """SQLite-backed persistent notification ledger for tenant auditability."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or (settings.data_dir / "notifications.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=10.0)

    def _init_db(self) -> None:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS notification_history (
                    id TEXT PRIMARY KEY,
                    company_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    urgency TEXT NOT NULL,
                    period TEXT,
                    message TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    delivered INTEGER DEFAULT 0,
                    delivery_error TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_notif_comp ON notification_history(company_id, event_type)")
            conn.commit()

    def record(self, notif_id: str, company_id: str, event_type: str, urgency: str, period: Optional[str], message: str, payload: Dict[str, Any], delivered: bool, error: Optional[str] = None) -> None:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO notification_history (id, company_id, event_type, urgency, period, message, payload, delivered, delivery_error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    notif_id,
                    company_id,
                    event_type,
                    urgency,
                    period,
                    message,
                    json.dumps(payload),
                    1 if delivered else 0,
                    error,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def list_history(self, company_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, company_id, event_type, urgency, period, message, payload, delivered, delivery_error, created_at
                FROM notification_history WHERE company_id = ? ORDER BY created_at DESC LIMIT ?
                """,
                (company_id, limit),
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": r[0],
                    "company_id": r[1],
                    "event_type": r[2],
                    "urgency": r[3],
                    "period": r[4],
                    "message": r[5],
                    "payload": json.loads(r[6]),
                    "delivered": bool(r[7]),
                    "delivery_error": r[8],
                    "created_at": r[9],
                }
                for r in rows
            ]


notification_store = NotificationStore()


class WebhookNotifier:
    """Dispatches webhook payloads with automatic retries and SQLite persistence."""

    def __init__(self, webhook_url: Optional[str] = None, max_retries: int = 3, timeout_seconds: float = 3.0):
        self.webhook_url = webhook_url
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self.sent_notifications: List[Dict[str, Any]] = []

    def _dispatch_http(self, payload: Dict[str, Any]) -> tuple[bool, Optional[str]]:
        """Dispatch HTTP POST to configured webhook URL with retries."""
        if not self.webhook_url:
            return True, None

        last_error = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(self.webhook_url, json=payload)
                    if resp.status_code < 400:
                        return True, None
                    last_error = f"HTTP {resp.status_code}: {resp.text[:100]}"
            except Exception as e:
                last_error = str(e)
            time.sleep(0.1 * attempt)

        logger.warning(f"Webhook dispatch failed after {self.max_retries} attempts: {last_error}")
        return False, last_error

    def notify_escalation(
        self,
        company_id: str,
        period: str,
        exceptions_count: int,
        high_value_count: int,
        drift_vendors: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Send notification when exceptions are escalated to human queue."""
        notif_id = f"NOTIF_{uuid4().hex[:10].upper()}"
        urgency = "HIGH" if high_value_count > 0 else "NORMAL"
        msg = f"Nivara Controller: {exceptions_count} items ({high_value_count} high-value) require human review for period {period}."
        
        payload = {
            "notification_id": notif_id,
            "event_type": "EXCEPTIONS_ESCALATED",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "company_id": company_id,
            "period": period,
            "total_exceptions": exceptions_count,
            "high_value_exceptions": high_value_count,
            "drift_vendors": drift_vendors or [],
            "urgency": urgency,
            "message": msg,
        }

        self.sent_notifications.append(payload)
        delivered, err = self._dispatch_http(payload)
        notification_store.record(notif_id, company_id, "EXCEPTIONS_ESCALATED", urgency, period, msg, payload, delivered, err)
        logger.info(f"Escalation notification dispatched: {msg}")
        return payload

    def notify_close_completed(
        self,
        company_id: str,
        period: str,
        auto_resolved_count: int,
        audit_chain_ok: bool,
    ) -> Dict[str, Any]:
        """Send notification when 16-state close finishes and enters READY_FOR_CERTIFICATION."""
        notif_id = f"NOTIF_{uuid4().hex[:10].upper()}"
        msg = f"Nivara Controller: Month-end close for {period} is READY FOR CERTIFICATION. Auto-resolved {auto_resolved_count} journals."
        
        payload = {
            "notification_id": notif_id,
            "event_type": "CLOSE_COMPLETED",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "company_id": company_id,
            "period": period,
            "auto_resolved": auto_resolved_count,
            "audit_chain_ok": audit_chain_ok,
            "message": msg,
        }

        self.sent_notifications.append(payload)
        delivered, err = self._dispatch_http(payload)
        notification_store.record(notif_id, company_id, "CLOSE_COMPLETED", "NORMAL", period, msg, payload, delivered, err)
        logger.info(f"Close completed notification dispatched: {msg}")
        return payload
