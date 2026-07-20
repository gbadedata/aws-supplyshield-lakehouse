"""Helpers for PostgreSQL extraction integration tests."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from supplyshield.ingestion.cli import main

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def parse_cli_output(
    output: str,
) -> dict[str, dict[str, Any]]:
    """Parse one JSON result per extracted dataset."""
    results: dict[str, dict[str, Any]] = {}

    for line in output.splitlines():
        if not line.strip():
            continue

        document = json.loads(line)
        dataset = document["dataset"]

        assert isinstance(dataset, str)
        results[dataset] = document

    return results


def run_extraction(
    output_root: Path,
    state_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> dict[str, dict[str, Any]]:
    """Run all PostgreSQL extracts and capture structured output."""
    exit_code = main(
        [
            "--dataset",
            "all",
            "--output-root",
            str(output_root),
            "--state-file",
            str(state_file),
            "--fetch-size",
            "2",
        ]
    )

    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""

    return parse_cli_output(captured.out)


def apply_incremental_mutation() -> None:
    """Apply deterministic changes to the PostgreSQL source."""
    subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "orders-db",
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "supplyshield",
            "-d",
            "supplyshield_orders",
            "-f",
            ("/workspace/source-db/mutations/001_incremental_changes.sql"),
        ],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )


def sha256_file(path: Path) -> str:
    """Calculate a file checksum independently."""
    hasher = hashlib.sha256()

    with path.open("rb") as source_file:
        for chunk in iter(
            lambda: source_file.read(1024 * 1024),
            b"",
        ):
            hasher.update(chunk)

    return hasher.hexdigest()


def assert_published_artifact(
    result: dict[str, Any],
    expected_rows: int,
) -> None:
    """Validate a successfully published immutable raw batch."""
    assert result["row_count"] == expected_rows
    assert result["no_changes"] is False
    assert result["reused_existing_artifact"] is False

    artifact_value = result["artifact_path"]
    batch_id = result["batch_id"]

    assert isinstance(artifact_value, str)
    assert isinstance(batch_id, str)

    artifact_path = Path(artifact_value)
    manifest_path = artifact_path / "manifest.json"
    data_path = artifact_path / "data.jsonl"

    assert artifact_path.is_dir()
    assert manifest_path.is_file()
    assert data_path.is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    data_lines = data_path.read_text(encoding="utf-8").splitlines()

    assert manifest["batch_id"] == batch_id
    assert manifest["row_count"] == expected_rows
    assert len(data_lines) == expected_rows
    assert manifest["data_sha256"] == sha256_file(data_path)


def assert_no_change_result(
    result: dict[str, Any],
) -> None:
    """Validate an incremental run with no new source changes."""
    assert result["row_count"] == 0
    assert result["no_changes"] is True
    assert result["batch_id"] is None
    assert result["artifact_path"] is None
    assert result["reused_existing_artifact"] is False
    assert result["start_watermark"] == result["end_watermark"]
