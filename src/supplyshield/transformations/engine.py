"""Orchestrate deterministic order-mart transformation."""

from __future__ import annotations

import hashlib
import json

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.dates import build_dim_dates
from supplyshield.transformations.models import (
    CuratedTransformationResult,
    TransformationLineage,
)
from supplyshield.transformations.order_lines import (
    build_fact_order_lines,
)

_TRANSFORMATION_VERSION = 1


def build_curated_transformation(
    bundle: CuratedInputBundle,
) -> CuratedTransformationResult:
    """Build the complete deterministic curated order-mart result."""
    lineage = TransformationLineage(
        transformation_id=create_transformation_id(bundle),
        transformation_version=_TRANSFORMATION_VERSION,
        reconciliation_id=bundle.reconciliation_id,
        reconciliation_report_sha256=(bundle.reconciliation_report_sha256),
        orders=bundle.orders.summary,
        order_lines=bundle.order_lines.summary,
    )

    return CuratedTransformationResult(
        lineage=lineage,
        fact_order_lines=build_fact_order_lines(bundle),
        dim_dates=build_dim_dates(bundle),
    )


def create_transformation_id(
    bundle: CuratedInputBundle,
) -> str:
    """Create a stable identity from versioned immutable lineage."""
    identity = {
        "transformation_version": _TRANSFORMATION_VERSION,
        "reconciliation_id": bundle.reconciliation_id,
        "reconciliation_report_sha256": (bundle.reconciliation_report_sha256),
        "orders": _summary_identity(bundle.orders.summary),
        "order_lines": _summary_identity(bundle.order_lines.summary),
    }
    encoded = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()[:24]


def _summary_identity(
    summary: QualityInputSummary,
) -> dict[str, object]:
    """Return immutable quality-input identity."""
    return {
        "dataset": summary.dataset,
        "contract_name": summary.contract_name,
        "contract_version": summary.contract_version,
        "batch_id": summary.batch_id,
        "accepted_records": summary.accepted_records,
        "valid_sha256": summary.valid_sha256,
        "report_sha256": summary.report_sha256,
    }
