"""Tests for deterministic JSONL batch validation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from supplyshield.quality.batch_validator import (
    validate_jsonl_batch,
)
from supplyshield.validation.contracts import load_contract
from supplyshield.validation.models import DataContract

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
OBSERVED_AT = datetime(
    2026,
    7,
    1,
    10,
    30,
    tzinfo=UTC,
)


@pytest.fixture
def orders_contract() -> DataContract:
    """Load the executable orders contract."""
    return load_contract(REPOSITORY_ROOT / "quality" / "contracts" / "orders-v1.yaml")


def valid_order(
    order_id: str = "ORD-1001",
    updated_at: str = "2026-07-01T10:00:00Z",
) -> dict[str, object]:
    """Return one valid raw order."""
    return {
        "order_id": order_id,
        "customer_id": "CUS-1001",
        "order_status": "confirmed",
        "order_timestamp": "2026-07-01T09:00:00Z",
        "currency": "GBP",
        "updated_at": updated_at,
    }


def write_jsonl(
    path: Path,
    records: list[object],
) -> None:
    """Write canonical test JSONL."""
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def test_valid_batch_passes(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """A complete, unique and fresh batch passes."""
    data_path = tmp_path / "data.jsonl"
    write_jsonl(
        data_path,
        [
            valid_order("ORD-1001"),
            valid_order("ORD-1002"),
        ],
    )

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-001",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.passed is True
    assert result.report.total_records == 2
    assert result.report.valid_records == 2
    assert result.report.completeness == 1.0
    assert result.report.freshness_minutes == 30.0


def test_corrupt_json_is_quarantined(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """Malformed JSON is retained with a stable reason."""
    data_path = tmp_path / "data.jsonl"
    data_path.write_text(
        json.dumps(valid_order()) + "\n{broken\n",
        encoding="utf-8",
    )

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-002",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.passed is False
    assert result.report.corrupt_records == 1
    assert result.report.quarantined_records == 1
    assert result.quarantined_records[0].issues[0].rule_id == "record.corrupt_json"
    assert "batch.corrupt_records" in (result.report.failed_rules)


def test_non_object_json_is_quarantined(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """JSON arrays are not valid JSONL records."""
    data_path = tmp_path / "data.jsonl"
    write_jsonl(data_path, [["not", "an", "object"]])

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-003",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.quarantined_records == 1
    assert result.quarantined_records[0].issues[0].rule_id == "record.object"


def test_duplicate_primary_key_is_quarantined(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """Only the later duplicate occurrence is quarantined."""
    data_path = tmp_path / "data.jsonl"
    write_jsonl(
        data_path,
        [
            valid_order("ORD-1001"),
            valid_order("ORD-1001"),
        ],
    )

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-004",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.valid_records == 1
    assert result.report.duplicate_records == 1
    assert result.report.duplicate_rate == 0.5
    assert result.quarantined_records[0].issues[0].rule_id == "primary_key.duplicate"
    assert "quality.maximum_duplicate_rate" in (result.report.failed_rules)


def test_invalid_record_is_quarantined(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """Contract-invalid records do not reach valid output."""
    record = valid_order()
    record["currency"] = "gbp"

    data_path = tmp_path / "data.jsonl"
    write_jsonl(data_path, [record])

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-005",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.valid_records == 0
    assert result.report.completeness == 0.0
    assert result.quarantined_records[0].issues[0].rule_id == "string.pattern"
    assert "quality.minimum_completeness" in (result.report.failed_rules)


def test_stale_batch_fails_freshness_gate(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """The newest accepted record drives freshness."""
    data_path = tmp_path / "data.jsonl"
    write_jsonl(
        data_path,
        [valid_order(updated_at="2026-07-01T08:00:00Z")],
    )

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-006",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.freshness_minutes == 150.0
    assert "quality.freshness_minutes" in (result.report.failed_rules)


def test_empty_batch_fails(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """An empty published batch cannot be promoted."""
    data_path = tmp_path / "data.jsonl"
    data_path.write_text("", encoding="utf-8")

    result = validate_jsonl_batch(
        contract=orders_contract,
        batch_id="batch-007",
        data_path=data_path,
        observed_at=OBSERVED_AT,
    )

    assert result.report.total_records == 0
    assert result.report.passed is False
    assert "batch.empty" in result.report.failed_rules


def test_naive_observation_time_is_rejected(
    tmp_path: Path,
    orders_contract: DataContract,
) -> None:
    """Quality observations require an explicit timezone."""
    data_path = tmp_path / "data.jsonl"
    write_jsonl(data_path, [valid_order()])

    with pytest.raises(
        ValueError,
        match="timezone-aware",
    ):
        validate_jsonl_batch(
            contract=orders_contract,
            batch_id="batch-008",
            data_path=data_path,
            observed_at=datetime(2026, 7, 1, 10, 30),
        )
