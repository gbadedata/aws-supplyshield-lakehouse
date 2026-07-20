"""Tests for atomic extraction-watermark persistence."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from supplyshield.ingestion.state import (
    JsonWatermarkStore,
    StateStoreError,
)
from supplyshield.ingestion.watermarks import Watermark


def test_missing_state_returns_initial_watermark(
    tmp_path: Path,
) -> None:
    """A new dataset starts at the initial compound boundary."""
    store = JsonWatermarkStore(tmp_path / "state.json")

    assert store.load("orders", 1) == Watermark.initial(1)


def test_saved_watermarks_are_independent(
    tmp_path: Path,
) -> None:
    """Updating one dataset must preserve other dataset state."""
    store = JsonWatermarkStore(tmp_path / "state.json")
    orders = Watermark(
        datetime(2026, 7, 2, 10, 0, tzinfo=UTC),
        ("ORD-1002",),
    )
    lines = Watermark(
        datetime(2026, 7, 2, 11, 0, tzinfo=UTC),
        ("ORD-1006", "LINE-001"),
    )

    store.save("orders", orders)
    store.save("order_lines", lines)

    assert store.load("orders", 1) == orders
    assert store.load("order_lines", 2) == lines


def test_corrupt_state_is_rejected(tmp_path: Path) -> None:
    """Corrupt state must not silently reset extraction boundaries."""
    path = tmp_path / "state.json"
    path.write_text("{broken", encoding="utf-8")
    store = JsonWatermarkStore(path)

    with pytest.raises(
        StateStoreError,
        match="could not read extraction state",
    ):
        store.load("orders", 1)


def test_unsupported_state_version_is_rejected(
    tmp_path: Path,
) -> None:
    """Unknown state formats require explicit migration."""
    path = tmp_path / "state.json"
    path.write_text(
        '{"version": 99, "datasets": {}}\n',
        encoding="utf-8",
    )
    store = JsonWatermarkStore(path)

    with pytest.raises(
        StateStoreError,
        match="unsupported state document version",
    ):
        store.load("orders", 1)
