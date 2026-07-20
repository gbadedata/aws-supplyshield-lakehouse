"""Tests for atomic quality-artifact publication."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QualityGateStatus,
    QuarantinedRecord,
    ValidationIssue,
)
from supplyshield.quality.publisher import (
    QualityPublicationError,
    publish_quality_result,
)


def passed_result(
    *,
    batch_id: str = "batch-001",
) -> BatchValidationResult:
    """Return a valid publishable batch result."""
    records = (
        {"order_id": "ORD-1001", "currency": "GBP"},
        {"order_id": "ORD-1002", "currency": "USD"},
    )

    report = BatchValidationReport(
        contract_name="orders",
        contract_version=1,
        batch_id=batch_id,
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

    return BatchValidationResult(
        report=report,
        valid_records=records,
        quarantined_records=(),
    )


def failed_result() -> BatchValidationResult:
    """Return a result containing one quarantined record."""
    quarantine = QuarantinedRecord(
        line_number=2,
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

    report = BatchValidationReport(
        contract_name="orders",
        contract_version=1,
        batch_id="batch-002",
        total_records=2,
        valid_records=1,
        quarantined_records=1,
        corrupt_records=0,
        duplicate_records=0,
        completeness=0.5,
        duplicate_rate=0.0,
        freshness_minutes=10.0,
        status=QualityGateStatus.FAILED,
        failed_rules=("quality.minimum_completeness",),
    )

    return BatchValidationResult(
        report=report,
        valid_records=(
            {
                "order_id": "ORD-1001",
                "currency": "GBP",
            },
        ),
        quarantined_records=(quarantine,),
    )


def sha256_file(path: Path) -> str:
    """Calculate a file digest independently."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_publication_creates_complete_artifact(
    tmp_path: Path,
) -> None:
    """Publication writes valid, quarantine and report files."""
    publication = publish_quality_result(
        result=passed_result(),
        output_root=tmp_path,
    )

    assert publication.reused_existing_artifact is False
    assert publication.destination.is_dir()
    assert publication.valid_path.is_file()
    assert publication.quarantine_path.is_file()
    assert publication.report_path.is_file()

    valid_lines = publication.valid_path.read_text(encoding="utf-8").splitlines()

    assert len(valid_lines) == 2
    assert publication.quarantine_path.read_bytes() == b""

    report = json.loads(publication.report_path.read_text(encoding="utf-8"))

    assert report["status"] == "passed"
    assert report["valid_records"] == 2
    assert report["artifacts"]["valid_records"]["sha256"] == sha256_file(
        publication.valid_path
    )
    assert report["artifacts"]["quarantine_records"]["sha256"] == sha256_file(
        publication.quarantine_path
    )


def test_identical_rerun_reuses_artifact(
    tmp_path: Path,
) -> None:
    """An identical rerun is safely idempotent."""
    first = publish_quality_result(
        result=passed_result(),
        output_root=tmp_path,
    )
    second = publish_quality_result(
        result=passed_result(),
        output_root=tmp_path,
    )

    assert first.destination == second.destination
    assert second.reused_existing_artifact is True


def test_conflicting_rerun_is_rejected(
    tmp_path: Path,
) -> None:
    """The same batch ID cannot overwrite other content."""
    publish_quality_result(
        result=passed_result(),
        output_root=tmp_path,
    )

    conflicting = passed_result()
    conflicting.valid_records[0]["currency"] = "EUR"

    with pytest.raises(
        QualityPublicationError,
        match="conflicts",
    ):
        publish_quality_result(
            result=conflicting,
            output_root=tmp_path,
        )

    publication_directory = tmp_path / "contract=orders" / "batch_id=batch-001"
    original_lines = (publication_directory / "valid.jsonl").read_text(encoding="utf-8")

    assert '"currency":"GBP"' in original_lines
    assert '"currency":"EUR"' not in original_lines


def test_quarantine_reasons_are_published(
    tmp_path: Path,
) -> None:
    """Quarantine output preserves stable reason codes."""
    publication = publish_quality_result(
        result=failed_result(),
        output_root=tmp_path,
    )

    lines = publication.quarantine_path.read_text(encoding="utf-8").splitlines()

    assert len(lines) == 1

    document = json.loads(lines[0])

    assert document["line_number"] == 2
    assert document["issues"][0]["rule_id"] == ("field.nullable")
    assert document["issues"][0]["severity"] == "error"


@pytest.mark.parametrize(
    ("contract_name", "batch_id"),
    [
        ("../orders", "batch-001"),
        ("orders", "../batch-001"),
        ("orders/name", "batch-001"),
        ("orders", "batch/001"),
    ],
)
def test_unsafe_path_components_are_rejected(
    tmp_path: Path,
    contract_name: str,
    batch_id: str,
) -> None:
    """Contract and batch identifiers cannot escape output."""
    original = passed_result(batch_id=batch_id)
    report = original.report

    unsafe_report = BatchValidationReport(
        contract_name=contract_name,
        contract_version=report.contract_version,
        batch_id=batch_id,
        total_records=report.total_records,
        valid_records=report.valid_records,
        quarantined_records=report.quarantined_records,
        corrupt_records=report.corrupt_records,
        duplicate_records=report.duplicate_records,
        completeness=report.completeness,
        duplicate_rate=report.duplicate_rate,
        freshness_minutes=report.freshness_minutes,
        status=report.status,
        failed_rules=report.failed_rules,
    )

    unsafe_result = BatchValidationResult(
        report=unsafe_report,
        valid_records=original.valid_records,
        quarantined_records=(),
    )

    with pytest.raises(
        QualityPublicationError,
        match="unsafe characters",
    ):
        publish_quality_result(
            result=unsafe_result,
            output_root=tmp_path,
        )
