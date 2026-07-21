"""Executable orchestration for curated transformation publication."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from supplyshield.transformations.admission import (
    load_curated_inputs,
)
from supplyshield.transformations.engine import (
    build_curated_transformation,
)
from supplyshield.transformations.publisher import (
    CuratedPublication,
    publish_curated_transformation,
)


@dataclass(frozen=True, slots=True)
class TransformationRunOutcome:
    """Outcome of one admitted curated transformation run."""

    transformation_id: str
    fact_order_line_records: int
    dim_date_records: int
    publication: CuratedPublication

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable publication outcome."""
        return {
            "status": "passed",
            "passed": True,
            "transformation_id": self.transformation_id,
            "metrics": {
                "fact_order_line_records": (self.fact_order_line_records),
                "dim_date_records": self.dim_date_records,
            },
            "curated_artifact_path": str(self.publication.destination),
            "fact_order_line_path": str(self.publication.fact_order_line_path),
            "dim_date_path": str(self.publication.dim_date_path),
            "manifest_path": str(self.publication.manifest_path),
            "reused_existing_artifact": (self.publication.reused_existing_artifact),
        }


def run_curated_transformation_for_artifacts(
    *,
    reconciliation_path: Path,
    orders_quality_path: Path,
    order_lines_quality_path: Path,
    output_root: Path,
) -> TransformationRunOutcome:
    """Admit, transform and atomically publish reconciled inputs."""
    bundle = load_curated_inputs(
        reconciliation_path=reconciliation_path,
        orders_quality_path=orders_quality_path,
        order_lines_quality_path=order_lines_quality_path,
    )
    result = build_curated_transformation(bundle)
    publication = publish_curated_transformation(
        result=result,
        output_root=output_root,
    )

    return TransformationRunOutcome(
        transformation_id=(result.lineage.transformation_id),
        fact_order_line_records=len(result.fact_order_lines),
        dim_date_records=len(result.dim_dates),
        publication=publication,
    )
