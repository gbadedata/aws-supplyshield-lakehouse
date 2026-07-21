"""Tests for curated transformation orchestration."""

from pathlib import Path
from typing import Any

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.reconciliation.quality_loader import LoadedQualityArtifact
from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.engine import (
    build_curated_transformation,
    create_transformation_id,
)

DIGEST = "a" * 64


def artifact(
    *,
    dataset: str,
    records: tuple[dict[str, Any], ...],
    batch_id: str,
) -> LoadedQualityArtifact:
    """Create an admitted quality artifact."""
    summary = QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=batch_id,
        accepted_records=len(records),
        valid_sha256=DIGEST,
        report_sha256=DIGEST,
    )

    return LoadedQualityArtifact(
        artifact_path=Path(f"/quality/contract={dataset}/batch_id={batch_id}"),
        summary=summary,
        records=records,
    )


def bundle(
    *,
    orders_batch: str = "orders-batch-001",
) -> CuratedInputBundle:
    """Create one complete admitted order input."""
    return CuratedInputBundle(
        reconciliation_id="reconciliation-001",
        reconciliation_report_sha256=DIGEST,
        orders=artifact(
            dataset="orders",
            batch_id=orders_batch,
            records=(
                {
                    "order_id": "ORD-1001",
                    "customer_id": "CUS-1001",
                    "order_status": "confirmed",
                    "order_timestamp": "2026-07-21T09:00:00Z",
                },
            ),
        ),
        order_lines=artifact(
            dataset="order_lines",
            batch_id="order-lines-batch-001",
            records=(
                {
                    "order_id": "ORD-1001",
                    "order_line_id": "LINE-001",
                    "product_id": "PROD-001",
                    "ordered_quantity": 2,
                    "unit_price": "10.00",
                    "discount_amount": "1.00",
                    "tax_amount": "2.00",
                },
            ),
        ),
    )


def test_builds_complete_curated_result() -> None:
    """One admitted chain produces fact and date rows."""
    result = build_curated_transformation(bundle())

    assert len(result.fact_order_lines) == 1
    assert len(result.dim_dates) == 1
    assert result.lineage.transformation_version == 1


def test_transformation_identity_is_stable() -> None:
    """Identical immutable lineage produces the same ID."""
    first = create_transformation_id(bundle())
    second = create_transformation_id(bundle())

    assert first == second
    assert len(first) == 24


def test_upstream_identity_change_changes_transformation_id() -> None:
    """A different quality batch creates a new curated identity."""
    original = create_transformation_id(bundle())
    changed = create_transformation_id(
        bundle(
            orders_batch="orders-batch-002",
        )
    )

    assert changed != original
