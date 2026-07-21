"""Tests for the reconciliation command-line interface."""

import json
from pathlib import Path

import pytest

from supplyshield.reconciliation import cli
from supplyshield.reconciliation.publisher import (
    ReconciliationPublication,
    ReconciliationPublicationError,
)
from supplyshield.reconciliation.quality_loader import (
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
)
from supplyshield.reconciliation.runner import (
    ReconciliationRunOutcome,
)


def outcome(
    tmp_path: Path,
    *,
    passed: bool,
) -> ReconciliationRunOutcome:
    """Create one CLI-facing reconciliation outcome."""
    destination = tmp_path / "reconciliation_id=reconciliation-001"
    publication = ReconciliationPublication(
        destination=destination,
        report_path=(destination / "reconciliation-report.json"),
        orphan_path=(destination / "orphan-order-lines.jsonl"),
        reused_existing_artifact=False,
    )

    return ReconciliationRunOutcome(
        reconciliation_id="reconciliation-001",
        passed=passed,
        failed_rules=(() if passed else ("reconciliation.order_lines.orphan_parent",)),
        orders_record_count=2,
        order_lines_record_count=3,
        orphan_order_line_count=(0 if passed else 1),
        duplicate_order_count=0,
        duplicate_order_line_count=0,
        publication=publication,
    )


def arguments(tmp_path: Path) -> list[str]:
    """Return complete CLI arguments."""
    return [
        "--orders-quality-path",
        str(tmp_path / "orders"),
        "--order-lines-quality-path",
        str(tmp_path / "order-lines"),
        "--output-root",
        str(tmp_path / "output"),
    ]


def test_passed_reconciliation_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A promotable report exits successfully."""
    monkeypatch.setattr(
        cli,
        "run_reconciliation_for_artifacts",
        lambda **_: outcome(
            tmp_path,
            passed=True,
        ),
    )

    exit_code = cli.main(arguments(tmp_path))

    captured = capsys.readouterr()
    document = json.loads(captured.out)

    assert exit_code == cli.EXIT_SUCCESS
    assert captured.err == ""
    assert document["status"] == "passed"
    assert document["passed"] is True
    assert document["promotion_eligible"] is True
    assert document["reconciliation_id"] == ("reconciliation-001")


def test_failed_reconciliation_returns_two(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A published failed gate blocks promotion with exit two."""
    monkeypatch.setattr(
        cli,
        "run_reconciliation_for_artifacts",
        lambda **_: outcome(
            tmp_path,
            passed=False,
        ),
    )

    exit_code = cli.main(arguments(tmp_path))

    captured = capsys.readouterr()
    document = json.loads(captured.out)

    assert exit_code == cli.EXIT_RECONCILIATION_FAILED
    assert captured.err == ""
    assert document["status"] == "failed"
    assert document["passed"] is False
    assert document["promotion_eligible"] is False
    assert document["failed_rules"] == ["reconciliation.order_lines.orphan_parent"]


@pytest.mark.parametrize(
    ("error", "expected_type"),
    [
        (
            QualityArtifactVerificationError("checksum mismatch"),
            "QualityArtifactVerificationError",
        ),
        (
            QualityInputNotPassedError("orders did not pass"),
            "QualityInputNotPassedError",
        ),
        (
            ReconciliationPublicationError("publication conflict"),
            "ReconciliationPublicationError",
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
    """Untrusted or unpublished work exits operationally."""

    def fail(**_: object) -> ReconciliationRunOutcome:
        raise error

    monkeypatch.setattr(
        cli,
        "run_reconciliation_for_artifacts",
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
    """All required artifact paths reach the runner unchanged."""
    received: dict[str, Path] = {}

    def run(
        **values: Path,
    ) -> ReconciliationRunOutcome:
        received.update(values)
        return outcome(
            tmp_path,
            passed=True,
        )

    monkeypatch.setattr(
        cli,
        "run_reconciliation_for_artifacts",
        run,
    )

    exit_code = cli.main(arguments(tmp_path))

    assert exit_code == cli.EXIT_SUCCESS
    assert received == {
        "orders_quality_path": (tmp_path / "orders"),
        "order_lines_quality_path": (tmp_path / "order-lines"),
        "output_root": tmp_path / "output",
    }
