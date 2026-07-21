"""End-to-end reconciliation lifecycle across real CLI boundaries."""

from __future__ import annotations

import hashlib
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


def parse_json_output(
    output: str,
) -> dict[str, Any]:
    """Parse one structured CLI result."""
    document: object = json.loads(output.strip())

    assert isinstance(document, dict)

    return document


def parse_json_lines(
    output: str,
) -> dict[str, dict[str, Any]]:
    """Parse one ingestion result per dataset."""
    results: dict[str, dict[str, Any]] = {}

    for line in output.splitlines():
        if not line.strip():
            continue

        document = parse_json_output(line)
        dataset = document["dataset"]

        assert isinstance(dataset, str)
        results[dataset] = document

    return results


def parse_utc_timestamp(value: str) -> datetime:
    """Parse one canonical UTC timestamp."""
    assert value.endswith("Z")

    parsed = datetime.fromisoformat(f"{value[:-1]}+00:00")

    assert parsed.tzinfo is not None

    return parsed.astimezone(UTC)


def format_utc_timestamp(value: datetime) -> str:
    """Format one canonical UTC timestamp."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    """Calculate a file checksum independently."""
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def run_quality(
    *,
    raw_artifact_path: Path,
    output_root: Path,
) -> Path:
    """Run one fresh quality gate and return its artifact path."""
    manifest = json.loads(
        (raw_artifact_path / "manifest.json").read_text(encoding="utf-8")
    )
    end_watermark = manifest["end_watermark"]
    updated_at = end_watermark["updated_at"]

    assert isinstance(updated_at, str)

    observed_at = parse_utc_timestamp(updated_at) + timedelta(minutes=30)

    completed = run_module(
        "supplyshield.quality.cli",
        [
            "--artifact-path",
            str(raw_artifact_path),
            "--contracts-directory",
            str(CONTRACTS_DIRECTORY),
            "--output-root",
            str(output_root),
            "--observed-at",
            format_utc_timestamp(observed_at),
        ],
    )

    assert completed.returncode == 0
    assert completed.stderr == ""

    result = parse_json_output(completed.stdout)

    assert result["status"] == "passed"
    assert result["passed"] is True

    quality_path_value = result["quality_artifact_path"]

    assert isinstance(quality_path_value, str)

    quality_path = Path(quality_path_value)

    assert quality_path.is_dir()

    return quality_path


def copy_quality_artifact(
    *,
    source: Path,
    root: Path,
) -> Path:
    """Copy one quality artifact while preserving its identity path."""
    destination = root / source.parent.name / source.name
    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    shutil.copytree(
        source,
        destination,
    )

    return destination


def add_consistent_orphan(
    quality_path: Path,
) -> dict[str, Any]:
    """Add an orphan while keeping copied quality metadata consistent."""
    valid_path = quality_path / "valid.jsonl"
    report_path = quality_path / "quality-report.json"

    records = [
        json.loads(line)
        for line in valid_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    assert records
    assert all(isinstance(record, dict) for record in records)

    orphan = dict(records[0])
    orphan["order_id"] = "ORD-MISSING"
    orphan["order_line_id"] = "LINE-ORPHAN"
    records.append(orphan)

    valid_content = "".join(
        json.dumps(
            record,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
        for record in records
    )
    valid_path.write_text(
        valid_content,
        encoding="utf-8",
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))

    report["valid_records"] = len(records)
    report["total_records"] = len(records) + report["quarantined_records"]

    valid_metadata = report["artifacts"]["valid_records"]
    valid_metadata["sha256"] = sha256_file(valid_path)

    if "records" in valid_metadata:
        valid_metadata["records"] = len(records)

    report_path.write_text(
        json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    return orphan


@pytest.mark.integration
def test_postgres_quality_to_reconciliation_cli_lifecycle(
    tmp_path: Path,
) -> None:
    """Prove passed, failed-gate and operational exit semantics."""
    extraction = run_module(
        "supplyshield.ingestion.cli",
        [
            "--dataset",
            "all",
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

    extracted = parse_json_lines(extraction.stdout)

    assert set(extracted) == {
        "orders",
        "order_lines",
    }

    raw_paths: dict[str, Path] = {}

    for dataset, result in extracted.items():
        assert result["dataset"] == dataset
        assert result["no_changes"] is False

        row_count = result["row_count"]
        artifact_value = result["artifact_path"]

        assert type(row_count) is int
        assert row_count > 0
        assert isinstance(artifact_value, str)

        artifact_path = Path(artifact_value)

        assert artifact_path.is_dir()

        raw_paths[dataset] = artifact_path

    quality_root = tmp_path / "quality"

    orders_quality_path = run_quality(
        raw_artifact_path=raw_paths["orders"],
        output_root=quality_root,
    )
    order_lines_quality_path = run_quality(
        raw_artifact_path=raw_paths["order_lines"],
        output_root=quality_root,
    )

    passed = run_module(
        "supplyshield.reconciliation.cli",
        [
            "--orders-quality-path",
            str(orders_quality_path),
            "--order-lines-quality-path",
            str(order_lines_quality_path),
            "--output-root",
            str(tmp_path / "reconciliation-passed"),
        ],
    )

    assert passed.returncode == 0
    assert passed.stderr == ""

    passed_result = parse_json_output(passed.stdout)

    assert passed_result["status"] == "passed"
    assert passed_result["passed"] is True
    assert passed_result["promotion_eligible"] is True
    assert passed_result["failed_rules"] == []
    assert passed_result["metrics"]["orphan_order_line_count"] == 0

    passed_artifact_value = passed_result["reconciliation_artifact_path"]

    assert isinstance(
        passed_artifact_value,
        str,
    )
    assert Path(passed_artifact_value).is_dir()

    orphan_quality_path = copy_quality_artifact(
        source=order_lines_quality_path,
        root=tmp_path / "quality-orphan",
    )
    orphan = add_consistent_orphan(orphan_quality_path)

    failed = run_module(
        "supplyshield.reconciliation.cli",
        [
            "--orders-quality-path",
            str(orders_quality_path),
            "--order-lines-quality-path",
            str(orphan_quality_path),
            "--output-root",
            str(tmp_path / "reconciliation-failed"),
        ],
    )

    assert failed.returncode == 2
    assert failed.stderr == ""

    failed_result = parse_json_output(failed.stdout)

    assert failed_result["status"] == "failed"
    assert failed_result["passed"] is False
    assert failed_result["promotion_eligible"] is False
    assert failed_result["failed_rules"] == ["reconciliation.order_lines.orphan_parent"]
    assert failed_result["metrics"]["orphan_order_line_count"] == 1

    orphan_path_value = failed_result["orphan_evidence_path"]

    assert isinstance(orphan_path_value, str)

    orphan_records = [
        json.loads(line)
        for line in Path(orphan_path_value).read_text(encoding="utf-8").splitlines()
    ]

    assert orphan_records == [orphan]

    tampered_quality_path = copy_quality_artifact(
        source=order_lines_quality_path,
        root=tmp_path / "quality-tampered",
    )

    with (tampered_quality_path / "valid.jsonl").open(
        "a",
        encoding="utf-8",
    ) as handle:
        handle.write('{"order_id":"ORD-TAMPERED","order_line_id":"LINE-TAMPERED"}\n')

    errored = run_module(
        "supplyshield.reconciliation.cli",
        [
            "--orders-quality-path",
            str(orders_quality_path),
            "--order-lines-quality-path",
            str(tampered_quality_path),
            "--output-root",
            str(tmp_path / "reconciliation-error"),
        ],
    )

    assert errored.returncode == 1
    assert errored.stdout == ""

    error_result = parse_json_output(errored.stderr)

    assert error_result["status"] == "error"
    assert error_result["error_type"] == ("QualityArtifactVerificationError")
    assert "checksum" in error_result["message"]

    assert not (tmp_path / "reconciliation-error").exists()
