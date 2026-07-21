"""Tests for published quality-artifact verification."""

import hashlib
import json
from pathlib import Path

import pytest

from supplyshield.reconciliation.quality_loader import (
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
    load_quality_artifact,
)


def sha256_bytes(content: bytes) -> str:
    """Calculate an independent SHA-256 digest."""
    return hashlib.sha256(content).hexdigest()


def write_quality_artifact(
    root: Path,
    *,
    dataset: str = "orders",
    batch_id: str = "batch-001",
    records: list[object] | None = None,
    status: str = "passed",
    reported_count: int | None = None,
    directory_contract: str | None = None,
    directory_batch: str | None = None,
) -> Path:
    """Create one representative quality publication."""
    values = records if records is not None else [{"order_id": "ORD-1001"}]

    valid_content = b"".join(
        (
            json.dumps(
                value,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        for value in values
    )

    contract_component = (
        directory_contract if directory_contract is not None else dataset
    )
    batch_component = directory_batch if directory_batch is not None else batch_id

    artifact_path = (
        root / f"contract={contract_component}" / f"batch_id={batch_component}"
    )
    artifact_path.mkdir(parents=True)

    (artifact_path / "valid.jsonl").write_bytes(valid_content)
    (artifact_path / "quarantine.jsonl").write_bytes(b"")

    report = {
        "contract_name": dataset,
        "contract_version": 1,
        "batch_id": batch_id,
        "total_records": len(values),
        "valid_records": (len(values) if reported_count is None else reported_count),
        "quarantined_records": 0,
        "status": status,
        "failed_rules": (
            [] if status == "passed" else ["quality.minimum_completeness"]
        ),
        "artifacts": {
            "valid_records": {
                "sha256": sha256_bytes(valid_content),
            },
            "quarantine_records": {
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


def test_loads_verified_passed_quality_artifact(
    tmp_path: Path,
) -> None:
    """A complete passed artifact is loaded."""
    artifact_path = write_quality_artifact(
        tmp_path,
    )

    loaded = load_quality_artifact(
        artifact_path=artifact_path,
        expected_dataset="orders",
    )

    assert loaded.summary.dataset == "orders"
    assert loaded.summary.contract_version == 1
    assert loaded.summary.accepted_records == 1
    assert len(loaded.summary.valid_sha256) == 64
    assert len(loaded.summary.report_sha256) == 64
    assert loaded.records == ({"order_id": "ORD-1001"},)


def test_rejects_failed_upstream_quality_gate(
    tmp_path: Path,
) -> None:
    """A trusted failed quality report is not promotable."""
    artifact_path = write_quality_artifact(
        tmp_path,
        status="failed",
    )

    with pytest.raises(
        QualityInputNotPassedError,
        match="did not pass",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_contract_directory_mismatch(
    tmp_path: Path,
) -> None:
    """Directory identity must match the report contract."""
    artifact_path = write_quality_artifact(
        tmp_path,
        directory_contract="wrong",
    )

    with pytest.raises(
        QualityArtifactVerificationError,
        match="parent directory",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_batch_directory_mismatch(
    tmp_path: Path,
) -> None:
    """Directory identity must match the report batch."""
    artifact_path = write_quality_artifact(
        tmp_path,
        directory_batch="wrong",
    )

    with pytest.raises(
        QualityArtifactVerificationError,
        match="batch ID",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_tampered_valid_file(
    tmp_path: Path,
) -> None:
    """Accepted data cannot change after publication."""
    artifact_path = write_quality_artifact(
        tmp_path,
    )

    with (artifact_path / "valid.jsonl").open("ab") as handle:
        handle.write(b'{"order_id":"ORD-TAMPERED"}\n')

    with pytest.raises(
        QualityArtifactVerificationError,
        match="checksum",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_record_count_mismatch(
    tmp_path: Path,
) -> None:
    """Physical accepted records must match the report."""
    artifact_path = write_quality_artifact(
        tmp_path,
        reported_count=2,
    )

    with pytest.raises(
        QualityArtifactVerificationError,
        match="record count",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_non_object_jsonl_record(
    tmp_path: Path,
) -> None:
    """Every accepted JSONL record must be an object."""
    artifact_path = write_quality_artifact(
        tmp_path,
        records=[["not", "an", "object"]],
    )

    with pytest.raises(
        QualityArtifactVerificationError,
        match="must be an object",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )


def test_rejects_unexpected_artifact_member(
    tmp_path: Path,
) -> None:
    """Unexpected files invalidate the immutable layout."""
    artifact_path = write_quality_artifact(
        tmp_path,
    )
    (artifact_path / "unexpected.txt").write_text(
        "unexpected",
        encoding="utf-8",
    )

    with pytest.raises(
        QualityArtifactVerificationError,
        match="unexpected",
    ):
        load_quality_artifact(
            artifact_path=artifact_path,
            expected_dataset="orders",
        )
