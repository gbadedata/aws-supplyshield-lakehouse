"""Tests for the curated transformation command-line interface."""

import json
from pathlib import Path

import pytest

from supplyshield.transformations import cli
from supplyshield.transformations.admission import (
    PromotionNotEligibleError,
    TransformationAdmissionError,
)
from supplyshield.transformations.publisher import (
    CuratedPublication,
    CuratedPublicationError,
)
from supplyshield.transformations.runner import (
    TransformationRunOutcome,
)


def outcome(
    tmp_path: Path,
) -> TransformationRunOutcome:
    """Create one CLI-facing transformation outcome."""
    destination = tmp_path / "transformation_id=111111111111111111111111"
    publication = CuratedPublication(
        destination=destination,
        fact_order_line_path=(destination / "fact_order_line.jsonl"),
        dim_date_path=(destination / "dim_date.jsonl"),
        manifest_path=(destination / "transformation-manifest.json"),
        reused_existing_artifact=False,
    )

    return TransformationRunOutcome(
        transformation_id=("111111111111111111111111"),
        fact_order_line_records=3,
        dim_date_records=2,
        publication=publication,
    )


def arguments(tmp_path: Path) -> list[str]:
    """Return complete CLI arguments."""
    return [
        "--reconciliation-path",
        str(tmp_path / "reconciliation"),
        "--orders-quality-path",
        str(tmp_path / "orders"),
        "--order-lines-quality-path",
        str(tmp_path / "order-lines"),
        "--output-root",
        str(tmp_path / "curated"),
    ]


def test_success_returns_zero_and_structured_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Successful curated publication exits zero."""
    monkeypatch.setattr(
        cli,
        "run_curated_transformation_for_artifacts",
        lambda **_: outcome(tmp_path),
    )

    exit_code = cli.main(arguments(tmp_path))

    captured = capsys.readouterr()
    document = json.loads(captured.out)

    assert exit_code == cli.EXIT_SUCCESS
    assert captured.err == ""
    assert document["status"] == "passed"
    assert document["passed"] is True
    assert document["metrics"] == {
        "dim_date_records": 2,
        "fact_order_line_records": 3,
    }


@pytest.mark.parametrize(
    ("error", "expected_type"),
    [
        (
            PromotionNotEligibleError("reconciliation did not pass"),
            "PromotionNotEligibleError",
        ),
        (
            TransformationAdmissionError("lineage mismatch"),
            "TransformationAdmissionError",
        ),
        (
            CuratedPublicationError("publication conflict"),
            "CuratedPublicationError",
        ),
    ],
)
def test_operational_failure_returns_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    error: RuntimeError,
    expected_type: str,
) -> None:
    """Blocked or unsafe transformation exits operationally."""

    def fail(**_: object) -> TransformationRunOutcome:
        raise error

    monkeypatch.setattr(
        cli,
        "run_curated_transformation_for_artifacts",
        fail,
    )

    exit_code = cli.main(arguments(tmp_path))

    captured = capsys.readouterr()
    document = json.loads(captured.err)

    assert exit_code == cli.EXIT_OPERATIONAL_ERROR
    assert captured.out == ""
    assert document["status"] == "error"
    assert document["error_type"] == expected_type
    assert document["message"] == str(error)


def test_cli_passes_resolved_paths_to_runner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """All required paths reach the runner unchanged."""
    received: dict[str, Path] = {}

    def run(
        **values: Path,
    ) -> TransformationRunOutcome:
        received.update(values)
        return outcome(tmp_path)

    monkeypatch.setattr(
        cli,
        "run_curated_transformation_for_artifacts",
        run,
    )

    exit_code = cli.main(arguments(tmp_path))

    assert exit_code == cli.EXIT_SUCCESS
    assert received == {
        "reconciliation_path": (tmp_path / "reconciliation"),
        "orders_quality_path": tmp_path / "orders",
        "order_lines_quality_path": (tmp_path / "order-lines"),
        "output_root": tmp_path / "curated",
    }
