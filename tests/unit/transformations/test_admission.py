"""Tests for curated transformation admission control."""

import json
import shutil
from pathlib import Path

import pytest

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QualityGateStatus,
)
from supplyshield.quality.publisher import publish_quality_result
from supplyshield.reconciliation.engine import reconcile_quality_artifacts
from supplyshield.reconciliation.publisher import (
    publish_reconciliation_result,
)
from supplyshield.reconciliation.quality_loader import load_quality_artifact
from supplyshield.transformations.admission import (
    PromotionNotEligibleError,
    TransformationAdmissionError,
    load_curated_inputs,
)


def quality_result(
    *,
    dataset: str,
    batch_id: str,
    records: tuple[dict[str, object], ...],
) -> BatchValidationResult:
    """Create one passed quality-validation result."""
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


def publish_quality_inputs(
    root: Path,
    *,
    orphan: bool = False,
    orders_batch_id: str = "orders-batch-001",
) -> tuple[Path, Path]:
    """Publish representative orders and order-lines inputs."""
    orders_records = (
        {"order_id": "ORD-1001"},
        {"order_id": "ORD-1002"},
    )
    order_lines_records = (
        {
            "order_id": ("ORD-MISSING" if orphan else "ORD-1001"),
            "order_line_id": "LINE-001",
            "product_id": "PROD-001",
        },
    )

    orders = publish_quality_result(
        result=quality_result(
            dataset="orders",
            batch_id=orders_batch_id,
            records=orders_records,
        ),
        output_root=root,
    )
    order_lines = publish_quality_result(
        result=quality_result(
            dataset="order_lines",
            batch_id="order-lines-batch-001",
            records=order_lines_records,
        ),
        output_root=root,
    )

    return orders.destination, order_lines.destination


def publish_reconciliation(
    root: Path,
    *,
    orders_path: Path,
    order_lines_path: Path,
) -> Path:
    """Publish reconciliation from actual verified quality inputs."""
    orders = load_quality_artifact(
        artifact_path=orders_path,
        expected_dataset="orders",
    )
    order_lines = load_quality_artifact(
        artifact_path=order_lines_path,
        expected_dataset="order_lines",
    )
    result = reconcile_quality_artifacts(
        orders=orders,
        order_lines=order_lines,
    )
    publication = publish_reconciliation_result(
        result=result,
        output_root=root,
    )

    return publication.destination


def promotable_fixture(
    tmp_path: Path,
) -> tuple[Path, Path, Path]:
    """Create one complete passed promotion chain."""
    orders_path, order_lines_path = publish_quality_inputs(tmp_path / "quality")
    reconciliation_path = publish_reconciliation(
        tmp_path / "reconciliation",
        orders_path=orders_path,
        order_lines_path=order_lines_path,
    )

    return (
        reconciliation_path,
        orders_path,
        order_lines_path,
    )


def test_loads_exact_passed_reconciliation_inputs(
    tmp_path: Path,
) -> None:
    """A verified passed chain is admitted to transformation."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    bundle = load_curated_inputs(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_path,
        order_lines_quality_path=order_lines_path,
    )

    assert bundle.reconciliation_id
    assert len(bundle.reconciliation_report_sha256) == 64
    assert len(bundle.orders.records) == 2
    assert len(bundle.order_lines.records) == 1


def test_failed_reconciliation_is_not_admitted(
    tmp_path: Path,
) -> None:
    """An evidence-bearing orphan gate blocks transformation."""
    orders_path, order_lines_path = publish_quality_inputs(
        tmp_path / "quality",
        orphan=True,
    )
    reconciliation_path = publish_reconciliation(
        tmp_path / "reconciliation",
        orders_path=orders_path,
        order_lines_path=order_lines_path,
    )

    with pytest.raises(
        PromotionNotEligibleError,
        match="does not permit",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )


def test_mismatched_quality_lineage_is_rejected(
    tmp_path: Path,
) -> None:
    """A passed report cannot release a different orders batch."""
    (
        reconciliation_path,
        _,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    replacement_orders, _ = publish_quality_inputs(
        tmp_path / "replacement-quality",
        orders_batch_id="orders-batch-002",
    )

    with pytest.raises(
        TransformationAdmissionError,
        match="does not match reconciliation lineage",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=replacement_orders,
            order_lines_quality_path=order_lines_path,
        )


def test_tampered_quality_input_is_rejected(
    tmp_path: Path,
) -> None:
    """A changed accepted file cannot enter transformation."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    with (order_lines_path / "valid.jsonl").open("ab") as handle:
        handle.write(b'{"order_id":"ORD-TAMPERED","order_line_id":"LINE-999"}\n')

    with pytest.raises(
        TransformationAdmissionError,
        match="quality input is untrusted",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )


def test_tampered_orphan_evidence_is_rejected(
    tmp_path: Path,
) -> None:
    """Reconciliation evidence remains immutable."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    (reconciliation_path / "orphan-order-lines.jsonl").write_text(
        '{"tampered":true}\n',
        encoding="utf-8",
    )

    with pytest.raises(
        TransformationAdmissionError,
        match="orphan evidence checksum",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )


def test_directory_identity_mismatch_is_rejected(
    tmp_path: Path,
) -> None:
    """The reconciliation path must retain its deterministic ID."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    renamed = tmp_path / "reconciliation_id=wrong"
    shutil.copytree(reconciliation_path, renamed)

    with pytest.raises(
        TransformationAdmissionError,
        match="directory does not match",
    ):
        load_curated_inputs(
            reconciliation_path=renamed,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )


def test_inconsistent_passed_metrics_are_rejected(
    tmp_path: Path,
) -> None:
    """A passed label cannot conceal failed-gate metrics."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)

    report_path = reconciliation_path / "reconciliation-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["metrics"]["duplicate_order_count"] = 1
    report_path.write_text(
        json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        TransformationAdmissionError,
        match="failed-gate metrics",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )


def test_unexpected_reconciliation_file_is_rejected(
    tmp_path: Path,
) -> None:
    """Unexpected publication members invalidate admission."""
    (
        reconciliation_path,
        orders_path,
        order_lines_path,
    ) = promotable_fixture(tmp_path)
    (reconciliation_path / "unexpected.txt").write_text(
        "unexpected",
        encoding="utf-8",
    )

    with pytest.raises(
        TransformationAdmissionError,
        match="unexpected",
    ):
        load_curated_inputs(
            reconciliation_path=reconciliation_path,
            orders_quality_path=orders_path,
            order_lines_quality_path=order_lines_path,
        )
