"""Tests for curated transformation result models."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.transformations.dates import DimDate
from supplyshield.transformations.models import (
    CuratedTransformationResult,
    TransformationLineage,
)
from supplyshield.transformations.order_lines import FactOrderLine

DIGEST = "a" * 64
DATE_KEY = "d" * 64


def summary(
    dataset: str,
    *,
    accepted_records: int,
) -> QualityInputSummary:
    """Create one valid quality-input identity."""
    return QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=f"{dataset}-batch-001",
        accepted_records=accepted_records,
        valid_sha256=DIGEST,
        report_sha256=DIGEST,
    )


def lineage(
    *,
    order_line_records: int = 1,
) -> TransformationLineage:
    """Create valid transformation lineage."""
    return TransformationLineage(
        transformation_id="1" * 24,
        transformation_version=1,
        reconciliation_id="reconciliation-001",
        reconciliation_report_sha256=DIGEST,
        orders=summary(
            "orders",
            accepted_records=1,
        ),
        order_lines=summary(
            "order_lines",
            accepted_records=order_line_records,
        ),
    )


def fact(
    *,
    key: str = "f" * 64,
    date_key: str = DATE_KEY,
) -> FactOrderLine:
    """Create one valid fact row."""
    return FactOrderLine(
        order_line_key=key,
        order_id="ORD-1001",
        order_line_id="LINE-001",
        product_key="p" * 64,
        order_date_key=date_key,
        customer_id="CUS-1001",
        ordered_quantity=1,
        unit_price=Decimal("10.00"),
        gross_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("2.00"),
        net_amount=Decimal("12.00"),
        order_status="confirmed",
    )


def dim_date() -> DimDate:
    """Create one valid date row."""
    return DimDate(
        date_key=DATE_KEY,
        calendar_date=date(2026, 7, 21),
        calendar_year=2026,
        calendar_quarter=3,
        calendar_month=7,
        calendar_month_name="July",
        day_of_month=21,
        iso_week=30,
        iso_weekday=2,
        day_name="Tuesday",
        is_weekend=False,
    )


def test_valid_result_enforces_complete_reconciled_output() -> None:
    """A complete fact and date result is accepted."""
    result = CuratedTransformationResult(
        lineage=lineage(),
        fact_order_lines=(fact(),),
        dim_dates=(dim_date(),),
    )

    assert len(result.fact_order_lines) == 1


def test_fact_count_must_match_accepted_order_lines() -> None:
    """Accepted order lines cannot disappear silently."""
    with pytest.raises(
        ValueError,
        match="count must match",
    ):
        CuratedTransformationResult(
            lineage=lineage(
                order_line_records=2,
            ),
            fact_order_lines=(fact(),),
            dim_dates=(dim_date(),),
        )


def test_duplicate_fact_keys_are_rejected() -> None:
    """The curated fact grain remains unique."""
    with pytest.raises(
        ValueError,
        match="duplicate surrogate keys",
    ):
        CuratedTransformationResult(
            lineage=lineage(
                order_line_records=2,
            ),
            fact_order_lines=(
                fact(),
                replace(
                    fact(),
                    order_line_id="LINE-002",
                ),
            ),
            dim_dates=(dim_date(),),
        )


def test_missing_date_member_is_rejected() -> None:
    """Every fact date key must resolve to dim_date."""
    with pytest.raises(
        ValueError,
        match="missing dim_date",
    ):
        CuratedTransformationResult(
            lineage=lineage(),
            fact_order_lines=(fact(date_key="x" * 64),),
            dim_dates=(dim_date(),),
        )
