"""Automated SQLite database backup and point-in-time snapshot utility."""

import logging
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from src.config import settings

logger = logging.getLogger("nivara.db_backup")


class DatabaseBackupManager:
    """Manages online, non-blocking SQLite backups using sqlite3.backup() API."""

    def __init__(self, backup_dir: Optional[Path] = None, retention_days: int = 30):
        self.backup_dir = backup_dir or (settings.data_dir / "backups")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days

    def backup_database(self, source_db_path: Path, tag: str = "daily") -> Path:
        """Create a point-in-time snapshot backup of a SQLite database."""
        if not source_db_path.exists():
            raise FileNotFoundError(f"Source database '{source_db_path}' does not exist.")

        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target_filename = f"{source_db_path.stem}_{tag}_{timestamp_str}.db"
        target_path = self.backup_dir / target_filename

        src_conn = sqlite3.connect(str(source_db_path))
        dst_conn = sqlite3.connect(str(target_path))

        try:
            with dst_conn:
                src_conn.backup(dst_conn)
            logger.info(f"Database backup completed: {source_db_path.name} -> {target_path.name}")
        finally:
            src_conn.close()
            dst_conn.close()

        return target_path

    def backup_all_system_databases(self) -> Dict[str, str]:
        """Backup all active SQLite databases (users, audit, notifications, rag)."""
        results = {}
        data_dir = settings.data_dir

        for db_file in data_dir.glob("*.db"):
            if "backup" not in db_file.name:
                try:
                    bk_path = self.backup_database(db_file)
                    results[db_file.name] = str(bk_path)
                except Exception as e:
                    logger.error(f"Failed to backup {db_file.name}: {e}")
                    results[db_file.name] = f"ERROR: {str(e)}"

        return results

    def list_backups(self) -> List[Dict[str, Any]]:
        """List all available backup snapshots."""
        backups = []
        for p in sorted(self.backup_dir.glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True):
            stat = p.stat()
            backups.append({
                "filename": p.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                "path": str(p),
            })
        return backups
