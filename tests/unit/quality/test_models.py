"""Tests for raw-quality result models."""

from supplyshield.quality.models import (
    RecordValidationResult,
    ValidationIssue,
    ValidationSeverity,
)


def test_result_without_issues_is_valid() -> None:
    """A record without issues is valid."""
    result = RecordValidationResult(
        record={"order_id": "ORD-1001"},
        issues=(),
    )

    assert result.is_valid is True


def test_error_issue_makes_record_invalid() -> None:
    """An error-level issue makes the record invalid."""
    result = RecordValidationResult(
        record={"order_id": None},
        issues=(
            ValidationIssue(
                rule_id="required.order_id",
                field="order_id",
                message="order_id is required",
            ),
        ),
    )

    assert result.is_valid is False


def test_warning_only_result_remains_valid() -> None:
    """Warnings alone do not quarantine a record."""
    result = RecordValidationResult(
        record={"order_id": "ORD-1001"},
        issues=(
            ValidationIssue(
                rule_id="freshness.order",
                field=None,
                message="record is older than expected",
                severity=ValidationSeverity.WARNING,
            ),
        ),
    )

    assert result.is_valid is True
