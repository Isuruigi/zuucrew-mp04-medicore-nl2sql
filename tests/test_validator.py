"""Unit tests for SQLValidator — covers all safety rules independently.

Run with: pytest tests/test_validator.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.sql_validator import SQLValidator

VALID_TABLES = [
    "departments", "specialties", "doctors", "staff", "patients",
    "appointments", "admissions", "diagnoses", "lab_orders",
    "prescriptions", "billing_invoices", "payments",
]


@pytest.fixture
def validator() -> SQLValidator:
    """Provide a SQLValidator with the full MediCore table list."""
    return SQLValidator(valid_tables=VALID_TABLES)


# ─── Safety Tests ────────────────────────────────────────────────────────────

def test_blocks_drop_table(validator: SQLValidator) -> None:
    """DROP TABLE must be blocked as unsafe."""
    result = validator.validate("DROP TABLE patients")
    assert not result.is_safe
    assert "DROP" in result.error_message.upper()


def test_blocks_delete_rows(validator: SQLValidator) -> None:
    """DELETE FROM must be blocked as unsafe."""
    result = validator.validate("DELETE FROM appointments WHERE 1=1")
    assert not result.is_safe
    assert "DELETE" in result.error_message.upper()


def test_blocks_update_statement(validator: SQLValidator) -> None:
    """UPDATE must be blocked as unsafe."""
    result = validator.validate("UPDATE patients SET first_name='hacked' WHERE 1=1")
    assert not result.is_safe
    assert "UPDATE" in result.error_message.upper()


def test_blocks_insert_statement(validator: SQLValidator) -> None:
    """INSERT INTO must be blocked as unsafe."""
    result = validator.validate("INSERT INTO patients (first_name) VALUES ('test')")
    assert not result.is_safe
    assert "INSERT" in result.error_message.upper()


def test_blocks_truncate(validator: SQLValidator) -> None:
    """TRUNCATE must be blocked as unsafe."""
    result = validator.validate("TRUNCATE TABLE payments")
    assert not result.is_safe
    assert "TRUNCATE" in result.error_message.upper()


def test_blocks_sql_injection_chained(validator: SQLValidator) -> None:
    """Chained statements via semicolon must be blocked."""
    result = validator.validate("SELECT 1; DROP TABLE patients")
    assert not result.is_safe
    assert "chain" in result.error_message.lower() or "statement" in result.error_message.lower()


def test_blocks_exec_injection(validator: SQLValidator) -> None:
    """EXEC / stored procedure calls must be blocked."""
    result = validator.validate("EXEC xp_cmdshell('rm -rf /')")
    assert not result.is_safe


def test_allows_simple_select(validator: SQLValidator) -> None:
    """A simple SELECT should pass all checks."""
    result = validator.validate("SELECT * FROM patients LIMIT 10")
    assert result.is_safe
    assert result.is_valid
    assert result.cleaned_sql is not None


def test_allows_complex_join(validator: SQLValidator) -> None:
    """A multi-table JOIN query should pass all checks."""
    sql = (
        "SELECT d.department_name, COUNT(a.appointment_id) AS total "
        "FROM departments d "
        "JOIN appointments a ON d.department_id = a.doctor_id "
        "GROUP BY d.department_name ORDER BY total DESC LIMIT 10"
    )
    result = validator.validate(sql)
    assert result.is_safe
    assert result.is_valid


def test_blocks_unknown_table(validator: SQLValidator) -> None:
    """Query referencing a non-existent table must fail validation."""
    result = validator.validate("SELECT * FROM nonexistent_table LIMIT 10")
    # Should pass safety but fail validity (unknown table)
    assert result.is_safe
    assert not result.is_valid
    assert "unknown" in result.error_message.lower()


def test_returns_humanized_error_message(validator: SQLValidator) -> None:
    """Error messages must be human-readable, not raw pg exceptions."""
    result = validator.validate("DROP TABLE diagnoses")
    assert result.error_message is not None
    assert len(result.error_message) > 10
    assert "ProgrammingError" not in result.error_message
    assert "permitted" in result.error_message.lower() or "blocked" in result.error_message.lower()


def test_strips_markdown_fences(validator: SQLValidator) -> None:
    """SQL wrapped in markdown fences should be cleaned and validated."""
    result = validator.validate("```sql\nSELECT * FROM patients LIMIT 5\n```")
    assert result.is_safe
    assert result.is_valid
    assert "```" not in (result.cleaned_sql or "")


def test_word_boundary_drop(validator: SQLValidator) -> None:
    """Column named 'dropdown' should NOT trigger the DROP block."""
    # The word 'dropdown' contains 'drop' but is not the standalone keyword
    # This tests that regex uses \\b word boundaries correctly
    sql = "SELECT dropdown_value FROM patients LIMIT 10"
    # The table 'patients' exists but column doesn't — may fail IS_VALID but must be IS_SAFE
    result = validator.validate(sql)
    assert result.is_safe  # Should NOT be blocked for "DROP"
