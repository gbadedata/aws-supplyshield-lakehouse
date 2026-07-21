"""Tests for cross-dataset reconciliation logic."""

from pathlib import Path

import pytest

from supplyshield.reconciliation.engine import (
    ReconciliationInputError,
    create_reconciliation_id,
    reconcile_quality_artifacts,
)
from supplyshield.reconciliation.models import (
    QualityInputSummary,
    ReconciliationStatus,
)
from supplyshield.reconciliation.quality_loader import (
    LoadedQualityArtifact,
)

ORDERS_VALID_SHA = "a" * 64
ORDERS_REPORT_SHA = "b" * 64
LINES_VALID_SHA = "c" * 64
LINES_REPORT_SHA = "d" * 64


def quality_artifact(
    *,
    dataset: str,
    records: tuple[dict[str, object], ...],
    valid_sha256: str,
    report_sha256: str,
    batch_id: str | None = None,
    contract_name: str | None = None,
) -> LoadedQualityArtifact:
    """Create one already verified quality artifact."""
    summary = QualityInputSummary(
        dataset=dataset,
        contract_name=(dataset if contract_name is None else contract_name),
        contract_version=1,
        batch_id=(f"{dataset}-batch-001" if batch_id is None else batch_id),
        accepted_records=len(records),
        valid_sha256=valid_sha256,
        report_sha256=report_sha256,
    )

    return LoadedQualityArtifact(
        artifact_path=Path(
            f"/quality/contract={summary.contract_name}/batch_id={summary.batch_id}"
        ),
        summary=summary,
        records=records,
    )


def orders_artifact(
    records: tuple[dict[str, object], ...] | None = None,
) -> LoadedQualityArtifact:
    """Create trusted accepted orders."""
    values = (
        records
        if records is not None
        else (
            {"order_id": "ORD-1001"},
            {"order_id": "ORD-1002"},
        )
    )

    return quality_artifact(
        dataset="orders",
        records=values,
        valid_sha256=ORDERS_VALID_SHA,
        report_sha256=ORDERS_REPORT_SHA,
    )


def order_lines_artifact(
    records: tuple[dict[str, object], ...] | None = None,
) -> LoadedQualityArtifact:
    """Create trusted accepted order lines."""
    values = (
        records
        if records is not None
        else (
            {
                "order_id": "ORD-1001",
                "order_line_id": "LINE-001",
            },
            {
                "order_id": "ORD-1001",
                "order_line_id": "LINE-002",
            },
            {
                "order_id": "ORD-1002",
                "order_line_id": "LINE-001",
            },
        )
    )

    return quality_artifact(
        dataset="order_lines",
        records=values,
        valid_sha256=LINES_VALID_SHA,
        report_sha256=LINES_REPORT_SHA,
    )


def test_consistent_inputs_pass_reconciliation() -> None:
    """Accepted children with present parents are promotable."""
    result = reconcile_quality_artifacts(
        orders=orders_artifact(),
        order_lines=order_lines_artifact(),
    )

    assert result.report.status is ReconciliationStatus.PASSED
    assert result.report.passed is True
    assert result.report.failed_rules == ()
    assert result.report.orders_record_count == 2
    assert result.report.order_lines_record_count == 3
    assert result.report.orphan_order_line_count == 0
    assert result.report.duplicate_order_count == 0
    assert result.report.duplicate_order_line_count == 0
    assert result.orphan_order_lines == ()


def test_orphan_order_line_fails_gate_and_is_retained() -> None:
    """A missing parent blocks downstream promotion."""
    orphan = {
        "order_id": "ORD-MISSING",
        "order_line_id": "LINE-999",
        "product_id": "PROD-001",
    }

    result = reconcile_quality_artifacts(
        orders=orders_artifact(),
        order_lines=order_lines_artifact(
            records=(orphan,),
        ),
    )

    assert result.report.status is ReconciliationStatus.FAILED
    assert result.report.failed_rules == ("reconciliation.order_lines.orphan_parent",)
    assert result.report.orphan_order_line_count == 1
    assert result.orphan_order_lines == (orphan,)


def test_duplicate_primary_keys_fail_in_stable_rule_order() -> None:
    """Duplicate records are counted beyond their first occurrence."""
    result = reconcile_quality_artifacts(
        orders=orders_artifact(
            records=(
                {"order_id": "ORD-1001"},
                {"order_id": "ORD-1001"},
            ),
        ),
        order_lines=order_lines_artifact(
            records=(
                {
                    "order_id": "ORD-1001",
                    "order_line_id": "LINE-001",
                },
                {
                    "order_id": "ORD-1001",
                    "order_line_id": "LINE-001",
                },
            ),
        ),
    )

    assert result.report.failed_rules == (
        "reconciliation.orders.duplicate_primary_key",
        "reconciliation.order_lines.duplicate_primary_key",
    )
    assert result.report.duplicate_order_count == 1
    assert result.report.duplicate_order_line_count == 1


def test_duplicate_orphan_lines_report_both_failures() -> None:
    """The engine reports independent key and parent failures."""
    duplicate_orphan = {
        "order_id": "ORD-MISSING",
        "order_line_id": "LINE-001",
    }

    result = reconcile_quality_artifacts(
        orders=orders_artifact(),
        order_lines=order_lines_artifact(
            records=(
                duplicate_orphan,
                duplicate_orphan,
            ),
        ),
    )

    assert result.report.failed_rules == (
        "reconciliation.order_lines.duplicate_primary_key",
        "reconciliation.order_lines.orphan_parent",
    )
    assert result.report.duplicate_order_line_count == 1
    assert result.report.orphan_order_line_count == 2


def test_reconciliation_id_is_deterministic() -> None:
    """The same immutable quality identities produce the same ID."""
    orders = orders_artifact().summary
    lines = order_lines_artifact().summary

    first = create_reconciliation_id(
        orders=orders,
        order_lines=lines,
    )
    second = create_reconciliation_id(
        orders=orders,
        order_lines=lines,
    )

    assert first == second
    assert len(first) == 24


def test_reconciliation_id_changes_with_input_digest() -> None:
    """A changed accepted artifact produces a new identity."""
    orders = orders_artifact().summary
    lines = order_lines_artifact().summary
    changed_lines = QualityInputSummary(
        dataset=lines.dataset,
        contract_name=lines.contract_name,
        contract_version=lines.contract_version,
        batch_id=lines.batch_id,
        accepted_records=lines.accepted_records,
        valid_sha256="e" * 64,
        report_sha256=lines.report_sha256,
    )

    original = create_reconciliation_id(
        orders=orders,
        order_lines=lines,
    )
    changed = create_reconciliation_id(
        orders=orders,
        order_lines=changed_lines,
    )

    assert changed != original


@pytest.mark.parametrize(
    ("artifact_name", "records", "expected_message"),
    [
        (
            "orders",
            ({"order_id": ""},),
            "orders accepted record 1 has invalid order_id",
        ),
        (
            "order_lines",
            (
                {
                    "order_id": "ORD-1001",
                    "order_line_id": None,
                },
            ),
            ("order_lines accepted record 1 has invalid order_line_id"),
        ),
    ],
)
def test_invalid_accepted_identity_field_is_operational_error(
    artifact_name: str,
    records: tuple[dict[str, object], ...],
    expected_message: str,
) -> None:
    """Contract-invalid accepted records are not ordinary gate failures."""
    orders = (
        orders_artifact(records=records)
        if artifact_name == "orders"
        else orders_artifact()
    )
    lines = (
        order_lines_artifact(records=records)
        if artifact_name == "order_lines"
        else order_lines_artifact()
    )

    with pytest.raises(
        ReconciliationInputError,
        match=expected_message,
    ):
        reconcile_quality_artifacts(
            orders=orders,
            order_lines=lines,
        )


def test_reversed_dataset_role_is_rejected() -> None:
    """Orders and order-line artifacts cannot be reversed."""
    wrong_orders = quality_artifact(
        dataset="order_lines",
        records=(
            {
                "order_id": "ORD-1001",
                "order_line_id": "LINE-001",
            },
        ),
        valid_sha256=LINES_VALID_SHA,
        report_sha256=LINES_REPORT_SHA,
    )

    with pytest.raises(
        ReconciliationInputError,
        match="expected orders",
    ):
        reconcile_quality_artifacts(
            orders=wrong_orders,
            order_lines=order_lines_artifact(),
        )
