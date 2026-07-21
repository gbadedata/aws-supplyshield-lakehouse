"""Tests for executable reconciliation orchestration."""

import hashlib
import json
from pathlib import Path

import pytest

from supplyshield.reconciliation.quality_loader import (
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
)
from supplyshield.reconciliation.runner import (
    run_reconciliation_for_artifacts,
)


def sha256_bytes(content: bytes) -> str:
    """Calculate an independent SHA-256 digest."""
    return hashlib.sha256(content).hexdigest()


def write_quality_artifact(
    root: Path,
    *,
    dataset: str,
    batch_id: str,
    records: list[dict[str, object]],
    status: str = "passed",
) -> Path:
    """Create one representative immutable quality artifact."""
    valid_content = b"".join(
        (
            json.dumps(
                record,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        for record in records
    )

    artifact_path = root / f"contract={dataset}" / f"batch_id={batch_id}"
    artifact_path.mkdir(parents=True)

    (artifact_path / "valid.jsonl").write_bytes(valid_content)
    (artifact_path / "quarantine.jsonl").write_bytes(b"")

    report = {
        "contract_name": dataset,
        "contract_version": 1,
        "batch_id": batch_id,
        "total_records": len(records),
        "valid_records": len(records),
        "quarantined_records": 0,
        "status": status,
        "failed_rules": ([] if status == "passed" else ["quality.freshness_minutes"]),
        "artifacts": {
            "valid_records": {
                "file": "valid.jsonl",
                "records": len(records),
                "sha256": sha256_bytes(valid_content),
            },
            "quarantine_records": {
                "file": "quarantine.jsonl",
                "records": 0,
                "sha256": sha256_bytes(b""),
            },
        },
    }

    (artifact_path / "quality-report.json").write_text(
        json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    return artifact_path


def write_inputs(
    root: Path,
    *,
    order_lines: list[dict[str, object]] | None = None,
    orders_status: str = "passed",
) -> tuple[Path, Path]:
    """Create related orders and order-lines quality artifacts."""
    orders_path = write_quality_artifact(
        root,
        dataset="orders",
        batch_id="orders-batch-001",
        records=[
            {"order_id": "ORD-1001"},
            {"order_id": "ORD-1002"},
        ],
        status=orders_status,
    )
    order_lines_path = write_quality_artifact(
        root,
        dataset="order_lines",
        batch_id="order-lines-batch-001",
        records=(
            order_lines
            if order_lines is not None
            else [
                {
                    "order_id": "ORD-1001",
                    "order_line_id": "LINE-001",
                },
                {
                    "order_id": "ORD-1002",
                    "order_line_id": "LINE-001",
                },
            ]
        ),
    )

    return orders_path, order_lines_path


def test_runner_publishes_passed_promotion_decision(
    tmp_path: Path,
) -> None:
    """Related trusted inputs produce promotable evidence."""
    orders_path, order_lines_path = write_inputs(tmp_path / "quality")

    outcome = run_reconciliation_for_artifacts(
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=tmp_path / "reconciliation",
    )

    assert outcome.passed is True
    assert outcome.failed_rules == ()
    assert outcome.orders_record_count == 2
    assert outcome.order_lines_record_count == 2
    assert outcome.orphan_order_line_count == 0
    assert outcome.publication.report_path.is_file()

    document = json.loads(outcome.publication.report_path.read_text(encoding="utf-8"))

    assert document["status"] == "passed"
    assert document["promotion_eligible"] is True


def test_runner_publishes_failed_orphan_gate(
    tmp_path: Path,
) -> None:
    """A trusted orphan is evidence-bearing gate failure."""
    orders_path, order_lines_path = write_inputs(
        tmp_path / "quality",
        order_lines=[
            {
                "order_id": "ORD-MISSING",
                "order_line_id": "LINE-999",
            }
        ],
    )

    outcome = run_reconciliation_for_artifacts(
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=tmp_path / "reconciliation",
    )

    assert outcome.passed is False
    assert outcome.failed_rules == ("reconciliation.order_lines.orphan_parent",)
    assert outcome.orphan_order_line_count == 1
    assert outcome.publication.orphan_path.read_text(encoding="utf-8") == (
        '{"order_id":"ORD-MISSING","order_line_id":"LINE-999"}\n'
    )


def test_runner_reuses_identical_publication(
    tmp_path: Path,
) -> None:
    """An identical end-to-end rerun reuses evidence."""
    orders_path, order_lines_path = write_inputs(tmp_path / "quality")
    output_root = tmp_path / "reconciliation"

    first = run_reconciliation_for_artifacts(
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=output_root,
    )
    second = run_reconciliation_for_artifacts(
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=output_root,
    )

    assert first.publication.reused_existing_artifact is False
    assert second.publication.reused_existing_artifact is True
    assert second.reconciliation_id == first.reconciliation_id


def test_runner_blocks_failed_upstream_quality(
    tmp_path: Path,
) -> None:
    """A failed upstream gate is operationally ineligible."""
    orders_path, order_lines_path = write_inputs(
        tmp_path / "quality",
        orders_status="failed",
    )
    output_root = tmp_path / "reconciliation"

    with pytest.raises(
        QualityInputNotPassedError,
        match="did not pass",
    ):
        run_reconciliation_for_artifacts(
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
            output_root=output_root,
        )

    assert not output_root.exists()


def test_runner_rejects_tampered_upstream_artifact(
    tmp_path: Path,
) -> None:
    """Checksum failure prevents reconciliation publication."""
    orders_path, order_lines_path = write_inputs(tmp_path / "quality")
    output_root = tmp_path / "reconciliation"

    with (order_lines_path / "valid.jsonl").open("ab") as handle:
        handle.write(b'{"order_id":"ORD-TAMPERED","order_line_id":"LINE-999"}\n')

    with pytest.raises(
        QualityArtifactVerificationError,
        match="checksum",
    ):
        run_reconciliation_for_artifacts(
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
            output_root=output_root,
        )

    assert not output_root.exists()
