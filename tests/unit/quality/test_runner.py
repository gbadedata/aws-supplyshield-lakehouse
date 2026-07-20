"""Tests for the verified raw-to-quality lifecycle."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from supplyshield.ingestion.extractor import (
    ExtractionResult,
    IncrementalExtractor,
)
from supplyshield.ingestion.specs import (
    ORDERS_SPEC,
    DatasetSpec,
)
from supplyshield.ingestion.state import JsonWatermarkStore
from supplyshield.ingestion.watermarks import Watermark
from supplyshield.quality.runner import (
    QualityRunOutcome,
    RawBatchVerificationError,
    run_quality_for_artifact,
    run_quality_for_extraction,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS_DIRECTORY = REPOSITORY_ROOT / "quality" / "contracts"
OBSERVED_AT = datetime(
    2026,
    7,
    1,
    10,
    30,
    tzinfo=UTC,
)


class FakeReader:
    """Return deterministic in-memory source rows."""

    def __init__(
        self,
        rows: Iterable[Mapping[str, object]],
    ) -> None:
        self.rows = list(rows)

    def read_rows(
        self,
        spec: DatasetSpec,
        start: Watermark,
    ) -> Iterable[Mapping[str, object]]:
        """Return configured rows in source order."""
        del spec
        del start
        return iter(self.rows)


def valid_order(
    *,
    order_id: str = "ORD-1001",
    currency: str = "GBP",
    updated_at: datetime | None = None,
) -> dict[str, object]:
    """Create one contract-valid source order."""
    effective_updated_at = updated_at or datetime(
        2026,
        7,
        1,
        10,
        0,
        tzinfo=UTC,
    )

    return {
        "order_id": order_id,
        "customer_id": "CUS-1001",
        "order_status": "confirmed",
        "order_timestamp": datetime(
            2026,
            7,
            1,
            9,
            0,
            tzinfo=UTC,
        ),
        "currency": currency,
        "updated_at": effective_updated_at,
    }


def build_extractor(
    tmp_path: Path,
) -> IncrementalExtractor:
    """Create an extractor with isolated raw and state paths."""
    return IncrementalExtractor(
        output_root=tmp_path / "raw",
        state_store=JsonWatermarkStore(tmp_path / "state" / "watermarks.json"),
    )


def extract_rows(
    extractor: IncrementalExtractor,
    rows: Iterable[Mapping[str, object]],
) -> ExtractionResult:
    """Run the real immutable extractor."""
    return extractor.extract(
        ORDERS_SPEC,
        FakeReader(rows),
    )


def run_quality(
    tmp_path: Path,
    extraction: ExtractionResult,
) -> QualityRunOutcome:
    """Run verified quality processing."""
    return run_quality_for_extraction(
        extraction=extraction,
        contracts_directory=CONTRACTS_DIRECTORY,
        output_root=tmp_path / "quality",
        observed_at=OBSERVED_AT,
    )


def test_valid_extraction_is_verified_and_published(
    tmp_path: Path,
) -> None:
    """A trustworthy raw batch passes and is published."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    outcome = run_quality(tmp_path, extraction)

    assert outcome.skipped is False
    assert outcome.passed is True
    assert outcome.failed_rules == ()
    assert outcome.publication is not None
    assert outcome.publication.report_path.is_file()

    report = json.loads(outcome.publication.report_path.read_text(encoding="utf-8"))

    assert report["status"] == "passed"
    assert report["batch_id"] == extraction.batch_id
    assert report["valid_records"] == 1
    assert report["quarantined_records"] == 0


def test_genuine_no_change_extraction_is_skipped(
    tmp_path: Path,
) -> None:
    """An empty incremental rerun creates no quality output."""
    extractor = build_extractor(tmp_path)

    extract_rows(
        extractor,
        [valid_order()],
    )
    no_change = extract_rows(extractor, [])

    assert no_change.no_changes is True
    assert no_change.batch_id is None
    assert no_change.artifact_path is None

    outcome = run_quality(tmp_path, no_change)

    assert outcome.skipped is True
    assert outcome.passed is None
    assert outcome.publication is None
    assert outcome.failed_rules == ()
    assert not (tmp_path / "quality").exists()


def test_identical_quality_rerun_reuses_publication(
    tmp_path: Path,
) -> None:
    """The verified quality transition is idempotent."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    first = run_quality(tmp_path, extraction)
    second = run_quality(tmp_path, extraction)

    assert first.publication is not None
    assert second.publication is not None
    assert first.publication.destination == (second.publication.destination)
    assert first.publication.reused_existing_artifact is False
    assert second.publication.reused_existing_artifact is True


def test_tampered_data_checksum_is_rejected(
    tmp_path: Path,
) -> None:
    """Modified raw data cannot reach quality validation."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    assert extraction.artifact_path is not None

    data_path = extraction.artifact_path / "data.jsonl"
    data_path.write_text(
        data_path.read_text(encoding="utf-8") + '{"tampered":true}\n',
        encoding="utf-8",
    )

    with pytest.raises(
        RawBatchVerificationError,
        match="checksum",
    ):
        run_quality(tmp_path, extraction)

    assert not (tmp_path / "quality").exists()


def test_tampered_manifest_identity_is_rejected(
    tmp_path: Path,
) -> None:
    """Manifest mutation invalidates its deterministic ID."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    assert extraction.artifact_path is not None

    manifest_path = extraction.artifact_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["contract_version"] = 999

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        RawBatchVerificationError,
        match="deterministic batch ID",
    ):
        run_quality(tmp_path, extraction)

    assert not (tmp_path / "quality").exists()


def test_extraction_row_count_mismatch_is_rejected(
    tmp_path: Path,
) -> None:
    """Runtime metadata must agree with the manifest."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    inconsistent = replace(
        extraction,
        row_count=extraction.row_count + 1,
    )

    with pytest.raises(
        RawBatchVerificationError,
        match="row count",
    ):
        run_quality(tmp_path, inconsistent)

    assert not (tmp_path / "quality").exists()


def test_failed_quality_gate_is_published(
    tmp_path: Path,
) -> None:
    """Contract-invalid data produces a failed report."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order(currency="gbp")],
    )

    outcome = run_quality(tmp_path, extraction)

    assert outcome.skipped is False
    assert outcome.passed is False
    assert outcome.publication is not None
    assert "quality.minimum_completeness" in (outcome.failed_rules)

    report = json.loads(outcome.publication.report_path.read_text(encoding="utf-8"))

    assert report["status"] == "failed"
    assert report["valid_records"] == 0
    assert report["quarantined_records"] == 1


def test_artifact_entry_point_validates_batch(
    tmp_path: Path,
) -> None:
    """An existing raw artifact can be processed directly."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    assert extraction.artifact_path is not None

    outcome = run_quality_for_artifact(
        artifact_path=extraction.artifact_path,
        contracts_directory=CONTRACTS_DIRECTORY,
        output_root=tmp_path / "artifact-quality",
        observed_at=OBSERVED_AT,
    )

    assert outcome.passed is True
    assert outcome.skipped is False
    assert outcome.batch_id == extraction.batch_id
    assert outcome.publication is not None
    assert outcome.publication.report_path.is_file()


def test_artifact_entry_point_rejects_invalid_dataset(
    tmp_path: Path,
) -> None:
    """Invalid manifest identity fails before publication."""
    extractor = build_extractor(tmp_path)
    extraction = extract_rows(
        extractor,
        [valid_order()],
    )

    assert extraction.artifact_path is not None

    manifest_path = extraction.artifact_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["dataset"] = None

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        RawBatchVerificationError,
        match="dataset is invalid",
    ):
        run_quality_for_artifact(
            artifact_path=extraction.artifact_path,
            contracts_directory=CONTRACTS_DIRECTORY,
            output_root=tmp_path / "artifact-quality",
            observed_at=OBSERVED_AT,
        )

    assert not (tmp_path / "artifact-quality").exists()
