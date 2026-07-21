"""Tests for deterministic dim_date transformation."""

from pathlib import Path
from typing import Any

import pytest

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.reconciliation.quality_loader import LoadedQualityArtifact
from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.dates import (
    DateDimensionError,
    build_dim_dates,
)
from supplyshield.transformations.keys import deterministic_surrogate_key

DIGEST = "a" * 64


def artifact(
    *,
    dataset: str,
    records: tuple[dict[str, Any], ...],
) -> LoadedQualityArtifact:
    """Create one already admitted quality input."""
    summary = QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=f"{dataset}-batch-001",
        accepted_records=len(records),
        valid_sha256=DIGEST,
        report_sha256=DIGEST,
    )

    return LoadedQualityArtifact(
        artifact_path=Path(f"/quality/contract={dataset}/batch_id={summary.batch_id}"),
        summary=summary,
        records=records,
    )


def bundle(
    orders: tuple[dict[str, Any], ...],
) -> CuratedInputBundle:
    """Create a representative admitted input bundle."""
    return CuratedInputBundle(
        reconciliation_id="reconciliation-001",
        reconciliation_report_sha256=DIGEST,
        orders=artifact(
            dataset="orders",
            records=orders,
        ),
        order_lines=artifact(
            dataset="order_lines",
            records=(),
        ),
    )


def test_builds_one_row_per_unique_calendar_date() -> None:
    """Repeated order dates collapse to one dimension member."""
    rows = build_dim_dates(
        bundle(
            (
                {"order_timestamp": "2026-07-21T08:00:00Z"},
                {"order_timestamp": "2026-07-21T18:00:00Z"},
                {"order_timestamp": "2026-07-22T01:00:00Z"},
            )
        )
    )

    assert [row.calendar_date.isoformat() for row in rows] == [
        "2026-07-21",
        "2026-07-22",
    ]


def test_date_attributes_are_exact_and_locale_independent() -> None:
    """Calendar attributes match the documented date schema."""
    row = build_dim_dates(bundle(({"order_timestamp": "2026-07-21T08:00:00Z"},)))[0]

    assert row.to_dict() == {
        "date_key": deterministic_surrogate_key(
            entity_type="date",
            source_system="calendar",
            business_key="2026-07-21",
        ),
        "calendar_date": "2026-07-21",
        "calendar_year": 2026,
        "calendar_quarter": 3,
        "calendar_month": 7,
        "calendar_month_name": "July",
        "day_of_month": 21,
        "iso_week": 30,
        "iso_weekday": 2,
        "day_name": "Tuesday",
        "is_weekend": False,
    }


def test_business_date_is_derived_after_utc_normalisation() -> None:
    """Offset source timestamps use the normalised UTC date."""
    row = build_dim_dates(bundle(({"order_timestamp": "2026-07-22T00:30:00+01:00"},)))[
        0
    ]

    assert row.calendar_date.isoformat() == "2026-07-21"


def test_output_is_stably_sorted() -> None:
    """Input order cannot affect curated date ordering."""
    forward = build_dim_dates(
        bundle(
            (
                {"order_timestamp": "2026-07-22T00:00:00Z"},
                {"order_timestamp": "2026-07-21T00:00:00Z"},
            )
        )
    )
    reverse = build_dim_dates(
        bundle(
            (
                {"order_timestamp": "2026-07-21T00:00:00Z"},
                {"order_timestamp": "2026-07-22T00:00:00Z"},
            )
        )
    )

    assert [row.to_dict() for row in forward] == [row.to_dict() for row in reverse]


def test_weekend_flag_uses_iso_weekday() -> None:
    """Saturday and Sunday are classified deterministically."""
    rows = build_dim_dates(
        bundle(
            (
                {"order_timestamp": "2026-07-25T12:00:00Z"},
                {"order_timestamp": "2026-07-26T12:00:00Z"},
                {"order_timestamp": "2026-07-27T12:00:00Z"},
            )
        )
    )

    assert [(row.day_name, row.is_weekend) for row in rows] == [
        ("Saturday", True),
        ("Sunday", True),
        ("Monday", False),
    ]


def test_timezone_naive_timestamp_is_rejected() -> None:
    """Business dates cannot be derived before timezone resolution."""
    with pytest.raises(
        DateDimensionError,
        match="timezone-naive",
    ):
        build_dim_dates(bundle(({"order_timestamp": "2026-07-21T08:00:00"},)))


def test_invalid_timestamp_is_rejected() -> None:
    """Malformed admitted timestamps fail closed."""
    with pytest.raises(
        DateDimensionError,
        match="invalid order_timestamp",
    ):
        build_dim_dates(bundle(({"order_timestamp": "not-a-timestamp"},)))


def test_empty_orders_produce_empty_dimension() -> None:
    """An empty admitted orders input yields no invented dates."""
    assert build_dim_dates(bundle(())) == ()
