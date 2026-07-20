"""Tests for the raw-quality command-line boundary."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from supplyshield.quality import cli
from supplyshield.quality.publisher import (
    QualityPublicationError,
)
from supplyshield.quality.runner import (
    QualityRunOutcome,
    RawBatchVerificationError,
)


def test_parse_observed_at_normalises_utc() -> None:
    """Canonical Z timestamps become UTC datetimes."""
    parsed = cli._parse_observed_at("2026-07-01T10:30:00Z")

    assert parsed == datetime(
        2026,
        7,
        1,
        10,
        30,
        tzinfo=UTC,
    )


def test_parse_observed_at_rejects_naive_time() -> None:
    """Observation times require an explicit timezone."""
    with pytest.raises(
        argparse.ArgumentTypeError,
        match="include a timezone",
    ):
        cli._parse_observed_at("2026-07-01T10:30:00")


def test_passed_quality_gate_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A passed gate permits downstream promotion."""

    def fake_runner(**_: object) -> QualityRunOutcome:
        return QualityRunOutcome(
            dataset="orders",
            batch_id="batch-001",
            skipped=False,
            passed=True,
            publication=None,
            failed_rules=(),
        )

    monkeypatch.setattr(
        cli,
        "run_quality_for_artifact",
        fake_runner,
    )

    exit_code = cli.main(
        [
            "--artifact-path",
            str(tmp_path / "batch_id=batch-001"),
            "--contracts-directory",
            str(tmp_path / "contracts"),
            "--output-root",
            str(tmp_path / "quality"),
            "--observed-at",
            "2026-07-01T10:30:00Z",
        ]
    )

    captured = capsys.readouterr()
    document = json.loads(captured.out)

    assert exit_code == cli.EXIT_SUCCESS
    assert captured.err == ""
    assert document["status"] == "passed"
    assert document["passed"] is True
    assert document["dataset"] == "orders"


def test_failed_quality_gate_returns_two(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A published failed gate blocks promotion."""

    def fake_runner(**_: object) -> QualityRunOutcome:
        return QualityRunOutcome(
            dataset="orders",
            batch_id="batch-002",
            skipped=False,
            passed=False,
            publication=None,
            failed_rules=("quality.minimum_completeness",),
        )

    monkeypatch.setattr(
        cli,
        "run_quality_for_artifact",
        fake_runner,
    )

    exit_code = cli.main(
        [
            "--artifact-path",
            str(tmp_path / "batch_id=batch-002"),
            "--observed-at",
            "2026-07-01T10:30:00+00:00",
        ]
    )

    captured = capsys.readouterr()
    document = json.loads(captured.out)

    assert exit_code == cli.EXIT_QUALITY_FAILED
    assert captured.err == ""
    assert document["status"] == "failed"
    assert document["passed"] is False
    assert document["failed_rules"] == ["quality.minimum_completeness"]


def test_untrusted_raw_batch_returns_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Verification failures are operational errors."""

    def fake_runner(**_: object) -> QualityRunOutcome:
        raise RawBatchVerificationError("raw data checksum does not match manifest")

    monkeypatch.setattr(
        cli,
        "run_quality_for_artifact",
        fake_runner,
    )

    exit_code = cli.main(
        [
            "--artifact-path",
            str(tmp_path / "batch_id=batch-003"),
        ]
    )

    captured = capsys.readouterr()
    document = json.loads(captured.err)

    assert exit_code == cli.EXIT_OPERATIONAL_ERROR
    assert captured.out == ""
    assert document["status"] == "error"
    assert document["error_type"] == ("RawBatchVerificationError")
    assert "checksum" in document["message"]


def test_publication_failure_returns_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Publication conflicts block the pipeline."""

    def fake_runner(**_: object) -> QualityRunOutcome:
        raise QualityPublicationError("existing quality artifact conflicts")

    monkeypatch.setattr(
        cli,
        "run_quality_for_artifact",
        fake_runner,
    )

    exit_code = cli.main(
        [
            "--artifact-path",
            str(tmp_path / "batch_id=batch-004"),
        ]
    )

    captured = capsys.readouterr()
    document = json.loads(captured.err)

    assert exit_code == cli.EXIT_OPERATIONAL_ERROR
    assert captured.out == ""
    assert document["status"] == "error"
    assert document["error_type"] == ("QualityPublicationError")
    assert "conflicts" in document["message"]
