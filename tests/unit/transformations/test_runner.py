"""Tests for executable curated transformation orchestration."""

from pathlib import Path

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QualityGateStatus,
)
from supplyshield.quality.publisher import (
    publish_quality_result,
)
from supplyshield.reconciliation.runner import (
    run_reconciliation_for_artifacts,
)
from supplyshield.transformations.runner import (
    run_curated_transformation_for_artifacts,
)


def quality_result(
    *,
    dataset: str,
    batch_id: str,
    records: tuple[dict[str, object], ...],
) -> BatchValidationResult:
    """Create one passed quality result."""
    report = BatchValidationReport(
        contract_name=dataset,
        contract_version=1,
        batch_id=batch_id,
        total_records=len(records),
        valid_records=len(records),
        quarantined_records=0,
        corrupt_records=0,
        duplicate_records=0,
        completeness=1.0,
        duplicate_rate=0.0,
        freshness_minutes=10.0,
        status=QualityGateStatus.PASSED,
        failed_rules=(),
    )

    return BatchValidationResult(
        report=report,
        valid_records=records,
        quarantined_records=(),
    )


def input_paths(
    tmp_path: Path,
) -> tuple[Path, Path, Path]:
    """Publish trusted quality inputs and passed reconciliation."""
    orders = publish_quality_result(
        result=quality_result(
            dataset="orders",
            batch_id="orders-batch-001",
            records=(
                {
                    "order_id": "ORD-1001",
                    "customer_id": "CUS-1001",
                    "order_status": "confirmed",
                    "order_timestamp": ("2026-07-21T09:00:00Z"),
                    "currency": "GBP",
                    "updated_at": ("2026-07-21T09:05:00Z"),
                },
            ),
        ),
        output_root=tmp_path / "quality",
    )
    order_lines = publish_quality_result(
        result=quality_result(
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
                    "updated_at": ("2026-07-21T09:05:00Z"),
                },
            ),
        ),
        output_root=tmp_path / "quality",
    )
    reconciliation = run_reconciliation_for_artifacts(
        orders_quality_path=orders.destination,
        order_lines_quality_path=(order_lines.destination),
        output_root=tmp_path / "reconciliation",
    )

    return (
        reconciliation.publication.destination,
        orders.destination,
        order_lines.destination,
    )


def test_runner_publishes_complete_curated_artifact(
    tmp_path: Path,
) -> None:
    """A trusted passed lineage creates both curated tables."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = input_paths(tmp_path)

    outcome = run_curated_transformation_for_artifacts(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=tmp_path / "curated",
    )

    assert outcome.fact_order_line_records == 1
    assert outcome.dim_date_records == 1
    assert outcome.publication.fact_order_line_path.is_file()
    assert outcome.publication.dim_date_path.is_file()
    assert outcome.publication.manifest_path.is_file()


def test_runner_reuses_identical_curated_publication(
    tmp_path: Path,
) -> None:
    """An identical end-to-end rerun safely reuses output."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = input_paths(tmp_path)
    output_root = tmp_path / "curated"

    first = run_curated_transformation_for_artifacts(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=output_root,
    )
    second = run_curated_transformation_for_artifacts(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=output_root,
    )

    assert first.publication.reused_existing_artifact is False
    assert second.publication.reused_existing_artifact is True
    assert second.transformation_id == first.transformation_id


def test_outcome_is_json_serialisable(
    tmp_path: Path,
) -> None:
    """Runner exposes deterministic CLI-facing paths and metrics."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = input_paths(tmp_path)

    outcome = run_curated_transformation_for_artifacts(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
        output_root=tmp_path / "curated",
    )
    document = outcome.to_dict()

    assert document["status"] == "passed"
    assert document["passed"] is True
    assert document["metrics"] == {
        "fact_order_line_records": 1,
        "dim_date_records": 1,
    }
    assert document["transformation_id"] == (outcome.transformation_id)
