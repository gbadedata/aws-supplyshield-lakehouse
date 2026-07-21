"""Tests for cross-dataset reconciliation models."""

import pytest

from supplyshield.reconciliation.models import (
    QualityInputSummary,
    ReconciliationReport,
    ReconciliationResult,
    ReconciliationStatus,
)

DIGEST = "a" * 64


def input_summary(
    dataset: str,
    accepted_records: int,
) -> QualityInputSummary:
    """Create one verified quality-input summary."""
    return QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=f"{dataset}-batch-001",
        accepted_records=accepted_records,
        valid_sha256=DIGEST,
        report_sha256=DIGEST,
    )


def passed_report() -> ReconciliationReport:
    """Create a consistent passed reconciliation report."""
    return ReconciliationReport(
        reconciliation_id="reconciliation-001",
        orders=input_summary("orders", 5),
        order_lines=input_summary("order_lines", 8),
        orders_record_count=5,
        order_lines_record_count=8,
        orphan_order_line_count=0,
        duplicate_order_count=0,
        duplicate_order_line_count=0,
        status=ReconciliationStatus.PASSED,
        failed_rules=(),
    )


def test_passed_report_is_promotion_eligible() -> None:
    """A passed report permits downstream promotion."""
    assert passed_report().passed is True


def test_invalid_quality_digest_is_rejected() -> None:
    """Quality inputs require a valid SHA-256 digest."""
    with pytest.raises(
        ValueError,
        match="SHA-256",
    ):
        QualityInputSummary(
            dataset="orders",
            contract_name="orders",
            contract_version=1,
            batch_id="batch-001",
            accepted_records=5,
            valid_sha256="invalid",
            report_sha256=DIGEST,
        )


def test_input_dataset_roles_are_enforced() -> None:
    """Parent and child input roles cannot be reversed."""
    with pytest.raises(
        ValueError,
        match="dataset orders",
    ):
        ReconciliationReport(
            reconciliation_id="reconciliation-001",
            orders=input_summary("order_lines", 8),
            order_lines=input_summary("order_lines", 8),
            orders_record_count=8,
            order_lines_record_count=8,
            orphan_order_line_count=0,
            duplicate_order_count=0,
            duplicate_order_line_count=0,
            status=ReconciliationStatus.PASSED,
            failed_rules=(),
        )


def test_quality_and_file_counts_must_match() -> None:
    """Physical records must reconcile to quality metadata."""
    with pytest.raises(
        ValueError,
        match="orders record count",
    ):
        ReconciliationReport(
            reconciliation_id="reconciliation-001",
            orders=input_summary("orders", 5),
            order_lines=input_summary("order_lines", 8),
            orders_record_count=4,
            order_lines_record_count=8,
            orphan_order_line_count=0,
            duplicate_order_count=0,
            duplicate_order_line_count=0,
            status=ReconciliationStatus.PASSED,
            failed_rules=(),
        )


def test_failed_report_requires_failed_rule() -> None:
    """A failed status must identify its failed gate."""
    with pytest.raises(
        ValueError,
        match="must contain failed rules",
    ):
        ReconciliationReport(
            reconciliation_id="reconciliation-001",
            orders=input_summary("orders", 5),
            order_lines=input_summary("order_lines", 8),
            orders_record_count=5,
            order_lines_record_count=8,
            orphan_order_line_count=1,
            duplicate_order_count=0,
            duplicate_order_line_count=0,
            status=ReconciliationStatus.FAILED,
            failed_rules=(),
        )


def test_orphan_payload_must_match_report() -> None:
    """Attached orphan evidence must reconcile to its count."""
    report = ReconciliationReport(
        reconciliation_id="reconciliation-001",
        orders=input_summary("orders", 5),
        order_lines=input_summary("order_lines", 8),
        orders_record_count=5,
        order_lines_record_count=8,
        orphan_order_line_count=1,
        duplicate_order_count=0,
        duplicate_order_line_count=0,
        status=ReconciliationStatus.FAILED,
        failed_rules=("referential_integrity.orphan_order_line",),
    )

    with pytest.raises(
        ValueError,
        match="orphan payload count",
    ):
        ReconciliationResult(
            report=report,
            orphan_order_lines=(),
        )


def test_consistent_failed_result_retains_orphan() -> None:
    """A failed result preserves its orphan evidence."""
    orphan = {
        "order_id": "ORD-MISSING",
        "order_line_id": "LINE-001",
    }

    report = ReconciliationReport(
        reconciliation_id="reconciliation-001",
        orders=input_summary("orders", 5),
        order_lines=input_summary("order_lines", 8),
        orders_record_count=5,
        order_lines_record_count=8,
        orphan_order_line_count=1,
        duplicate_order_count=0,
        duplicate_order_line_count=0,
        status=ReconciliationStatus.FAILED,
        failed_rules=("referential_integrity.orphan_order_line",),
    )

    result = ReconciliationResult(
        report=report,
        orphan_order_lines=(orphan,),
    )

    assert result.report.passed is False
    assert result.orphan_order_lines[0] == orphan
