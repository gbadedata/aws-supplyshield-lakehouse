"""Orchestration for reconciliation and promotion control."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from supplyshield.reconciliation.engine import (
    reconcile_quality_artifacts,
)
from supplyshield.reconciliation.publisher import (
    ReconciliationPublication,
    publish_reconciliation_result,
)
from supplyshield.reconciliation.quality_loader import (
    load_quality_artifact,
)


@dataclass(frozen=True, slots=True)
class ReconciliationRunOutcome:
    """Outcome of one cross-dataset reconciliation run."""

    reconciliation_id: str
    passed: bool
    failed_rules: tuple[str, ...]
    orders_record_count: int
    order_lines_record_count: int
    orphan_order_line_count: int
    duplicate_order_count: int
    duplicate_order_line_count: int
    publication: ReconciliationPublication

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable promotion decision."""
        return {
            "status": ("passed" if self.passed else "failed"),
            "reconciliation_id": self.reconciliation_id,
            "passed": self.passed,
            "promotion_eligible": self.passed,
            "failed_rules": list(self.failed_rules),
            "metrics": {
                "orders_record_count": (self.orders_record_count),
                "order_lines_record_count": (self.order_lines_record_count),
                "orphan_order_line_count": (self.orphan_order_line_count),
                "duplicate_order_count": (self.duplicate_order_count),
                "duplicate_order_line_count": (self.duplicate_order_line_count),
            },
            "reconciliation_artifact_path": str(self.publication.destination),
            "report_path": str(self.publication.report_path),
            "orphan_evidence_path": str(self.publication.orphan_path),
            "reused_existing_artifact": (self.publication.reused_existing_artifact),
        }


def run_reconciliation_for_artifacts(
    *,
    orders_quality_path: Path,
    order_lines_quality_path: Path,
    output_root: Path,
) -> ReconciliationRunOutcome:
    """Verify, reconcile and publish two quality artifacts."""
    orders = load_quality_artifact(
        artifact_path=orders_quality_path,
        expected_dataset="orders",
    )
    order_lines = load_quality_artifact(
        artifact_path=order_lines_quality_path,
        expected_dataset="order_lines",
    )

    result = reconcile_quality_artifacts(
        orders=orders,
        order_lines=order_lines,
    )
    publication = publish_reconciliation_result(
        result=result,
        output_root=output_root,
    )
    report = result.report

    return ReconciliationRunOutcome(
        reconciliation_id=report.reconciliation_id,
        passed=report.passed,
        failed_rules=report.failed_rules,
        orders_record_count=report.orders_record_count,
        order_lines_record_count=(report.order_lines_record_count),
        orphan_order_line_count=(report.orphan_order_line_count),
        duplicate_order_count=(report.duplicate_order_count),
        duplicate_order_line_count=(report.duplicate_order_line_count),
        publication=publication,
    )
