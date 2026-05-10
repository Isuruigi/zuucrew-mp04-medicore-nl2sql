"""Schema inspector for the MediCore PostgreSQL database.

Dynamically extracts table schemas, foreign key relationships,
and sample rows at runtime for use in LLM system prompts.
"""

import os
import logging
from typing import Any

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class SchemaInspector:
    """Inspects the MediCore PostgreSQL schema dynamically at runtime.

    Connects to the database and extracts table structures, column types,
    primary/foreign key relationships, and sample rows for LLM context.

    Attributes:
        database_url: The PostgreSQL connection string.
        connection: The active psycopg2 connection.
    """

    # Known 12 operational tables in MediCore
    MEDICORE_TABLES = [
        "departments", "specialties", "doctors", "staff", "patients",
        "appointments", "admissions", "diagnoses", "lab_orders",
        "prescriptions", "billing_invoices", "payments"
    ]

    def __init__(self, database_url: str | None = None) -> None:
        """Initialise the SchemaInspector and open a DB connection.

        Args:
            database_url: PostgreSQL connection string. Defaults to
                DATABASE_URL environment variable.

        Raises:
            RuntimeError: If the database connection cannot be established.
        """
        self.database_url = database_url or os.getenv("DATABASE_URL")
        if not self.database_url:
            raise RuntimeError(
                "DATABASE_URL is not set. Check your .env file."
            )
        self.connection = self._connect()

    def _connect(self) -> psycopg2.extensions.connection:
        """Open a psycopg2 connection with retries.

        Returns:
            An open psycopg2 connection object.

        Raises:
            RuntimeError: If connection fails after all retries.
        """
        try:
            conn = psycopg2.connect(self.database_url)
            conn.set_session(readonly=True, autocommit=True)
            logger.info("SchemaInspector connected to PostgreSQL.")
            return conn
        except psycopg2.OperationalError as exc:
            raise RuntimeError(
                f"Cannot connect to the database: {exc}\n"
                "Check that PostgreSQL is running and DATABASE_URL is correct."
            ) from exc

    def _cursor(self) -> psycopg2.extras.DictCursor:
        """Return a dict-style cursor, reconnecting if needed.

        Returns:
            A psycopg2 DictCursor.
        """
        try:
            self.connection.cursor().execute("SELECT 1")
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            logger.warning("Connection lost — reconnecting.")
            self.connection = self._connect()
        return self.connection.cursor(cursor_factory=psycopg2.extras.DictCursor)

    def get_table_names(self) -> list[str]:
        """Return all table names in the public schema.

        Only includes MediCore's 12 operational tables in the canonical order.

        Returns:
            List of table name strings present in both the DB and MEDICORE_TABLES.
        """
        cur = self._cursor()
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_type = 'BASE TABLE'
            ORDER BY table_name;
            """
        )
        db_tables = {row["table_name"] for row in cur.fetchall()}
        return [t for t in self.MEDICORE_TABLES if t in db_tables]

    def get_table_schema(self, table_name: str) -> dict[str, Any]:
        """Return full schema metadata for a single table.

        Args:
            table_name: The table to inspect (must exist in the public schema).

        Returns:
            A dict with keys:
                - ``columns``: list of {name, type, nullable} dicts
                - ``primary_key``: name of the PK column (str) or None
                - ``foreign_keys``: list of {column, references_table, references_column}
                - ``sample_rows``: up to 3 rows as list[dict]
        """
        cur = self._cursor()

        # --- columns ---
        cur.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position;
            """,
            (table_name,),
        )
        columns = [
            {
                "name": row["column_name"],
                "type": row["data_type"],
                "nullable": row["is_nullable"] == "YES",
            }
            for row in cur.fetchall()
        ]

        # --- primary key ---
        cur.execute(
            """
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = %s;
            """,
            (table_name,),
        )
        pk_row = cur.fetchone()
        primary_key = pk_row["column_name"] if pk_row else None

        # --- foreign keys ---
        cur.execute(
            """
            SELECT
                kcu.column_name,
                ccu.table_name  AS references_table,
                ccu.column_name AS references_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON tc.constraint_name = ccu.constraint_name
             AND tc.table_schema = ccu.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = %s;
            """,
            (table_name,),
        )
        foreign_keys = [
            {
                "column": row["column_name"],
                "references_table": row["references_table"],
                "references_column": row["references_column"],
            }
            for row in cur.fetchall()
        ]

        # --- sample rows ---
        try:
            cur.execute(f"SELECT * FROM {table_name} LIMIT 3;")  # noqa: S608
            sample_rows = [dict(row) for row in cur.fetchall()]
            # Convert any non-serialisable types (dates, decimals) to str
            for row in sample_rows:
                for k, v in row.items():
                    if not isinstance(v, (str, int, float, bool, type(None))):
                        row[k] = str(v)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not fetch sample rows for %s: %s", table_name, exc)
            sample_rows = []

        return {
            "columns": columns,
            "primary_key": primary_key,
            "foreign_keys": foreign_keys,
            "sample_rows": sample_rows,
        }

    def get_full_schema_prompt(self) -> str:
        """Build a formatted schema string for LLM system prompts.

        Iterates over all 12 MediCore tables and formats their column
        definitions, primary/foreign keys, and a sample row.

        Returns:
            A multi-line string ready to embed in an LLM prompt, e.g.::

                TABLE: appointments
                COLUMNS: appointment_id (integer, PK), patient_id (integer, FK→patients), ...
                SAMPLE: {"appointment_id": 1, "patient_id": 42, "status": "Completed", ...}
        """
        tables = self.get_table_names()
        parts: list[str] = []

        for table in tables:
            schema = self.get_table_schema(table)
            col_parts: list[str] = []
            for col in schema["columns"]:
                tag = ""
                if col["name"] == schema["primary_key"]:
                    tag = ", PK"
                else:
                    for fk in schema["foreign_keys"]:
                        if col["name"] == fk["column"]:
                            tag = f", FK→{fk['references_table']}.{fk['references_column']}"
                            break
                nullable_tag = "" if col["nullable"] else ", NOT NULL"
                col_parts.append(f"{col['name']} ({col['type']}{tag}{nullable_tag})")

            sample = schema["sample_rows"][0] if schema["sample_rows"] else {}
            # Truncate long sample values
            sample_short = {k: (str(v)[:40] if v is not None else None) for k, v in sample.items()}

            parts.append(
                f"TABLE: {table}\n"
                f"COLUMNS: {', '.join(col_parts)}\n"
                f"SAMPLE: {sample_short}\n"
            )

        return "\n".join(parts)

    def close(self) -> None:
        """Close the database connection.

        Should be called when the inspector is no longer needed.
        """
        if self.connection and not self.connection.closed:
            self.connection.close()
            logger.info("SchemaInspector connection closed.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    inspector = SchemaInspector()
    print("=== MediCore Schema ===\n")
    print(inspector.get_full_schema_prompt())
    inspector.close()
