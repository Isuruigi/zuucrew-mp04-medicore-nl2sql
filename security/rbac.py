"""RBAC — Role-Based Access Control for the MediCore NL2SQL system.

Maps hospital roles to allowed tables and validates that generated SQL
only references tables permitted for the requesting user's role.
"""

import logging
import re
from typing import Optional

import sqlparse
import sqlparse.sql
import sqlparse.tokens

logger = logging.getLogger(__name__)

# ─── Role → Allowed Tables Mapping ───────────────────────────────────────────

ROLE_TABLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": ["*"],  # all tables
    "doctor": [
        "patients", "appointments", "admissions", "diagnoses",
        "lab_orders", "prescriptions", "doctors", "specialties", "departments",
    ],
    "billing_staff": [
        "billing_invoices", "payments", "patients", "departments",
    ],
    "nurse": [
        "patients", "appointments", "admissions", "lab_orders", "prescriptions",
    ],
    "receptionist": [
        "patients", "appointments", "doctors", "departments", "specialties",
    ],
    "analyst": [
        "appointments", "admissions", "diagnoses", "billing_invoices",
        "payments", "departments", "specialties", "lab_orders",
        # no direct patient PII
    ],
}

_ALL_TABLES = [
    "departments", "specialties", "doctors", "staff", "patients",
    "appointments", "admissions", "diagnoses", "lab_orders",
    "prescriptions", "billing_invoices", "payments",
]


class RBACManager:
    """Manages role-based access control for NL2SQL queries.

    Controls which database tables each hospital role can query,
    filters the schema prompt to hide non-permitted tables, and
    validates generated SQL against the user's permissions.
    """

    def get_allowed_tables(self, role: str) -> list[str]:
        """Return the list of tables allowed for a given role.

        Args:
            role: Hospital role string (e.g. 'doctor', 'billing_staff').

        Returns:
            List of allowed table names. Returns ['*'] for admin,
            which means all tables are permitted.
        """
        return ROLE_TABLE_PERMISSIONS.get(role.lower(), [])

    def get_schema_for_role(self, role: str, full_schema: str) -> str:
        """Filter the full schema prompt to only include permitted tables.

        Billing staff will never see diagnoses schema. Doctors will never
        see billing_invoices schema. This prevents the LLM from generating
        queries touching forbidden tables.

        Args:
            role: Hospital role string.
            full_schema: Full schema prompt from SchemaInspector.

        Returns:
            Filtered schema string containing only allowed tables.
        """
        allowed = self.get_allowed_tables(role)
        if "*" in allowed:
            return full_schema  # admin sees everything

        filtered_blocks: list[str] = []
        # Schema blocks are separated by blank lines; each starts with "TABLE: <name>"
        for block in full_schema.strip().split("\n\n"):
            for table in allowed:
                if block.strip().startswith(f"TABLE: {table}"):
                    filtered_blocks.append(block)
                    break

        return "\n\n".join(filtered_blocks)

    def validate_query_tables(self, sql: str, role: str) -> tuple[bool, str]:
        """Check that a SQL query only references tables allowed for the role.

        Uses regex extraction to find all table names after FROM and JOIN
        keywords, then compares against the role's permission set.

        Args:
            sql: The generated SQL SELECT query.
            role: The requesting user's role.

        Returns:
            Tuple of (is_allowed: bool, reason: str). reason is empty on success.
        """
        allowed = self.get_allowed_tables(role)
        if "*" in allowed:
            return True, ""

        # Extract table names following FROM and JOIN
        table_pattern = re.compile(
            r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
            re.IGNORECASE,
        )
        referenced = {m.group(1).lower() for m in table_pattern.finditer(sql)}
        allowed_lower = {t.lower() for t in allowed}

        forbidden = referenced - allowed_lower
        if forbidden:
            return False, (
                f"Your role ('{role}') does not have access to: "
                f"{', '.join(sorted(forbidden))}. "
                f"Allowed tables: {', '.join(sorted(allowed_lower))}."
            )
        return True, ""

    def get_rbac_instruction(self, role: str) -> str:
        """Generate a schema-restriction instruction for the SQL Generator prompt.

        Args:
            role: Hospital role string.

        Returns:
            A plain-English instruction string to inject into the SQL Generator
            system prompt, or empty string for admin.
        """
        allowed = self.get_allowed_tables(role)
        if "*" in allowed:
            return ""

        table_list = ", ".join(sorted(allowed))
        return (
            f"You are assisting a '{role}' user. "
            f"ONLY query these tables: {table_list}. "
            f"Never reference any other tables, even if asked."
        )
