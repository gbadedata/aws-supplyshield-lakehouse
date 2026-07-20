"""End-to-end test for extraction and quality CLI boundaries."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PYTHON = REPOSITORY_ROOT / ".venv" / "bin" / "python"
CONTRACTS_DIRECTORY = REPOSITORY_ROOT / "quality" / "contracts"


def run_module(
    module: str,
    arguments: list[str],
) -> subprocess.CompletedProcess[str]:
    """Run one project CLI through the installed Python environment."""
    return subprocess.run(
        [
            str(PYTHON),
            "-m",
            module,
            *arguments,
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def parse_json_output(output: str) -> dict[str, Any]:
    """Parse one structured CLI result."""
    document: object = json.loads(output.strip())

    assert isinstance(document, dict)

    return document


def parse_utc_timestamp(value: str) -> datetime:
    """Parse the extractor's canonical UTC timestamp."""
    assert value.endswith("Z")

    parsed = datetime.fromisoformat(f"{value[:-1]}+00:00")

    assert parsed.tzinfo is not None

    return parsed.astimezone(UTC)


def format_utc_timestamp(value: datetime) -> str:
    """Format a canonical observation timestamp."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@pytest.mark.integration
def test_extraction_to_quality_cli_lifecycle(
    tmp_path: Path,
) -> None:
    """Prove pass, failed gate and verification-error exit codes."""
    extraction = run_module(
        "supplyshield.ingestion.cli",
        [
            "--dataset",
            "orders",
            "--output-root",
            str(tmp_path / "raw"),
            "--state-file",
            str(tmp_path / "state" / "watermarks.json"),
            "--fetch-size",
            "2",
        ],
    )

    assert extraction.returncode == 0
    assert extraction.stderr == ""

    extraction_result = parse_json_output(extraction.stdout)

    assert extraction_result["dataset"] == "orders"
    extracted_row_count = extraction_result["row_count"]

    assert isinstance(extracted_row_count, int)
    assert not isinstance(extracted_row_count, bool)
    assert extracted_row_count > 0
    assert extraction_result["no_changes"] is False

    artifact_value = extraction_result["artifact_path"]
    batch_id = extraction_result["batch_id"]

    assert isinstance(artifact_value, str)
    assert isinstance(batch_id, str)

    artifact_path = Path(artifact_value)

    assert artifact_path.is_dir()
    assert artifact_path.name == f"batch_id={batch_id}"

    manifest = json.loads((artifact_path / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["row_count"] == extracted_row_count
    assert manifest["batch_id"] == batch_id

    end_watermark = manifest["end_watermark"]
    end_timestamp_value = end_watermark["updated_at"]

    assert isinstance(end_timestamp_value, str)

    end_timestamp = parse_utc_timestamp(end_timestamp_value)

    fresh_observation = end_timestamp + timedelta(minutes=30)

    passed = run_module(
        "supplyshield.quality.cli",
        [
            "--artifact-path",
            str(artifact_path),
            "--contracts-directory",
            str(CONTRACTS_DIRECTORY),
            "--output-root",
            str(tmp_path / "quality-passed"),
            "--observed-at",
            format_utc_timestamp(fresh_observation),
        ],
    )

    assert passed.returncode == 0
    assert passed.stderr == ""

    passed_result = parse_json_output(passed.stdout)

    assert passed_result["status"] == "passed"
    assert passed_result["passed"] is True
    assert passed_result["batch_id"] == batch_id

    quality_path_value = passed_result["quality_artifact_path"]

    assert isinstance(quality_path_value, str)

    quality_path = Path(quality_path_value)

    assert (quality_path / "quality-report.json").is_file()

    stale_observation = end_timestamp + timedelta(minutes=180)

    failed = run_module(
        "supplyshield.quality.cli",
        [
            "--artifact-path",
            str(artifact_path),
            "--contracts-directory",
            str(CONTRACTS_DIRECTORY),
            "--output-root",
            str(tmp_path / "quality-failed"),
            "--observed-at",
            format_utc_timestamp(stale_observation),
        ],
    )

    assert failed.returncode == 2
    assert failed.stderr == ""

    failed_result = parse_json_output(failed.stdout)

    assert failed_result["status"] == "failed"
    assert failed_result["passed"] is False
    assert "quality.freshness_minutes" in (failed_result["failed_rules"])

    tampered_path = tmp_path / "tampered" / artifact_path.name

    tampered_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    shutil.copytree(
        artifact_path,
        tampered_path,
    )

    with (tampered_path / "data.jsonl").open("a", encoding="utf-8") as data_file:
        data_file.write('{"tampered":true}\n')

    errored = run_module(
        "supplyshield.quality.cli",
        [
            "--artifact-path",
            str(tampered_path),
            "--contracts-directory",
            str(CONTRACTS_DIRECTORY),
            "--output-root",
            str(tmp_path / "quality-error"),
            "--observed-at",
            format_utc_timestamp(fresh_observation),
        ],
    )

    assert errored.returncode == 1
    assert errored.stdout == ""

    error_result = parse_json_output(errored.stderr)

    assert error_result["status"] == "error"
    assert error_result["error_type"] == ("RawBatchVerificationError")
    assert "checksum" in error_result["message"]

    assert not (tmp_path / "quality-error").exists()
