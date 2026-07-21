"""Tests for deterministic reconciliation publication."""

import hashlib
import json
from pathlib import Path

import pytest

from supplyshield.reconciliation.models import (
    QualityInputSummary,
    ReconciliationReport,
    ReconciliationResult,
    ReconciliationStatus,
)
from supplyshield.reconciliation.publisher import (
    ReconciliationPublicationError,
    publish_reconciliation_result,
)

ORDERS_VALID_SHA = "a" * 64
ORDERS_REPORT_SHA = "b" * 64
LINES_VALID_SHA = "c" * 64
LINES_REPORT_SHA = "d" * 64


def sha256_file(path: Path) -> str:
    """Calculate a file digest independently."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_summary(
    *,
    dataset: str,
    accepted_records: int,
) -> QualityInputSummary:
    """Create one quality-input identity."""
    return QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=f"{dataset}-batch-001",
        accepted_records=accepted_records,
        valid_sha256=(ORDERS_VALID_SHA if dataset == "orders" else LINES_VALID_SHA),
        report_sha256=(ORDERS_REPORT_SHA if dataset == "orders" else LINES_REPORT_SHA),
    )


def reconciliation_result(
    *,
    reconciliation_id: str = "reconciliation-001",
    orphan_records: tuple[dict[str, object], ...] = (),
    duplicate_order_count: int = 0,
    duplicate_order_line_count: int = 0,
) -> ReconciliationResult:
    """Create a consistent reconciliation result."""
    failed_rules: list[str] = []

    if duplicate_order_count:
        failed_rules.append("reconciliation.orders.duplicate_primary_key")

    if duplicate_order_line_count:
        failed_rules.append("reconciliation.order_lines.duplicate_primary_key")

    if orphan_records:
        failed_rules.append("reconciliation.order_lines.orphan_parent")

    status = (
        ReconciliationStatus.FAILED if failed_rules else ReconciliationStatus.PASSED
    )

    report = ReconciliationReport(
        reconciliation_id=reconciliation_id,
        orders=input_summary(
            dataset="orders",
            accepted_records=2,
        ),
        order_lines=input_summary(
            dataset="order_lines",
            accepted_records=3,
        ),
        orders_record_count=2,
        order_lines_record_count=3,
        orphan_order_line_count=len(orphan_records),
        duplicate_order_count=(duplicate_order_count),
        duplicate_order_line_count=(duplicate_order_line_count),
        status=status,
        failed_rules=tuple(failed_rules),
    )

    return ReconciliationResult(
        report=report,
        orphan_order_lines=orphan_records,
    )


def test_passed_result_publishes_complete_evidence(
    tmp_path: Path,
) -> None:
    """A passed result publishes an empty orphan artifact."""
    publication = publish_reconciliation_result(
        result=reconciliation_result(),
        output_root=tmp_path,
    )

    assert publication.reused_existing_artifact is False
    assert publication.destination.is_dir()
    assert publication.report_path.is_file()
    assert publication.orphan_path.is_file()
    assert publication.orphan_path.read_bytes() == b""

    report = json.loads(publication.report_path.read_text(encoding="utf-8"))

    assert report["publication_version"] == 1
    assert report["status"] == "passed"
    assert report["promotion_eligible"] is True
    assert report["failed_rules"] == []
    assert report["metrics"] == {
        "duplicate_order_count": 0,
        "duplicate_order_line_count": 0,
        "order_lines_record_count": 3,
        "orders_record_count": 2,
        "orphan_order_line_count": 0,
    }
    assert report["artifacts"]["orphan_order_lines"]["sha256"] == sha256_file(
        publication.orphan_path
    )


def test_failed_result_publishes_orphan_evidence(
    tmp_path: Path,
) -> None:
    """A failed result retains canonical orphan records."""
    orphan = {
        "product_id": "PROD-001",
        "order_line_id": "LINE-999",
        "order_id": "ORD-MISSING",
    }

    publication = publish_reconciliation_result(
        result=reconciliation_result(
            orphan_records=(orphan,),
        ),
        output_root=tmp_path,
    )

    assert publication.orphan_path.read_text(encoding="utf-8") == (
        '{"order_id":"ORD-MISSING",'
        '"order_line_id":"LINE-999",'
        '"product_id":"PROD-001"}\n'
    )

    report = json.loads(publication.report_path.read_text(encoding="utf-8"))

    assert report["status"] == "failed"
    assert report["promotion_eligible"] is False
    assert report["failed_rules"] == ["reconciliation.order_lines.orphan_parent"]
    assert report["artifacts"]["orphan_order_lines"]["records"] == 1


def test_report_contains_immutable_input_identity(
    tmp_path: Path,
) -> None:
    """The report links both upstream quality publications."""
    publication = publish_reconciliation_result(
        result=reconciliation_result(),
        output_root=tmp_path,
    )

    report = json.loads(publication.report_path.read_text(encoding="utf-8"))

    assert report["inputs"]["orders"] == {
        "accepted_records": 2,
        "batch_id": "orders-batch-001",
        "contract_name": "orders",
        "contract_version": 1,
        "dataset": "orders",
        "report_sha256": ORDERS_REPORT_SHA,
        "valid_sha256": ORDERS_VALID_SHA,
    }
    assert report["inputs"]["order_lines"]["report_sha256"] == LINES_REPORT_SHA


def test_identical_rerun_reuses_existing_artifact(
    tmp_path: Path,
) -> None:
    """An identical publication is safely idempotent."""
    result = reconciliation_result()

    first = publish_reconciliation_result(
        result=result,
        output_root=tmp_path,
    )
    second = publish_reconciliation_result(
        result=result,
        output_root=tmp_path,
    )

    assert first.reused_existing_artifact is False
    assert second.reused_existing_artifact is True
    assert second.destination == first.destination


def test_conflicting_rerun_is_rejected_without_overwrite(
    tmp_path: Path,
) -> None:
    """The same ID cannot silently acquire new evidence."""
    original = reconciliation_result(
        orphan_records=(
            {
                "order_id": "ORD-MISSING-A",
                "order_line_id": "LINE-001",
            },
        ),
    )
    conflicting = reconciliation_result(
        orphan_records=(
            {
                "order_id": "ORD-MISSING-B",
                "order_line_id": "LINE-001",
            },
        ),
    )

    first = publish_reconciliation_result(
        result=original,
        output_root=tmp_path,
    )
    original_report = first.report_path.read_bytes()
    original_orphans = first.orphan_path.read_bytes()

    with pytest.raises(
        ReconciliationPublicationError,
        match="conflicts",
    ):
        publish_reconciliation_result(
            result=conflicting,
            output_root=tmp_path,
        )

    assert first.report_path.read_bytes() == original_report
    assert first.orphan_path.read_bytes() == original_orphans


def test_unsafe_reconciliation_id_is_rejected(
    tmp_path: Path,
) -> None:
    """Publication cannot escape its configured root."""
    result = reconciliation_result(
        reconciliation_id="../unsafe",
    )

    with pytest.raises(
        ReconciliationPublicationError,
        match="safe path component",
    ):
        publish_reconciliation_result(
            result=result,
            output_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


def test_partial_staging_is_removed_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed write leaves no promotable partial artifact."""
    from supplyshield.reconciliation import publisher

    calls = 0
    original_write = publisher._write_bytes

    def failing_write(
        path: Path,
        content: bytes,
    ) -> None:
        nonlocal calls
        calls += 1

        if calls == 2:
            raise OSError("simulated write failure")

        original_write(path, content)

    monkeypatch.setattr(
        publisher,
        "_write_bytes",
        failing_write,
    )

    with pytest.raises(
        OSError,
        match="simulated write failure",
    ):
        publish_reconciliation_result(
            result=reconciliation_result(),
            output_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []
