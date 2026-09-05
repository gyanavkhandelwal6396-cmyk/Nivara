"""Structured logging configuration for enterprise SaaS observability."""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict
from src.config import settings


class JSONFormatter(logging.Formatter):
    """Formats log records into structured JSON lines."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "line": record.lineno,
        }

        if hasattr(record, "correlation_id"):
            log_obj["correlation_id"] = record.correlation_id
        if hasattr(record, "company_id"):
            log_obj["company_id"] = record.company_id
        if hasattr(record, "user_id"):
            log_obj["user_id"] = record.user_id
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_obj)


def setup_logging(level: int = logging.INFO) -> None:
    """Configure root logger with environment-aware handlers.

    - **Production / Staging**: Console emits structured JSON (machine-parseable
      for CloudWatch, Datadog, ELK, etc.).
    - **Development**: Console emits human-readable colored output.
    - File handler always writes structured JSON with rotation.
    """
    log_dir = settings.data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "nivara_app.log"

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Prevent duplicate handlers on repeated calls
    if root_logger.handlers:
        return

    is_production = settings.env.lower() in ("production", "prod", "staging")

    # Console Handler — format depends on environment
    console_handler = logging.StreamHandler(sys.stdout)
    if is_production:
        # JSON for machine parsing in production log aggregators
        console_handler.setFormatter(JSONFormatter())
    else:
        # Human-readable for local development
        console_handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s] %(message)s")
        )
    root_logger.addHandler(console_handler)

    # File Handler — always structured JSON with rotation
    # 10 MB per file, keep 5 backups (50 MB total max)
    file_handler = RotatingFileHandler(
        str(log_file),
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(JSONFormatter())
    root_logger.addHandler(file_handler)

