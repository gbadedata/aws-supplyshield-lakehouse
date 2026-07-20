"""Tests for batch-level quality result models."""

import pytest

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QualityGateStatus,
    QuarantinedRecord,
    ValidationIssue,
)


def passed_report() -> BatchValidationReport:
    """Return a consistent passed quality report."""
    return BatchValidationReport(
        contract_name="orders",
        contract_version=1,
        batch_id="batch-001",
        total_records=2,
        valid_records=2,
        quarantined_records=0,
        corrupt_records=0,
        duplicate_records=0,
        completeness=1.0,
        duplicate_rate=0.0,
        freshness_minutes=10.0,
        status=QualityGateStatus.PASSED,
        failed_rules=(),
    )


def test_passed_report_exposes_passed_status() -> None:
    """A report without failed gates is passed."""
    report = passed_report()

    assert report.passed is True


def test_inconsistent_record_counts_are_rejected() -> None:
    """Report totals must reconcile."""
    with pytest.raises(
        ValueError,
        match="must equal total_records",
    ):
        BatchValidationReport(
            contract_name="orders",
            contract_version=1,
            batch_id="batch-001",
            total_records=3,
            valid_records=1,
            quarantined_records=1,
            corrupt_records=0,
            duplicate_records=0,
            completeness=1.0,
            duplicate_rate=0.0,
            freshness_minutes=10.0,
            status=QualityGateStatus.PASSED,
            failed_rules=(),
        )


def test_failed_report_requires_failed_rule() -> None:
    """A failed status must identify its failed gate."""
    with pytest.raises(
        ValueError,
        match="must contain failed rules",
    ):
        BatchValidationReport(
            contract_name="orders",
            contract_version=1,
            batch_id="batch-001",
            total_records=1,
            valid_records=0,
            quarantined_records=1,
            corrupt_records=1,
            duplicate_records=0,
            completeness=0.0,
            duplicate_rate=0.0,
            freshness_minutes=None,
            status=QualityGateStatus.FAILED,
            failed_rules=(),
        )


def test_quarantined_record_requires_an_issue() -> None:
    """Quarantine entries cannot be reason-free."""
    with pytest.raises(
        ValueError,
        match="must contain an issue",
    ):
        QuarantinedRecord(
            line_number=1,
            raw_line="{}",
            record={},
            issues=(),
        )


def test_result_payload_counts_must_match_report() -> None:
    """The report and attached payloads must reconcile."""
    report = passed_report()

    with pytest.raises(
        ValueError,
        match="valid record payload count",
    ):
        BatchValidationResult(
            report=report,
            valid_records=({"order_id": "ORD-1001"},),
            quarantined_records=(),
        )


def test_valid_batch_result_is_constructed() -> None:
    """Consistent payloads produce a batch result."""
    report = passed_report()

    result = BatchValidationResult(
        report=report,
        valid_records=(
            {"order_id": "ORD-1001"},
            {"order_id": "ORD-1002"},
        ),
        quarantined_records=(),
    )

    assert result.report.passed is True
    assert result.report.valid_records == 2


def test_quarantine_entry_preserves_reason() -> None:
    """A quarantine record retains its stable rule ID."""
    entry = QuarantinedRecord(
        line_number=4,
        raw_line='{"order_id":null}',
        record={"order_id": None},
        issues=(
            ValidationIssue(
                rule_id="field.nullable",
                field="order_id",
                message="order_id must not be null",
            ),
        ),
    )

    assert entry.line_number == 4
    assert entry.issues[0].rule_id == "field.nullable"
