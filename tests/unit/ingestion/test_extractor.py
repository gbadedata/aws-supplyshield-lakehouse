"""Tests for immutable incremental extraction artefacts."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from supplyshield.ingestion.extractor import (
    ExtractionError,
    IncrementalExtractor,
)
from supplyshield.ingestion.specs import ORDERS_SPEC
from supplyshield.ingestion.state import JsonWatermarkStore
from supplyshield.ingestion.watermarks import Watermark


class FakeReader:
    """Return deterministic in-memory source rows."""

    def __init__(
        self,
        rows: Iterable[Mapping[str, object]],
    ) -> None:
        self.rows = list(rows)

    def read_rows(
        self,
        spec: object,
        start: Watermark,
    ) -> Iterable[Mapping[str, object]]:
        del spec
        del start
        return iter(self.rows)


def order_row(
    order_id: str,
    updated_at: datetime,
) -> dict[str, object]:
    """Create one valid synthetic order source row."""
    return {
        "order_id": order_id,
        "customer_id": "CUS-001",
        "order_status": "confirmed",
        "order_timestamp": datetime(
            2026,
            7,
            1,
            8,
            0,
            tzinfo=UTC,
        ),
        "currency": "GBP",
        "updated_at": updated_at,
        "test_decimal": Decimal("19.90"),
    }


def test_extract_writes_manifest_data_and_state(
    tmp_path: Path,
) -> None:
    """A successful batch is durable before state advances."""
    store = JsonWatermarkStore(tmp_path / "state.json")
    extractor = IncrementalExtractor(
        tmp_path / "raw",
        store,
    )
    rows = [
        order_row(
            "ORD-1001",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        ),
        order_row(
            "ORD-1002",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        ),
    ]

    result = extractor.extract(
        ORDERS_SPEC,
        FakeReader(rows),
    )

    assert result.row_count == 2
    assert result.batch_id is not None
    assert result.artifact_path is not None
    assert result.no_changes is False
    assert result.reused_existing_artifact is False

    manifest = json.loads(
        (result.artifact_path / "manifest.json").read_text(encoding="utf-8")
    )
    data_lines = (
        (result.artifact_path / "data.jsonl").read_text(encoding="utf-8").splitlines()
    )

    assert manifest["row_count"] == 2
    assert manifest["batch_id"] == result.batch_id
    assert len(data_lines) == 2
    assert '"test_decimal":"19.90"' in data_lines[0]
    assert store.load("orders", 1) == result.end_watermark


def test_no_changes_does_not_create_batch(
    tmp_path: Path,
) -> None:
    """An empty incremental read leaves state and storage unchanged."""
    store = JsonWatermarkStore(tmp_path / "state.json")
    extractor = IncrementalExtractor(
        tmp_path / "raw",
        store,
    )

    result = extractor.extract(
        ORDERS_SPEC,
        FakeReader([]),
    )

    assert result.no_changes is True
    assert result.batch_id is None
    assert result.artifact_path is None
    assert store.load("orders", 1) == Watermark.initial(1)


def test_existing_deterministic_batch_is_reused(
    tmp_path: Path,
) -> None:
    """A crash before state persistence must not duplicate raw data."""
    output_root = tmp_path / "raw"
    rows = [
        order_row(
            "ORD-1001",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        )
    ]

    first_store = JsonWatermarkStore(tmp_path / "first-state.json")
    first_result = IncrementalExtractor(
        output_root,
        first_store,
    ).extract(
        ORDERS_SPEC,
        FakeReader(rows),
    )

    second_store = JsonWatermarkStore(tmp_path / "second-state.json")
    second_result = IncrementalExtractor(
        output_root,
        second_store,
    ).extract(
        ORDERS_SPEC,
        FakeReader(rows),
    )

    assert second_result.batch_id == first_result.batch_id
    assert second_result.reused_existing_artifact is True
    assert second_store.load("orders", 1) == (second_result.end_watermark)


def test_corrupt_existing_batch_is_rejected(
    tmp_path: Path,
) -> None:
    """Existing artefacts must pass checksum verification."""
    output_root = tmp_path / "raw"
    rows = [
        order_row(
            "ORD-1001",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        )
    ]

    first_result = IncrementalExtractor(
        output_root,
        JsonWatermarkStore(tmp_path / "first-state.json"),
    ).extract(
        ORDERS_SPEC,
        FakeReader(rows),
    )

    assert first_result.artifact_path is not None

    data_path = first_result.artifact_path / "data.jsonl"
    data_path.write_text("corrupt\n", encoding="utf-8")

    with pytest.raises(
        ExtractionError,
        match="checksum does not match",
    ):
        IncrementalExtractor(
            output_root,
            JsonWatermarkStore(tmp_path / "second-state.json"),
        ).extract(
            ORDERS_SPEC,
            FakeReader(rows),
        )


def test_out_of_order_source_rows_are_rejected(
    tmp_path: Path,
) -> None:
    """The source reader must produce strict compound ordering."""
    rows = [
        order_row(
            "ORD-1002",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        ),
        order_row(
            "ORD-1001",
            datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        ),
    ]

    with pytest.raises(
        ExtractionError,
        match="not strictly ordered",
    ):
        IncrementalExtractor(
            tmp_path / "raw",
            JsonWatermarkStore(tmp_path / "state.json"),
        ).extract(
            ORDERS_SPEC,
            FakeReader(rows),
        )
