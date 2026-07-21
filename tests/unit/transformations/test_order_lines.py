"""Tests for deterministic fact_order_line transformation."""

from pathlib import Path
from typing import Any

import pytest

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.reconciliation.quality_loader import LoadedQualityArtifact
from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.keys import deterministic_surrogate_key
from supplyshield.transformations.order_lines import (
    TransformationDataError,
    build_fact_order_lines,
)

DIGEST = "a" * 64


def artifact(
    *, dataset: str, records: tuple[dict[str, Any], ...]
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
    *,
    orders: tuple[dict[str, Any], ...] | None = None,
    order_lines: tuple[dict[str, Any], ...] | None = None,
) -> CuratedInputBundle:
    """Create representative admitted orders and lines."""
    order_records = (
        orders
        if orders is not None
        else (
            {
                "order_id": "ORD-1001",
                "customer_id": "CUS-1001",
                "order_status": "confirmed",
                "order_timestamp": "2026-07-01T23:30:00Z",
            },
        )
    )
    line_records = (
        order_lines
        if order_lines is not None
        else (
            {
                "order_id": "ORD-1001",
                "order_line_id": "LINE-001",
                "product_id": "PROD-001",
                "ordered_quantity": 3,
                "unit_price": "10.25",
                "discount_amount": "1.25",
                "tax_amount": "2.10",
            },
        )
    )
    return CuratedInputBundle(
        reconciliation_id="reconciliation-001",
        reconciliation_report_sha256=DIGEST,
        orders=artifact(dataset="orders", records=order_records),
        order_lines=artifact(dataset="order_lines", records=line_records),
    )


def test_builds_exact_documented_fact_grain_and_measures() -> None:
    """One accepted line produces one exact fixed-precision fact."""
    facts = build_fact_order_lines(bundle())
    fact = facts[0]
    assert len(facts) == 1
    assert fact.order_id == "ORD-1001"
    assert fact.order_line_id == "LINE-001"
    assert fact.customer_id == "CUS-1001"
    assert fact.ordered_quantity == 3
    assert fact.order_status == "confirmed"
    assert fact.to_dict()["unit_price"] == "10.25"
    assert fact.to_dict()["gross_amount"] == "30.75"
    assert fact.to_dict()["discount_amount"] == "1.25"
    assert fact.to_dict()["tax_amount"] == "2.10"
    assert fact.to_dict()["net_amount"] == "31.60"


def test_surrogate_keys_use_stable_documented_identity() -> None:
    """Fact, product and date keys are deterministic hashes."""
    fact = build_fact_order_lines(bundle())[0]
    assert fact.order_line_key == deterministic_surrogate_key(
        entity_type="order_line",
        source_system="postgresql",
        business_key=("ORD-1001", "LINE-001"),
    )
    assert fact.product_key == deterministic_surrogate_key(
        entity_type="product",
        source_system="postgresql",
        business_key="PROD-001",
    )
    assert fact.order_date_key == deterministic_surrogate_key(
        entity_type="date",
        source_system="calendar",
        business_key="2026-07-01",
    )


def test_business_date_is_derived_after_utc_normalisation() -> None:
    """An offset timestamp derives its date only after UTC conversion."""
    facts = build_fact_order_lines(
        bundle(
            orders=(
                {
                    "order_id": "ORD-1001",
                    "customer_id": "CUS-1001",
                    "order_status": "confirmed",
                    "order_timestamp": "2026-07-02T00:30:00+01:00",
                },
            )
        )
    )
    assert facts[0].order_date_key == deterministic_surrogate_key(
        entity_type="date",
        source_system="calendar",
        business_key="2026-07-01",
    )


def test_output_order_is_independent_of_input_order() -> None:
    """Reruns produce the same ordered curated representation."""
    first_line = {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-002",
        "product_id": "PROD-002",
        "ordered_quantity": 1,
        "unit_price": "5.00",
        "discount_amount": "0.00",
        "tax_amount": "1.00",
    }
    second_line = {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-001",
        "product_id": "PROD-001",
        "ordered_quantity": 1,
        "unit_price": "10.00",
        "discount_amount": "0.00",
        "tax_amount": "2.00",
    }
    forward = build_fact_order_lines(bundle(order_lines=(first_line, second_line)))
    reversed_result = build_fact_order_lines(
        bundle(order_lines=(second_line, first_line))
    )
    assert [fact.to_dict() for fact in forward] == [
        fact.to_dict() for fact in reversed_result
    ]
    assert [fact.order_line_id for fact in forward] == [
        "LINE-001",
        "LINE-002",
    ]


def test_float_money_is_rejected() -> None:
    """Floating-point source values cannot enter curated facts."""
    line = {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-001",
        "product_id": "PROD-001",
        "ordered_quantity": 1,
        "unit_price": 10.25,
        "discount_amount": "0.00",
        "tax_amount": "0.00",
    }
    with pytest.raises(TransformationDataError, match="unit_price"):
        build_fact_order_lines(bundle(order_lines=(line,)))


def test_excessive_decimal_scale_is_rejected() -> None:
    """Transformation does not silently round unexpected source scale."""
    line = {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-001",
        "product_id": "PROD-001",
        "ordered_quantity": 1,
        "unit_price": "10.255",
        "discount_amount": "0.00",
        "tax_amount": "0.00",
    }
    with pytest.raises(TransformationDataError, match="excessive scale"):
        build_fact_order_lines(bundle(order_lines=(line,)))


def test_missing_parent_is_rejected_defensively() -> None:
    """Admission bypass cannot create a parentless curated fact."""
    line = {
        "order_id": "ORD-MISSING",
        "order_line_id": "LINE-001",
        "product_id": "PROD-001",
        "ordered_quantity": 1,
        "unit_price": "10.00",
        "discount_amount": "0.00",
        "tax_amount": "0.00",
    }
    with pytest.raises(TransformationDataError, match="no admitted parent"):
        build_fact_order_lines(bundle(order_lines=(line,)))


def test_duplicate_fact_grain_is_rejected() -> None:
    """Repeated composite business keys cannot create duplicate facts."""
    line = {
        "order_id": "ORD-1001",
        "order_line_id": "LINE-001",
        "product_id": "PROD-001",
        "ordered_quantity": 1,
        "unit_price": "10.00",
        "discount_amount": "0.00",
        "tax_amount": "0.00",
    }
    with pytest.raises(
        TransformationDataError,
        match="duplicate fact_order_line grain",
    ):
        build_fact_order_lines(bundle(order_lines=(line, line)))
