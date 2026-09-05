"""Audit chain explorer API endpoints with pagination, search, and CSV export."""

import csv
import io
import json
import sqlite3
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from api.auth import get_current_user
from api.auth_models import UserRecord
from api.routes_close import _get_agent

router = APIRouter(prefix="/audit", tags=["Audit Chain"])


@router.get("/chain")
def get_audit_chain(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    action: Optional[str] = Query(None, description="Filter by audit action (e.g. POST_JOURNAL, STATE_TRANSITION)"),
    actor: Optional[str] = Query(None, description="Filter by actor name"),
    current_user: UserRecord = Depends(get_current_user),
):
    """Retrieve paginated cryptographic audit block chain for tenant with optional filters."""
    agent = _get_agent(current_user.company_id)
    conn = sqlite3.connect(agent.audit.db_path)
    cursor = conn.cursor()

    query = "SELECT block_id, timestamp, actor, role, action, transaction_id, payload, previous_block_hash, block_hash FROM audit_blocks WHERE 1=1"
    params = []

    if action:
        query += " AND action = ?"
        params.append(action)
    if actor:
        query += " AND actor LIKE ?"
        params.append(f"%{actor}%")

    query += " ORDER BY block_id ASC"

    cursor.execute(query, tuple(params))
    rows = cursor.fetchall()
    conn.close()

    total = len(rows)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_rows = rows[start_idx:end_idx]

    blocks = []
    for row in page_rows:
        blocks.append({
            "block_id": row[0],
            "timestamp": row[1],
            "actor": row[2],
            "role": row[3],
            "action": row[4],
            "transaction_id": row[5],
            "payload": json.loads(row[6]) if row[6] else {},
            "previous_block_hash": row[7],
            "block_hash": row[8],
        })

    return {
        "company_id": current_user.company_id,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
        "count": len(blocks),
        "blocks": blocks,
    }


@router.get("/verify")
def verify_chain(current_user: UserRecord = Depends(get_current_user)):
    """Verify cryptographic integrity of the SHA-256 audit chain."""
    agent = _get_agent(current_user.company_id)
    try:
        ok = agent.audit.verify_chain()
        return {"integrity": "VERIFIED" if ok else "COMPROMISED", "chain_ok": ok, "company_id": current_user.company_id}
    except Exception as e:
        return {"integrity": "COMPROMISED", "chain_ok": False, "error": str(e), "company_id": current_user.company_id}


@router.get("/export")
def export_audit_chain_csv(current_user: UserRecord = Depends(get_current_user)):
    """Export complete tamper-evident audit ledger as CSV for statutory auditor review."""
    agent = _get_agent(current_user.company_id)
    conn = sqlite3.connect(agent.audit.db_path)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT block_id, timestamp, actor, role, action, transaction_id, payload, previous_block_hash, block_hash "
        "FROM audit_blocks ORDER BY block_id ASC"
    )
    rows = cursor.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Block ID",
        "Timestamp (UTC)",
        "Actor",
        "Role",
        "Action",
        "Transaction ID",
        "Payload Summary",
        "Previous Block Hash",
        "Block Hash (SHA-256)",
    ])

    for r in rows:
        payload_summary = r[6][:200].replace("\n", " ") if r[6] else ""
        writer.writerow([r[0], r[1], r[2], r[3], r[4], r[5] or "", payload_summary, r[7], r[8]])

    csv_data = output.getvalue()
    filename = f"nivara_audit_ledger_{current_user.company_id}.csv"

    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/block/{block_id}")
def get_block(block_id: int, current_user: UserRecord = Depends(get_current_user)):
    """Get details of a specific audit block."""
    agent = _get_agent(current_user.company_id)
    conn = sqlite3.connect(agent.audit.db_path)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT block_id, timestamp, actor, role, action, transaction_id, "
        "payload, previous_block_hash, block_hash FROM audit_blocks WHERE block_id = ?",
        (block_id,),
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail=f"Block {block_id} not found")

    return {
        "block_id": row[0],
        "timestamp": row[1],
        "actor": row[2],
        "role": row[3],
        "action": row[4],
        "transaction_id": row[5],
        "payload": json.loads(row[6]) if row[6] else {},
        "previous_block_hash": row[7],
        "block_hash": row[8],
    }
