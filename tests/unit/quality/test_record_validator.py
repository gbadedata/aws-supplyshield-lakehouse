"""Tests for contract-driven raw-record validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from supplyshield.quality.record_validator import (
    validate_record,
)
from supplyshield.validation.contracts import load_contract
from supplyshield.validation.models import DataContract

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def orders_contract() -> DataContract:
    """Load the executable orders contract."""
    return load_contract(REPOSITORY_ROOT / "quality" / "contracts" / "orders-v1.yaml")


@pytest.fixture
def order_lines_contract() -> DataContract:
    """Load the executable order-lines contract."""
    return load_contract(
        REPOSITORY_ROOT / "quality" / "contracts" / "order-lines-v1.yaml"
    )


def valid_order() -> dict[str, object]:
    """Return one valid raw orders record."""
    return {
        "order_id": "ORD-1001",
        "customer_id": "CUS-1001",
        "order_status": "confirmed",
        "order_timestamp": "2026-07-01T09:00:00Z",
        "currency": "GBP",
        "updated_at": "2026-07-01T10:00:00Z",
    }


def valid_order_line() -> dict[str, object]:
    """Return one valid raw order-line record."""
    return {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-001",
        "product_id": "PROD-1001",
        "ordered_quantity": 2,
        "unit_price": "19.90",
        "discount_amount": "0.00",
        "tax_amount": "3.98",
        "updated_at": "2026-07-01T10:00:00Z",
    }


def issue_ids(
    result_issues: tuple[object, ...],
) -> set[str]:
    """Extract rule IDs without depending on issue order."""
    return {issue.rule_id for issue in result_issues if hasattr(issue, "rule_id")}


def test_valid_order_passes(
    orders_contract: DataContract,
) -> None:
    """A canonical raw order satisfies its contract."""
    result = validate_record(
        orders_contract,
        valid_order(),
    )

    assert result.is_valid is True
    assert result.issues == ()


def test_valid_order_line_passes(
    order_lines_contract: DataContract,
) -> None:
    """Canonical decimal strings satisfy the contract."""
    result = validate_record(
        order_lines_contract,
        valid_order_line(),
    )

    assert result.is_valid is True


def test_missing_and_unknown_fields_are_rejected(
    orders_contract: DataContract,
) -> None:
    """Missing declared and undeclared fields are reported."""
    record = valid_order()
    del record["customer_id"]
    record["unexpected"] = "value"

    result = validate_record(
        orders_contract,
        record,
    )

    assert result.is_valid is False
    assert issue_ids(result.issues) == {
        "field.required",
        "schema.unknown_field",
    }


def test_non_nullable_field_rejects_null(
    orders_contract: DataContract,
) -> None:
    """A present null value fails a non-nullable field."""
    record = valid_order()
    record["customer_id"] = None

    result = validate_record(
        orders_contract,
        record,
    )

    assert issue_ids(result.issues) == {"field.nullable"}


@pytest.mark.parametrize(
    ("value", "expected_rule"),
    [
        (True, "field.type"),
        ("2", "field.type"),
        (0, "numeric.minimum"),
    ],
)
def test_integer_validation(
    order_lines_contract: DataContract,
    value: object,
    expected_rule: str,
) -> None:
    """Integer fields reject coercion and enforce boundaries."""
    record = valid_order_line()
    record["ordered_quantity"] = value

    result = validate_record(
        order_lines_contract,
        record,
    )

    assert expected_rule in issue_ids(result.issues)


def test_decimal_must_use_raw_string_representation(
    order_lines_contract: DataContract,
) -> None:
    """JSON numeric decimals are rejected."""
    record = valid_order_line()
    record["unit_price"] = 19.90

    result = validate_record(
        order_lines_contract,
        record,
    )

    assert issue_ids(result.issues) == {"field.type"}


@pytest.mark.parametrize(
    ("value", "expected_rule"),
    [
        ("1e2", "decimal.format"),
        ("12.345", "decimal.scale"),
        ("12345678901234567.89", "decimal.precision"),
        ("-0.01", "numeric.minimum"),
    ],
)
def test_decimal_constraints(
    order_lines_contract: DataContract,
    value: str,
    expected_rule: str,
) -> None:
    """Decimal formatting, scale, precision and range apply."""
    record = valid_order_line()
    record["unit_price"] = value

    result = validate_record(
        order_lines_contract,
        record,
    )

    assert expected_rule in issue_ids(result.issues)


@pytest.mark.parametrize(
    ("field_name", "value", "expected_rule"),
    [
        (
            "order_status",
            "unknown",
            "string.allowed_values",
        ),
        (
            "currency",
            "gbp",
            "string.pattern",
        ),
    ],
)
def test_string_constraints(
    orders_contract: DataContract,
    field_name: str,
    value: str,
    expected_rule: str,
) -> None:
    """Allowed values and regex constraints are enforced."""
    record = valid_order()
    record[field_name] = value

    result = validate_record(
        orders_contract,
        record,
    )

    assert expected_rule in issue_ids(result.issues)


@pytest.mark.parametrize(
    ("value", "expected_rule"),
    [
        (
            "2026-07-01T10:00:00+00:00",
            "timestamp.utc_format",
        ),
        (
            "not-a-timestampZ",
            "timestamp.format",
        ),
        (
            123,
            "field.type",
        ),
    ],
)
def test_timestamp_constraints(
    orders_contract: DataContract,
    value: object,
    expected_rule: str,
) -> None:
    """Raw timestamps require canonical ISO UTC strings."""
    record = valid_order()
    record["updated_at"] = value

    result = validate_record(
        orders_contract,
        record,
    )

    assert expected_rule in issue_ids(result.issues)
