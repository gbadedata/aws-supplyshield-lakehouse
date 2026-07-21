"""Cross-dataset reconciliation for trusted quality artifacts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

from supplyshield.reconciliation.models import (
    QualityInputSummary,
    ReconciliationReport,
    ReconciliationResult,
    ReconciliationStatus,
)
from supplyshield.reconciliation.quality_loader import LoadedQualityArtifact

_RECONCILIATION_VERSION = 1

_DUPLICATE_ORDERS_RULE = "reconciliation.orders.duplicate_primary_key"
_DUPLICATE_ORDER_LINES_RULE = "reconciliation.order_lines.duplicate_primary_key"
_ORPHAN_ORDER_LINES_RULE = "reconciliation.order_lines.orphan_parent"


class ReconciliationInputError(RuntimeError):
    """Raised when accepted quality records violate required identity fields."""


def reconcile_quality_artifacts(
    *,
    orders: LoadedQualityArtifact,
    order_lines: LoadedQualityArtifact,
) -> ReconciliationResult:
    """Reconcile trusted orders and order-line quality publications."""
    _verify_dataset_role(
        artifact=orders,
        expected_dataset="orders",
    )
    _verify_dataset_role(
        artifact=order_lines,
        expected_dataset="order_lines",
    )

    order_ids, duplicate_order_count = _collect_order_ids(orders.records)
    duplicate_order_line_count = _count_duplicate_order_lines(order_lines.records)
    orphan_order_lines = _find_orphan_order_lines(
        records=order_lines.records,
        order_ids=order_ids,
    )

    failed_rules: list[str] = []

    if duplicate_order_count:
        failed_rules.append(_DUPLICATE_ORDERS_RULE)

    if duplicate_order_line_count:
        failed_rules.append(_DUPLICATE_ORDER_LINES_RULE)

    if orphan_order_lines:
        failed_rules.append(_ORPHAN_ORDER_LINES_RULE)

    status = (
        ReconciliationStatus.FAILED if failed_rules else ReconciliationStatus.PASSED
    )

    report = ReconciliationReport(
        reconciliation_id=create_reconciliation_id(
            orders=orders.summary,
            order_lines=order_lines.summary,
        ),
        orders=orders.summary,
        order_lines=order_lines.summary,
        orders_record_count=len(orders.records),
        order_lines_record_count=len(order_lines.records),
        orphan_order_line_count=len(orphan_order_lines),
        duplicate_order_count=duplicate_order_count,
        duplicate_order_line_count=(duplicate_order_line_count),
        status=status,
        failed_rules=tuple(failed_rules),
    )

    return ReconciliationResult(
        report=report,
        orphan_order_lines=orphan_order_lines,
    )


def create_reconciliation_id(
    *,
    orders: QualityInputSummary,
    order_lines: QualityInputSummary,
) -> str:
    """Create a deterministic identity from immutable quality inputs."""
    identity = {
        "reconciliation_version": _RECONCILIATION_VERSION,
        "orders": _summary_identity(orders),
        "order_lines": _summary_identity(order_lines),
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
    """Return identity-bearing quality metadata."""
    return {
        "dataset": summary.dataset,
        "contract_name": summary.contract_name,
        "contract_version": summary.contract_version,
        "batch_id": summary.batch_id,
        "accepted_records": summary.accepted_records,
        "valid_sha256": summary.valid_sha256,
        "report_sha256": summary.report_sha256,
    }


def _verify_dataset_role(
    *,
    artifact: LoadedQualityArtifact,
    expected_dataset: str,
) -> None:
    """Ensure parent and child artifacts are not reversed."""
    if artifact.summary.dataset != expected_dataset:
        raise ReconciliationInputError(
            "reconciliation input dataset role is invalid: "
            f"expected {expected_dataset}, "
            f"received {artifact.summary.dataset}"
        )

    if artifact.summary.contract_name != expected_dataset:
        raise ReconciliationInputError(
            "reconciliation input contract role is invalid: "
            f"expected {expected_dataset}, "
            f"received {artifact.summary.contract_name}"
        )


def _collect_order_ids(
    records: Iterable[dict[str, Any]],
) -> tuple[set[str], int]:
    """Collect parent IDs and count duplicate records beyond the first."""
    order_ids: set[str] = set()
    duplicate_count = 0

    for position, record in enumerate(
        records,
        start=1,
    ):
        order_id = _required_string_field(
            record=record,
            field_name="order_id",
            dataset="orders",
            position=position,
        )

        if order_id in order_ids:
            duplicate_count += 1
        else:
            order_ids.add(order_id)

    return order_ids, duplicate_count


def _count_duplicate_order_lines(
    records: Iterable[dict[str, Any]],
) -> int:
    """Count repeated composite primary keys beyond their first record."""
    keys: set[tuple[str, str]] = set()
    duplicate_count = 0

    for position, record in enumerate(
        records,
        start=1,
    ):
        order_id = _required_string_field(
            record=record,
            field_name="order_id",
            dataset="order_lines",
            position=position,
        )
        order_line_id = _required_string_field(
            record=record,
            field_name="order_line_id",
            dataset="order_lines",
            position=position,
        )
        key = (order_id, order_line_id)

        if key in keys:
            duplicate_count += 1
        else:
            keys.add(key)

    return duplicate_count


def _find_orphan_order_lines(
    *,
    records: Iterable[dict[str, Any]],
    order_ids: set[str],
) -> tuple[dict[str, Any], ...]:
    """Retain accepted order lines whose parent order is absent."""
    orphans: list[dict[str, Any]] = []

    for position, record in enumerate(
        records,
        start=1,
    ):
        order_id = _required_string_field(
            record=record,
            field_name="order_id",
            dataset="order_lines",
            position=position,
        )

        if order_id not in order_ids:
            orphans.append(dict(record))

    return tuple(orphans)


def _required_string_field(
    *,
    record: dict[str, Any],
    field_name: str,
    dataset: str,
    position: int,
) -> str:
    """Read one required accepted-record identity field."""
    value = record.get(field_name)

    if not isinstance(value, str) or not value:
        raise ReconciliationInputError(
            f"{dataset} accepted record {position} has invalid {field_name}"
        )

    return value
