"""Cryptographic append-only audit logger backed by SQLite.

The SHA-256 hash chain is the final authority — 'The Ledger Proves It'.
Every state transition and journal post is appended to the SHA-256 chain.
"""

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import settings
from src.errors import AuditIntegrityError
from src.models import AuditBlock, JournalEntry


def compute_audit_hash(
    prev_hash: str,
    actor: str,
    action: str,
    txn_id: Optional[str],
    payload: Dict[str, Any],
    timestamp: str,
) -> str:
    """Compute SHA-256 block hash according to exact formula."""
    raw = (
        f"{prev_hash}|{actor}|{action}|{txn_id or ''}|"
        f"{json.dumps(payload, sort_keys=True)}|{timestamp}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_journal_hash(journal: JournalEntry) -> str:
    """Compute SHA-256 hash of a double-entry journal entry ensuring line-level immutability."""
    lines_repr = "|".join(
        f"{l.account_code}:{l.debit.to_json()}:{l.credit.to_json()}"
        for l in journal.lines
    )
    raw = f"{journal.journal_id}|{journal.transaction_id}|{journal.date}|{journal.total.to_json()}|{lines_repr}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AuditLogger:
    """Tamper-evident audit trail with cryptographic hash chaining."""

    def __init__(self, company_id: str = "demo_company", db_path: Optional[str] = None):
        self.company_id = company_id
        if db_path:
            self.db_path = db_path
        else:
            data_dir = settings.data_dir
            try:
                data_dir.mkdir(parents=True, exist_ok=True)
                self.db_path = str(data_dir / f"nivara_audit_{company_id}.db")
            except Exception:
                fallback = Path.cwd() / "data"
                fallback.mkdir(parents=True, exist_ok=True)
                self.db_path = str(fallback / f"nivara_audit_{company_id}.db")

        self._conn: Optional[sqlite3.Connection] = None
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            parent = Path(self.db_path).parent
            parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_blocks (
                block_id INTEGER PRIMARY KEY,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                role TEXT NOT NULL,
                action TEXT NOT NULL,
                transaction_id TEXT,
                payload TEXT NOT NULL,
                previous_block_hash TEXT NOT NULL,
                block_hash TEXT NOT NULL
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_txn_id ON audit_blocks(transaction_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_blocks(action)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_blocks(timestamp)")
        cursor.execute("SELECT COUNT(*) FROM audit_blocks")
        count = cursor.fetchone()[0]
        if count == 0:
            # Insert GENESIS block
            genesis_time = "2026-01-01T00:00:00Z"
            genesis_payload = {"seed": settings.genesis_hash_seed}
            genesis_prev_hash = "0" * 64
            genesis_hash = compute_audit_hash(
                prev_hash=genesis_prev_hash,
                actor="SYSTEM",
                action="GENESIS_INITIALIZE",
                txn_id=None,
                payload=genesis_payload,
                timestamp=genesis_time,
            )
            cursor.execute(
                """
                INSERT INTO audit_blocks (
                    block_id, timestamp, actor, role, action,
                    transaction_id, payload, previous_block_hash, block_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    0,
                    genesis_time,
                    "SYSTEM",
                    "GENESIS",
                    "GENESIS_INITIALIZE",
                    None,
                    json.dumps(genesis_payload, sort_keys=True),
                    genesis_prev_hash,
                    genesis_hash,
                ),
            )
        conn.commit()

    def log_batch(self, entries: List[Dict[str, Any]]) -> List[AuditBlock]:
        """Atomically append a batch of tamper-evident blocks in a single SQLite transaction."""
        if not entries:
            return []

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT block_id, block_hash FROM audit_blocks ORDER BY block_id DESC LIMIT 1"
        )
        row = cursor.fetchone()
        if not row:
            raise AuditIntegrityError("Audit log corrupted: Genesis block missing.")

        prev_id, prev_hash = row
        blocks = []

        for entry in entries:
            prev_id += 1
            block_id = prev_id
            timestamp = entry.get("timestamp") or datetime.now(timezone.utc).isoformat()
            actor = entry["actor"]
            role = entry["role"]
            action = entry["action"]
            transaction_id = entry.get("transaction_id")
            payload = entry["payload"]

            block_hash = compute_audit_hash(
                prev_hash=prev_hash,
                actor=actor,
                action=action,
                txn_id=transaction_id,
                payload=payload,
                timestamp=timestamp,
            )

            cursor.execute(
                """
                INSERT INTO audit_blocks (
                    block_id, timestamp, actor, role, action,
                    transaction_id, payload, previous_block_hash, block_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    block_id,
                    timestamp,
                    actor,
                    role,
                    action,
                    transaction_id,
                    json.dumps(payload, sort_keys=True),
                    prev_hash,
                    block_hash,
                ),
            )

            block = AuditBlock(
                block_id=block_id,
                timestamp=timestamp,
                actor=actor,
                role=role,
                action=action,
                transaction_id=transaction_id,
                payload=payload,
                previous_block_hash=prev_hash,
                block_hash=block_hash,
            )
            blocks.append(block)
            prev_hash = block_hash

        conn.commit()
        return blocks

    def log(
        self,
        actor: str,
        role: str,
        action: str,
        payload: Dict[str, Any],
        transaction_id: Optional[str] = None,
    ) -> AuditBlock:
        """Append a new tamper-evident block to the audit log."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT block_id, block_hash FROM audit_blocks ORDER BY block_id DESC LIMIT 1"
            )
            row = cursor.fetchone()
            if not row:
                raise AuditIntegrityError("Audit log corrupted: Genesis block missing.")

            prev_id, prev_hash = row
            block_id = prev_id + 1
            timestamp = datetime.now(timezone.utc).isoformat()
            block_hash = compute_audit_hash(
                prev_hash=prev_hash,
                actor=actor,
                action=action,
                txn_id=transaction_id,
                payload=payload,
                timestamp=timestamp,
            )

            cursor.execute(
                """
                INSERT INTO audit_blocks (
                    block_id, timestamp, actor, role, action,
                    transaction_id, payload, previous_block_hash, block_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    block_id,
                    timestamp,
                    actor,
                    role,
                    action,
                    transaction_id,
                    json.dumps(payload, sort_keys=True),
                    prev_hash,
                    block_hash,
                ),
            )
            conn.commit()

            return AuditBlock(
                block_id=block_id,
                timestamp=timestamp,
                actor=actor,
                role=role,
                action=action,
                transaction_id=transaction_id,
                payload=payload,
                previous_block_hash=prev_hash,
                block_hash=block_hash,
            )

    def log_journal_post(self, journal: JournalEntry, actor: str = "CONTROLLER_AGENT") -> AuditBlock:
        """Append a journal post to the audit chain with line-level cryptographic hash."""
        j_hash = compute_journal_hash(journal)
        return self.log(
            actor=actor,
            role="AUTOMATED_ACCOUNTANT",
            action="POST_JOURNAL",
            payload={
                "journal_id": journal.journal_id,
                "journal_hash": j_hash,
                "total": journal.total.to_json(),
                "lines_count": len(journal.lines),
                "period": journal.period,
            },
            transaction_id=journal.transaction_id,
        )

    def seal_period(self, period: str, final_ledger_hash: str, actor: str = "CONTROLLER_AGENT") -> AuditBlock:
        """Finalize the SHA-256 audit chain for a closed period with a PERIOD_SEALED block."""
        return self.log(
            actor=actor,
            role="SYSTEM_ORCHESTRATOR",
            action="PERIOD_SEALED",
            payload={
                "period": period,
                "final_ledger_hash": final_ledger_hash,
                "status": "PERMANENTLY_LOCKED",
            },
        )

    def get_blocks(self) -> List[AuditBlock]:
        """Retrieve all blocks from the chain in chronological order."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT block_id, timestamp, actor, role, action,
                       transaction_id, payload, previous_block_hash, block_hash
                FROM audit_blocks ORDER BY block_id ASC
                """
            )
            rows = cursor.fetchall()
            blocks = []
            for r in rows:
                blocks.append(
                    AuditBlock(
                        block_id=r[0],
                        timestamp=r[1],
                        actor=r[2],
                        role=r[3],
                        action=r[4],
                        transaction_id=r[5],
                        payload=json.loads(r[6]),
                        previous_block_hash=r[7],
                        block_hash=r[8],
                    )
                )
            return blocks

    get_all_blocks = get_blocks
    log_action = log

    def verify_chain(self) -> bool:
        """Verify the cryptographic hash integrity of the entire audit chain."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT block_id, timestamp, actor, role, action,
                       transaction_id, payload, previous_block_hash, block_hash
                FROM audit_blocks ORDER BY block_id ASC
                """
            )
            rows = cursor.fetchall()
            if not rows:
                raise AuditIntegrityError("Audit chain verification failed: no blocks found.")

            prev_hash = "0" * 64
            for row in rows:
                (
                    block_id,
                    ts,
                    actor,
                    role,
                    action,
                    txn_id,
                    payload_json,
                    prev_b_hash,
                    stored_hash,
                ) = row

                if prev_b_hash != prev_hash:
                    raise AuditIntegrityError(
                        f"Audit chain broken at block {block_id}: previous hash mismatch. "
                        f"Expected {prev_hash}, got {prev_b_hash}"
                    )

                payload = json.loads(payload_json)
                expected_hash = compute_audit_hash(
                    prev_hash=prev_b_hash,
                    actor=actor,
                    action=action,
                    txn_id=txn_id,
                    payload=payload,
                    timestamp=ts,
                )

                if stored_hash != expected_hash:
                    raise AuditIntegrityError(
                        f"Audit chain compromised at block {block_id}: hash mismatch. "
                        f"Expected {expected_hash}, found {stored_hash}"
                    )

                prev_hash = stored_hash

        return True

    def export_compliance_archive(self, export_dir: Optional[str] = None) -> Dict[str, Any]:
        """Generate a verified, cryptographically sealed compliance archive for statutory auditors."""
        self.verify_chain()
        blocks = self.get_all_blocks()
        out_dir = Path(export_dir) if export_dir else Path(self.db_path).parent / "archives"
        out_dir.mkdir(parents=True, exist_ok=True)

        now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        archive_file = out_dir / f"audit_archive_{self.company_id}_{now_str}.json"

        data = {
            "company_id": self.company_id,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "chain_verified": True,
            "total_blocks": len(blocks),
            "genesis_block_hash": blocks[0].block_hash if blocks else None,
            "head_block_hash": blocks[-1].block_hash if blocks else None,
            "blocks": [b.model_dump() for b in blocks],
        }

        payload_bytes = json.dumps(data, indent=2).encode("utf-8")
        archive_hash = hashlib.sha256(payload_bytes).hexdigest()
        data["archive_sha256"] = archive_hash

        with open(archive_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        return {
            "status": "archived",
            "archive_path": str(archive_file),
            "archive_sha256": archive_hash,
            "total_blocks": len(blocks),
            "head_block_hash": data["head_block_hash"],
        }

    def archive_blocks_older_than(self, years: int = 7, archive_dir: Optional[str] = None) -> Dict[str, Any]:
        """Statutory compliance retention (Sec 128 Companies Act): Archive blocks older than N years to cold storage."""
        cutoff_year = datetime.now(timezone.utc).year - years
        cutoff_date = f"{cutoff_year}-01-01"

        out_dir = Path(archive_dir) if archive_dir else Path(self.db_path).parent / "cold_storage"
        out_dir.mkdir(parents=True, exist_ok=True)
        archive_db_path = str(out_dir / f"audit_archive_{self.company_id}_cold.db")

        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT block_id, timestamp, actor, role, action, transaction_id, payload, previous_block_hash, block_hash
                FROM audit_blocks
                WHERE timestamp < ? AND block_id > 0
                ORDER BY block_id ASC
                """,
                (cutoff_date,),
            )
            rows = cursor.fetchall()

            if not rows:
                return {"status": "no_op", "archived_count": 0, "cutoff_date": cutoff_date}

            # Write to archive DB
            arch_conn = sqlite3.connect(archive_db_path)
            try:
                arch_conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS archived_audit_blocks (
                        block_id INTEGER PRIMARY KEY,
                        timestamp TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        role TEXT NOT NULL,
                        action TEXT NOT NULL,
                        transaction_id TEXT,
                        payload TEXT NOT NULL,
                        previous_block_hash TEXT NOT NULL,
                        block_hash TEXT NOT NULL,
                        archived_at TEXT NOT NULL
                    )
                    """
                )
                now_iso = datetime.now(timezone.utc).isoformat()
                arch_conn.executemany(
                    """
                    INSERT OR REPLACE INTO archived_audit_blocks
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [r + (now_iso,) for r in rows],
                )
                arch_conn.commit()
            finally:
                arch_conn.close()

            return {
                "status": "success",
                "archived_count": len(rows),
                "archive_db": archive_db_path,
                "cutoff_date": cutoff_date,
            }
