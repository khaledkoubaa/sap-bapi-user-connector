"""Structured logging with JSON output and correlation IDs."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any


class JSONFormatter(logging.Formatter):
    """Emit log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        # Attach correlation_id if present on the record
        if hasattr(record, "correlation_id"):
            log_entry["correlation_id"] = record.correlation_id

        # Attach extra fields
        if hasattr(record, "extra_data"):
            log_entry["data"] = record.extra_data

        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = {
                "type": type(record.exc_info[1]).__name__,
                "message": str(record.exc_info[1]),
            }

        return json.dumps(log_entry, default=str)


class ConnectorLogger:
    """Factory for creating loggers used across the connector."""

    _configured = False

    @classmethod
    def setup(
        cls,
        level: str = "INFO",
        log_format: str = "json",
        log_file: str | None = None,
        max_bytes: int = 10_485_760,
        backup_count: int = 5,
    ) -> None:
        if cls._configured:
            return

        root = logging.getLogger("sap_connector")
        root.setLevel(getattr(logging, level.upper(), logging.INFO))

        # Console handler
        console = logging.StreamHandler()
        if log_format == "json":
            console.setFormatter(JSONFormatter())
        else:
            console.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
        root.addHandler(console)

        # File handler (optional)
        if log_file:
            log_path = Path(log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path, maxBytes=max_bytes, backupCount=backup_count
            )
            if log_format == "json":
                file_handler.setFormatter(JSONFormatter())
            else:
                file_handler.setFormatter(
                    logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
                )
            root.addHandler(file_handler)

        cls._configured = True

    @staticmethod
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(f"sap_connector.{name}")

    @staticmethod
    def new_correlation_id() -> str:
        return str(uuid.uuid4())[:8]
