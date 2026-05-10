"""Unit tests for RBACManager — role-based access control.

Run with: pytest tests/test_rbac.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from security.rbac import RBACManager

FULL_SCHEMA = """
TABLE: patients
COLUMNS: patient_id (integer, PK), first_name (varchar), last_name (varchar)
SAMPLE: {}

TABLE: appointments
COLUMNS: appointment_id (integer, PK), patient_id (integer, FK→patients)
SAMPLE: {}

TABLE: billing_invoices
COLUMNS: invoice_id (integer, PK), patient_id (integer, FK→patients)
SAMPLE: {}

TABLE: diagnoses
COLUMNS: diagnosis_id (integer, PK), patient_id (integer, FK→patients)
SAMPLE: {}

TABLE: payments
COLUMNS: payment_id (integer, PK), invoice_id (integer, FK→billing_invoices)
SAMPLE: {}

TABLE: lab_orders
COLUMNS: lab_order_id (integer, PK), patient_id (integer, FK→patients)
SAMPLE: {}

TABLE: prescriptions
COLUMNS: prescription_id (integer, PK), patient_id (integer, FK→patients)
SAMPLE: {}

TABLE: departments
COLUMNS: department_id (integer, PK), department_name (varchar)
SAMPLE: {}

TABLE: doctors
COLUMNS: doctor_id (integer, PK), first_name (varchar)
SAMPLE: {}

TABLE: specialties
COLUMNS: specialty_id (integer, PK), specialty_name (varchar)
SAMPLE: {}
"""


@pytest.fixture
def rbac() -> RBACManager:
    """Provide an RBACManager instance."""
    return RBACManager()


# ─── Permission Tests ────────────────────────────────────────────────────────

def test_admin_can_access_all_tables(rbac: RBACManager) -> None:
    """Admin role must have wildcard ('*') access."""
    allowed = rbac.get_allowed_tables("admin")
    assert "*" in allowed


def test_billing_staff_cannot_see_diagnoses(rbac: RBACManager) -> None:
    """billing_staff must NOT have access to diagnoses table."""
    allowed = rbac.get_allowed_tables("billing_staff")
    assert "diagnoses" not in allowed
    assert "billing_invoices" in allowed


def test_doctor_cannot_see_payments(rbac: RBACManager) -> None:
    """Doctors must NOT have access to payment tables."""
    allowed = rbac.get_allowed_tables("doctor")
    assert "payments" not in allowed
    assert "patients" in allowed


def test_analyst_cannot_see_patient_pii_tables(rbac: RBACManager) -> None:
    """Analysts must NOT have direct access to patients table."""
    allowed = rbac.get_allowed_tables("analyst")
    assert "patients" not in allowed
    assert "appointments" in allowed


def test_nurse_has_clinical_tables(rbac: RBACManager) -> None:
    """Nurses must have access to clinical tables."""
    allowed = rbac.get_allowed_tables("nurse")
    assert "patients" in allowed
    assert "appointments" in allowed
    assert "lab_orders" in allowed


# ─── SQL Validation Tests ────────────────────────────────────────────────────

def test_validate_query_catches_forbidden_table(rbac: RBACManager) -> None:
    """Billing staff SQL touching diagnoses must be rejected."""
    sql = "SELECT * FROM diagnoses WHERE severity = 'Critical' LIMIT 10"
    is_allowed, reason = rbac.validate_query_tables(sql, "billing_staff")
    assert not is_allowed
    assert "diagnoses" in reason


def test_validate_query_allows_permitted_table(rbac: RBACManager) -> None:
    """Billing staff SQL touching billing_invoices must be allowed."""
    sql = "SELECT * FROM billing_invoices WHERE status = 'Pending' LIMIT 10"
    is_allowed, reason = rbac.validate_query_tables(sql, "billing_staff")
    assert is_allowed


def test_admin_validate_allows_any_table(rbac: RBACManager) -> None:
    """Admin SQL touching any table must always be allowed."""
    sql = "SELECT * FROM diagnoses JOIN payments ON 1=1 LIMIT 1"
    is_allowed, reason = rbac.validate_query_tables(sql, "admin")
    assert is_allowed


# ─── Schema Filtering Tests ──────────────────────────────────────────────────

def test_schema_filtered_for_role_excludes_forbidden_tables(rbac: RBACManager) -> None:
    """Billing staff's schema must not contain diagnoses."""
    filtered = rbac.get_schema_for_role("billing_staff", FULL_SCHEMA)
    assert "TABLE: diagnoses" not in filtered
    assert "TABLE: billing_invoices" in filtered


def test_schema_for_admin_returns_full_schema(rbac: RBACManager) -> None:
    """Admin's schema must be the full unfiltered schema."""
    full = rbac.get_schema_for_role("admin", FULL_SCHEMA)
    assert full == FULL_SCHEMA


def test_rbac_instruction_contains_role_name(rbac: RBACManager) -> None:
    """RBAC instruction string must mention the role."""
    instruction = rbac.get_rbac_instruction("billing_staff")
    assert "billing_staff" in instruction
    assert "billing_invoices" in instruction
