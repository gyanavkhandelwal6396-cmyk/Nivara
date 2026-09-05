"""SQLite database migration runner with version tracking."""

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple
from src.config import settings

logger = logging.getLogger("nivara.db_migrations")

MIGRATIONS: List[Tuple[int, str, str]] = [
    (
        1,
        "001_initial_users_schema",
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            hashed_password TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            company_id TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
        CREATE INDEX IF NOT EXISTS idx_users_company ON users(company_id);
        """,
    ),
    (
        2,
        "002_notifications_ledger",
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
        );
        CREATE INDEX IF NOT EXISTS idx_notif_comp ON notification_history(company_id, event_type);
        """,
    ),
    (
        3,
        "003_api_keys_and_audit_indices",
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            key_id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            key_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            created_by TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            expires_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_api_keys_comp ON api_keys(company_id);
        """,
    ),
]


class DatabaseMigrator:
    """Manages SQLite schema versions and executes pending migrations."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_version_table()

    def _get_conn(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_version_table(self) -> None:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS _schema_versions (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def get_applied_versions(self) -> List[int]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT version FROM _schema_versions ORDER BY version ASC")
            return [row[0] for row in cursor.fetchall()]

    def run_migrations(self) -> List[str]:
        applied = set(self.get_applied_versions())
        executed = []

        with self._get_conn() as conn:
            cursor = conn.cursor()
            for version, name, sql in MIGRATIONS:
                if version not in applied:
                    logger.info(f"Applying migration v{version}: {name}")
                    cursor.executescript(sql)
                    cursor.execute(
                        "INSERT INTO _schema_versions (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, name, datetime.now(timezone.utc).isoformat()),
                    )
                    conn.commit()
                    executed.append(name)

        return executed


def apply_all_migrations() -> None:
    """Apply migrations across system databases on startup."""
    user_db = settings.data_dir / "users.db"
    migrator = DatabaseMigrator(user_db)
    executed = migrator.run_migrations()
    if executed:
        logger.info(f"Database migrations applied successfully: {executed}")
        print(f"[Nivara Migrations] Applied migrations: {executed}")
    else:
        print("[Nivara Migrations] Schema is up-to-date (no migrations pending).")


if __name__ == "__main__":
    apply_all_migrations()

