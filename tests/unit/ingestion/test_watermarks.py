"""Tests for compound extraction watermarks."""

from datetime import UTC, datetime

import pytest

from supplyshield.ingestion.specs import DatasetSpec
from supplyshield.ingestion.watermarks import (
    Watermark,
    WatermarkError,
)


def test_initial_watermark_uses_epoch_and_empty_keys() -> None:
    """Initial extraction starts before all valid source records."""
    watermark = Watermark.initial(2)

    assert watermark.updated_at == datetime(
        1970,
        1,
        1,
        tzinfo=UTC,
    )
    assert watermark.keys == ("", "")
    assert watermark.boundary_values == (
        datetime(1970, 1, 1, tzinfo=UTC),
        "",
        "",
    )


def test_watermark_round_trip() -> None:
    """Persisted watermark data must load without information loss."""
    original = Watermark(
        datetime(2026, 7, 2, 10, 0, tzinfo=UTC),
        ("ORD-1002",),
    )

    restored = Watermark.from_dict(original.to_dict(), 1)

    assert restored == original


def test_watermark_from_row_uses_ordered_keys() -> None:
    """Compound keys must preserve the configured key order."""
    watermark = Watermark.from_row(
        {
            "updated_at": datetime(
                2026,
                7,
                2,
                11,
                0,
                tzinfo=UTC,
            ),
            "order_id": "ORD-1006",
            "order_line_id": "LINE-001",
        },
        ("order_id", "order_line_id"),
    )

    assert watermark.keys == ("ORD-1006", "LINE-001")


def test_naive_watermark_timestamp_is_rejected() -> None:
    """Watermarks must never use ambiguous naive timestamps."""
    with pytest.raises(
        WatermarkError,
        match="timezone-aware",
    ):
        Watermark(datetime(2026, 7, 2, 10, 0), ("ORD-1",))


def test_dataset_spec_requires_updated_at() -> None:
    """Incremental datasets must expose the watermark timestamp."""
    with pytest.raises(
        ValueError,
        match="must include updated_at",
    ):
        DatasetSpec(
            name="broken",
            schema="commerce",
            table="broken",
            columns=("id",),
            key_columns=("id",),
            contract_version=1,
        )


def test_dataset_spec_requires_selected_key_columns() -> None:
    """Business keys must be included in selected source columns."""
    with pytest.raises(
        ValueError,
        match="key columns are not selected",
    ):
        DatasetSpec(
            name="broken",
            schema="commerce",
            table="broken",
            columns=("updated_at",),
            key_columns=("id",),
            contract_version=1,
        )


def test_non_initial_empty_key_is_rejected() -> None:
    """Empty keys are valid only for the initial epoch boundary."""
    with pytest.raises(
        WatermarkError,
        match="non-initial watermark keys cannot be empty",
    ):
        Watermark(
            datetime(
                2026,
                7,
                2,
                10,
                0,
                tzinfo=UTC,
            ),
            ("",),
        )


def test_watermark_requires_at_least_one_key() -> None:
    """A compound watermark cannot exist without a business key."""
    with pytest.raises(
        WatermarkError,
        match="must contain at least one key",
    ):
        Watermark(
            datetime(
                2026,
                7,
                2,
                10,
                0,
                tzinfo=UTC,
            ),
            (),
        )
