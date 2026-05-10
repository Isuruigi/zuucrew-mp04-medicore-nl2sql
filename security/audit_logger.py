"""HIPAA-style audit logger for the MediCore NL2SQL system.

Logs every query attempt to a local JSONL file and optionally to a
PostgreSQL audit_log table for compliance and security review.
"""

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)

_LOG_DIR = Path(__file__).parent.parent / "logs"
_AUDIT_LOG_PATH = _LOG_DIR / "audit.jsonl"

_CREATE_AUDIT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id    UUID PRIMARY KEY,
    timestamp   TIMESTAMPTZ NOT NULL,
    user_id     VARCHAR(100),
    username    VARCHAR(100),
    user_role   VARCHAR(50),
    user_department VARCHAR(100),
    nl_query    TEXT,
    generated_sql TEXT,
    intent      VARCHAR(50),
    success     BOOLEAN,
    rows_returned INTEGER,
    tables_accessed TEXT[],
    blocked_reason TEXT,
    latency_ms  FLOAT,
    ip_address  VARCHAR(50)
);
"""


class AuditEntry(BaseModel):
    """A single audit log entry for one query attempt.

    Attributes:
        audit_id: Unique UUID for this log entry.
        timestamp: UTC timestamp of the query.
        user_id: Requesting user's identifier.
        username: Requesting user's username.
        user_role: Hospital role of the requester.
        user_department: Department of the requester.
        natural_language_query: The original NL question.
        generated_sql: SQL produced (may be None if blocked).
        intent_classified: The intent classification result.
        success: Whether the query returned results.
        rows_returned: Number of rows returned.
        tables_accessed: List of table names referenced.
        blocked_reason: Why the query was blocked (if applicable).
        latency_ms: Total pipeline latency.
        ip_address: Client IP (if available).
    """

    audit_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    user_id: str = "anonymous"
    username: str = "anonymous"
    user_role: str = "unknown"
    user_department: str = "unknown"
    natural_language_query: str
    generated_sql: Optional[str] = None
    intent_classified: str = "unknown"
    success: bool = False
    rows_returned: int = 0
    tables_accessed: list[str] = []
    blocked_reason: Optional[str] = None
    latency_ms: float = 0.0
    ip_address: Optional[str] = None


class AuditLogger:
    """HIPAA-style query audit logger.

    Writes every query attempt to:
    1. Local JSONL file at logs/audit.jsonl (always)
    2. PostgreSQL audit_log table (when DB is available; uses separate writable connection)
    """

    def __init__(self, database_url: str | None = None) -> None:
        """Initialise the audit logger.

        Args:
            database_url: PostgreSQL connection string for the audit table.
                Defaults to DATABASE_URL env var. The audit logger needs a
                WRITABLE connection (not the read-only user).
        """
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._db_url = database_url or os.getenv("DATABASE_URL")
        self._db_available = False
        self._setup_db()

    def _setup_db(self) -> None:
        """Create the audit_log table if it doesn't exist.

        Silently continues if the database is unavailable — JSONL logging
        will still work.
        """
        if not self._db_url:
            return
        try:
            conn = psycopg2.connect(self._db_url)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(_CREATE_AUDIT_TABLE_SQL)
            conn.close()
            self._db_available = True
            logger.info("AuditLogger: audit_log table ready.")
        except psycopg2.Error as exc:
            logger.warning("AuditLogger: DB not available, JSONL-only mode. (%s)", exc)

    def log(self, entry: AuditEntry) -> None:
        """Record an audit entry to JSONL file and PostgreSQL.

        Args:
            entry: The AuditEntry to record.
        """
        # Always write to JSONL
        record = entry.model_dump()
        record["timestamp"] = record["timestamp"].isoformat()
        try:
            with _AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, default=str) + "\n")
        except OSError as exc:
            logger.error("Failed to write audit JSONL: %s", exc)

        # Best-effort PostgreSQL insert
        if self._db_available and self._db_url:
            try:
                conn = psycopg2.connect(self._db_url)
                conn.autocommit = True
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO audit_log (
                            audit_id, timestamp, user_id, username, user_role,
                            user_department, nl_query, generated_sql, intent,
                            success, rows_returned, tables_accessed,
                            blocked_reason, latency_ms, ip_address
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (audit_id) DO NOTHING;
                        """,
                        (
                            entry.audit_id, entry.timestamp, entry.user_id,
                            entry.username, entry.user_role, entry.user_department,
                            entry.natural_language_query, entry.generated_sql,
                            entry.intent_classified, entry.success, entry.rows_returned,
                            entry.tables_accessed, entry.blocked_reason,
                            entry.latency_ms, entry.ip_address,
                        ),
                    )
                conn.close()
            except psycopg2.Error as exc:
                logger.debug("Audit DB insert failed (non-fatal): %s", exc)

    def get_user_history(self, user_id: str, limit: int = 50) -> list[AuditEntry]:
        """Return recent audit entries for a given user.

        Reads from the JSONL file (no DB dependency).

        Args:
            user_id: The user to filter by.
            limit: Maximum number of entries to return.

        Returns:
            List of AuditEntry objects, most recent first.
        """
        if not _AUDIT_LOG_PATH.exists():
            return []
        entries: list[AuditEntry] = []
        try:
            with _AUDIT_LOG_PATH.open("r", encoding="utf-8") as f:
                for line in f:
                    record = json.loads(line)
                    if record.get("user_id") == user_id:
                        entries.append(AuditEntry(**record))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not read audit log: %s", exc)
        return list(reversed(entries))[:limit]
