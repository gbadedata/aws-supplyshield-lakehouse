"""End-to-end curated transformation across real CLI boundaries."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PYTHON = REPOSITORY_ROOT / ".venv" / "bin" / "python"


def run_module(
    module: str,
    arguments: list[str],
) -> subprocess.CompletedProcess[str]:
    """Run one project CLI through the installed environment."""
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
    """Parse one structured CLI document."""
    document: object = json.loads(output.strip())

    assert isinstance(document, dict)

    return document


def sha256_bytes(content: bytes) -> str:
    """Calculate an independent content checksum."""
    return hashlib.sha256(content).hexdigest()


def write_quality_artifact(
    root: Path,
    *,
    dataset: str,
    batch_id: str,
    records: list[dict[str, object]],
) -> Path:
    """Write one trusted passed quality publication."""
    content = b"".join(
        (
            json.dumps(
                record,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        for record in records
    )
    artifact = root / f"contract={dataset}" / f"batch_id={batch_id}"
    artifact.mkdir(parents=True)

    (artifact / "valid.jsonl").write_bytes(content)
    (artifact / "quarantine.jsonl").write_bytes(b"")

    report = {
        "contract_name": dataset,
        "contract_version": 1,
        "batch_id": batch_id,
        "total_records": len(records),
        "valid_records": len(records),
        "quarantined_records": 0,
        "status": "passed",
        "failed_rules": [],
        "artifacts": {
            "valid_records": {
                "file": "valid.jsonl",
                "records": len(records),
                "sha256": sha256_bytes(content),
            },
            "quarantine_records": {
                "file": "quarantine.jsonl",
                "records": 0,
                "sha256": sha256_bytes(b""),
            },
        },
    }
    (artifact / "quality-report.json").write_text(
        json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    return artifact


def write_inputs(
    root: Path,
) -> tuple[Path, Path]:
    """Write complete related orders and order-line inputs."""
    orders = write_quality_artifact(
        root,
        dataset="orders",
        batch_id="orders-batch-001",
        records=[
            {
                "order_id": "ORD-1001",
                "customer_id": "CUS-1001",
                "order_status": "confirmed",
                "order_timestamp": "2026-07-21T09:00:00Z",
                "currency": "GBP",
                "updated_at": "2026-07-21T09:05:00Z",
            },
            {
                "order_id": "ORD-1002",
                "customer_id": "CUS-1002",
                "order_status": "fulfilled",
                "order_timestamp": "2026-07-22T10:00:00Z",
                "currency": "GBP",
                "updated_at": "2026-07-22T10:05:00Z",
            },
        ],
    )
    order_lines = write_quality_artifact(
        root,
        dataset="order_lines",
        batch_id="order-lines-batch-001",
        records=[
            {
                "order_id": "ORD-1001",
                "order_line_id": "LINE-001",
                "product_id": "PROD-001",
                "ordered_quantity": 2,
                "unit_price": "10.00",
                "discount_amount": "1.00",
                "tax_amount": "2.00",
                "updated_at": "2026-07-21T09:05:00Z",
            },
            {
                "order_id": "ORD-1002",
                "order_line_id": "LINE-001",
                "product_id": "PROD-002",
                "ordered_quantity": 1,
                "unit_price": "20.00",
                "discount_amount": "0.00",
                "tax_amount": "4.00",
                "updated_at": "2026-07-22T10:05:00Z",
            },
        ],
    )

    return orders, order_lines


def publish_reconciliation(
    *,
    orders: Path,
    order_lines: Path,
    output_root: Path,
) -> Path:
    """Run the real reconciliation CLI and return its artifact."""
    completed = run_module(
        "supplyshield.reconciliation.cli",
        [
            "--orders-quality-path",
            str(orders),
            "--order-lines-quality-path",
            str(order_lines),
            "--output-root",
            str(output_root),
        ],
    )

    assert completed.returncode == 0
    assert completed.stderr == ""

    result = parse_json_output(completed.stdout)
    path_value = result["reconciliation_artifact_path"]

    assert isinstance(path_value, str)

    return Path(path_value)


@pytest.mark.integration
def test_reconciliation_to_curated_cli_lifecycle(
    tmp_path: Path,
) -> None:
    """Prove publication, lineage, exact money and rerun reuse."""
    orders, order_lines = write_inputs(tmp_path / "quality")
    reconciliation = publish_reconciliation(
        orders=orders,
        order_lines=order_lines,
        output_root=tmp_path / "reconciliation",
    )
    arguments = [
        "--reconciliation-path",
        str(reconciliation),
        "--orders-quality-path",
        str(orders),
        "--order-lines-quality-path",
        str(order_lines),
        "--output-root",
        str(tmp_path / "curated"),
    ]

    first = run_module(
        "supplyshield.transformations.cli",
        arguments,
    )

    assert first.returncode == 0
    assert first.stderr == ""

    result = parse_json_output(first.stdout)

    assert result["status"] == "passed"
    assert result["passed"] is True
    assert result["metrics"] == {
        "dim_date_records": 2,
        "fact_order_line_records": 2,
    }
    assert result["reused_existing_artifact"] is False

    fact_path_value = result["fact_order_line_path"]
    date_path_value = result["dim_date_path"]
    manifest_path_value = result["manifest_path"]

    assert isinstance(fact_path_value, str)
    assert isinstance(date_path_value, str)
    assert isinstance(manifest_path_value, str)

    facts = [
        json.loads(line)
        for line in Path(fact_path_value).read_text(encoding="utf-8").splitlines()
    ]
    dates = [
        json.loads(line)
        for line in Path(date_path_value).read_text(encoding="utf-8").splitlines()
    ]
    manifest = json.loads(Path(manifest_path_value).read_text(encoding="utf-8"))

    assert [fact["net_amount"] for fact in facts] == [
        "21.00",
        "24.00",
    ]
    assert [row["calendar_date"] for row in dates] == [
        "2026-07-21",
        "2026-07-22",
    ]
    assert (
        manifest["reconciliation"]["reconciliation_id"]
        == reconciliation.name.split("=", 1)[1]
    )

    second = run_module(
        "supplyshield.transformations.cli",
        arguments,
    )

    assert second.returncode == 0
    assert second.stderr == ""
    second_result = parse_json_output(second.stdout)
    assert second_result["reused_existing_artifact"] is True
    assert second_result["transformation_id"] == result["transformation_id"]


@pytest.mark.integration
def test_failed_reconciliation_cannot_publish_curated_data(
    tmp_path: Path,
) -> None:
    """A non-promotable reconciliation exits one and writes nothing."""
    orders, order_lines = write_inputs(tmp_path / "quality")
    valid_path = order_lines / "valid.jsonl"
    report_path = order_lines / "quality-report.json"

    records = [
        json.loads(line) for line in valid_path.read_text(encoding="utf-8").splitlines()
    ]
    records[0]["order_id"] = "ORD-MISSING"
    content = "".join(
        json.dumps(
            record,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
        for record in records
    )
    valid_path.write_text(
        content,
        encoding="utf-8",
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["artifacts"]["valid_records"]["sha256"] = hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()
    report_path.write_text(
        json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    failed = run_module(
        "supplyshield.reconciliation.cli",
        [
            "--orders-quality-path",
            str(orders),
            "--order-lines-quality-path",
            str(order_lines),
            "--output-root",
            str(tmp_path / "reconciliation"),
        ],
    )

    assert failed.returncode == 2
    failed_result = parse_json_output(failed.stdout)
    reconciliation_value = failed_result["reconciliation_artifact_path"]

    assert isinstance(reconciliation_value, str)

    curated_root = tmp_path / "curated"
    blocked = run_module(
        "supplyshield.transformations.cli",
        [
            "--reconciliation-path",
            reconciliation_value,
            "--orders-quality-path",
            str(orders),
            "--order-lines-quality-path",
            str(order_lines),
            "--output-root",
            str(curated_root),
        ],
    )

    assert blocked.returncode == 1
    assert blocked.stdout == ""

    error = parse_json_output(blocked.stderr)

    assert error["status"] == "error"
    assert error["error_type"] == ("PromotionNotEligibleError")
    assert not curated_root.exists()
