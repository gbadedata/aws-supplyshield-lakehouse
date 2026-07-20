"""Integration test for PostgreSQL incremental extraction."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.integration.ingestion.helpers import (
    apply_incremental_mutation,
    assert_no_change_result,
    assert_published_artifact,
    run_extraction,
)


@pytest.mark.integration
def test_postgres_incremental_extraction_lifecycle(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Validate baseline, incremental and idempotent extraction."""
    output_root = tmp_path / "raw"
    state_file = tmp_path / "state" / "watermarks.json"

    baseline = run_extraction(
        output_root,
        state_file,
        capsys,
    )

    assert set(baseline) == {
        "orders",
        "order_lines",
    }

    assert_published_artifact(
        baseline["orders"],
        expected_rows=5,
    )
    assert_published_artifact(
        baseline["order_lines"],
        expected_rows=8,
    )

    baseline_rerun = run_extraction(
        output_root,
        state_file,
        capsys,
    )

    assert_no_change_result(baseline_rerun["orders"])
    assert_no_change_result(baseline_rerun["order_lines"])

    apply_incremental_mutation()

    incremental = run_extraction(
        output_root,
        state_file,
        capsys,
    )

    assert_published_artifact(
        incremental["orders"],
        expected_rows=3,
    )
    assert_published_artifact(
        incremental["order_lines"],
        expected_rows=1,
    )

    apply_incremental_mutation()

    idempotent_rerun = run_extraction(
        output_root,
        state_file,
        capsys,
    )

    assert_no_change_result(idempotent_rerun["orders"])
    assert_no_change_result(idempotent_rerun["order_lines"])

    order_batches = list(
        (output_root / "source=postgresql" / "dataset=orders").glob("batch_id=*")
    )

    order_line_batches = list(
        (output_root / "source=postgresql" / "dataset=order_lines").glob("batch_id=*")
    )

    assert len(order_batches) == 2
    assert len(order_line_batches) == 2

    state = json.loads(state_file.read_text(encoding="utf-8"))

    assert state["datasets"]["orders"] == {
        "updated_at": "2026-07-02T11:00:00Z",
        "keys": ["ORD-1006"],
    }

    assert state["datasets"]["order_lines"] == {
        "updated_at": "2026-07-02T11:00:00Z",
        "keys": ["ORD-1006", "LINE-001"],
    }
