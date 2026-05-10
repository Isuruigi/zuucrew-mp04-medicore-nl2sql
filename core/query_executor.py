"""Query executor — runs validated SELECT SQL against MediCore PostgreSQL.

Always runs in a read-only session, enforces a 30-second timeout,
and caps results at 1000 rows.
"""

import os
import time
import logging
from typing import Any, Optional

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

logger = logging.getLogger(__name__)

_MAX_ROWS = 1000
_QUERY_TIMEOUT_MS = 30_000  # 30 seconds in milliseconds


class QueryResult(BaseModel):
    """Result of executing a SQL query against the MediCore database.

    Attributes:
        success: True when the query executed without error.
        data: List of row dicts, or None on failure.
        row_count: Number of rows returned (before any cap).
        columns: List of column name strings.
        error: Human-readable error message if success is False.
        execution_time_ms: Wall-clock time for the DB round-trip.
        truncated: True when results were capped at MAX_ROWS.
    """

    success: bool
    data: Optional[list[dict[str, Any]]] = None
    row_count: int = 0
    columns: list[str] = []
    error: Optional[str] = None
    execution_time_ms: float = 0.0
    truncated: bool = False


class QueryExecutor:
    """Executes safe, validated SELECT queries against MediCore.

    Enforces read-only session mode, a 30-second statement timeout,
    and a hard cap of 1000 rows per result set.

    Attributes:
        database_url: PostgreSQL connection DSN.
    """

    def __init__(self, database_url: str | None = None) -> None:
        """Initialise the executor and verify DB connectivity.

        Args:
            database_url: PostgreSQL DSN. Defaults to DATABASE_URL env var.

        Raises:
            RuntimeError: If initial connection test fails.
        """
        self.database_url = database_url or os.getenv("DATABASE_URL")
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not set. Check your .env file.")
        self._test_connection()

    def _connect(self) -> psycopg2.extensions.connection:
        """Open a new read-only psycopg2 connection.

        Returns:
            An open psycopg2 connection set to read-only autocommit mode.
        """
        conn = psycopg2.connect(self.database_url)
        conn.set_session(readonly=True, autocommit=True)
        # Enforce 30-second statement timeout
        with conn.cursor() as cur:
            cur.execute(f"SET statement_timeout = {_QUERY_TIMEOUT_MS};")
        return conn

    def _test_connection(self) -> None:
        """Verify database connectivity at startup.

        Raises:
            RuntimeError: If the test SELECT fails.
        """
        try:
            conn = self._connect()
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
            conn.close()
            logger.info("QueryExecutor: database connection verified.")
        except psycopg2.Error as exc:
            raise RuntimeError(
                f"Cannot connect to MediCore database: {exc}"
            ) from exc

    def execute(self, sql: str) -> QueryResult:
        """Execute a validated SELECT query and return a QueryResult.

        Opens a fresh connection for each query (avoids session state issues),
        enforces the row cap, and wraps all errors so they never reach the caller
        as raw exceptions.

        Args:
            sql: A validated SELECT SQL string (no semicolon required).

        Returns:
            QueryResult with success=True and data on success, or
            success=False with a human-readable error on failure.
        """
        start = time.perf_counter()
        conn = None
        try:
            conn = self._connect()
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql)
                rows = cur.fetchmany(_MAX_ROWS + 1)  # fetch one extra to detect truncation

            elapsed_ms = (time.perf_counter() - start) * 1000

            truncated = len(rows) > _MAX_ROWS
            if truncated:
                rows = rows[:_MAX_ROWS]
                logger.warning("Query result truncated to %d rows.", _MAX_ROWS)

            data = [dict(row) for row in rows]
            # Serialise non-JSON-safe types
            for row in data:
                for k, v in row.items():
                    if not isinstance(v, (str, int, float, bool, type(None))):
                        row[k] = str(v)

            columns = list(data[0].keys()) if data else []

            return QueryResult(
                success=True,
                data=data,
                row_count=len(data),
                columns=columns,
                execution_time_ms=round(elapsed_ms, 2),
                truncated=truncated,
            )

        except psycopg2.extensions.QueryCanceledError:
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryResult(
                success=False,
                error="Query exceeded the 30-second time limit and was cancelled.",
                execution_time_ms=round(elapsed_ms, 2),
            )
        except psycopg2.ProgrammingError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.error("SQL programming error: %s", exc)
            return QueryResult(
                success=False,
                error=f"SQL error: {self._humanise(str(exc))}",
                execution_time_ms=round(elapsed_ms, 2),
            )
        except psycopg2.Error as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.error("Database error: %s", exc)
            return QueryResult(
                success=False,
                error=f"Database error: {self._humanise(str(exc))}",
                execution_time_ms=round(elapsed_ms, 2),
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.exception("Unexpected error during query execution.")
            return QueryResult(
                success=False,
                error=f"Unexpected error: {exc}",
                execution_time_ms=round(elapsed_ms, 2),
            )
        finally:
            if conn and not conn.closed:
                conn.close()

    @staticmethod
    def _humanise(pg_error: str) -> str:
        """Convert raw psycopg2 error text to a user-friendly message.

        Args:
            pg_error: Raw PostgreSQL error string.

        Returns:
            A shortened, readable version of the error.
        """
        # Strip internal line numbers and long column lists
        lines = pg_error.strip().split("\n")
        return lines[0][:200] if lines else "Unknown database error."
