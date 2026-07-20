"""Batch-level validation for immutable raw JSONL artifacts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QualityGateStatus,
    QuarantinedRecord,
    ValidationIssue,
)
from supplyshield.quality.record_validator import validate_record
from supplyshield.validation.models import DataContract


def validate_jsonl_batch(
    *,
    contract: DataContract,
    batch_id: str,
    data_path: Path,
    observed_at: datetime,
) -> BatchValidationResult:
    """Validate one immutable JSONL batch against its contract."""
    if observed_at.tzinfo is None:
        raise ValueError("observed_at must be timezone-aware")

    valid_records: list[dict[str, Any]] = []
    quarantined_records: list[QuarantinedRecord] = []
    seen_primary_keys: set[tuple[object, ...]] = set()
    valid_timestamps: list[datetime] = []

    corrupt_records = 0
    duplicate_records = 0

    with data_path.open("r", encoding="utf-8") as data_file:
        for line_number, source_line in enumerate(
            data_file,
            start=1,
        ):
            raw_line = source_line.rstrip("\n")

            try:
                document: object = json.loads(raw_line)
            except json.JSONDecodeError as error:
                corrupt_records += 1
                quarantined_records.append(
                    QuarantinedRecord(
                        line_number=line_number,
                        raw_line=raw_line,
                        record=None,
                        issues=(
                            ValidationIssue(
                                rule_id="record.corrupt_json",
                                field=None,
                                message=(f"record is not valid JSON: {error.msg}"),
                            ),
                        ),
                    )
                )
                continue

            if not isinstance(document, dict):
                quarantined_records.append(
                    QuarantinedRecord(
                        line_number=line_number,
                        raw_line=raw_line,
                        record=None,
                        issues=(
                            ValidationIssue(
                                rule_id="record.object",
                                field=None,
                                message=(
                                    "each JSONL line must contain one JSON object"
                                ),
                            ),
                        ),
                    )
                )
                continue

            record = cast(dict[str, Any], document)
            record_result = validate_record(
                contract,
                record,
            )

            if not record_result.is_valid:
                quarantined_records.append(
                    QuarantinedRecord(
                        line_number=line_number,
                        raw_line=raw_line,
                        record=record,
                        issues=record_result.issues,
                    )
                )
                continue

            primary_key = tuple(
                record[field_name] for field_name in contract.primary_key
            )

            if primary_key in seen_primary_keys:
                duplicate_records += 1
                quarantined_records.append(
                    QuarantinedRecord(
                        line_number=line_number,
                        raw_line=raw_line,
                        record=record,
                        issues=(
                            ValidationIssue(
                                rule_id="primary_key.duplicate",
                                field=None,
                                message=(
                                    f"record duplicates primary key {primary_key!r}"
                                ),
                            ),
                        ),
                    )
                )
                continue

            seen_primary_keys.add(primary_key)
            valid_records.append(record)

            watermark_column = contract.source.watermark_column
            if watermark_column is not None:
                watermark_value = record.get(watermark_column)
                parsed_timestamp = _parse_utc_timestamp(watermark_value)

                if parsed_timestamp is not None:
                    valid_timestamps.append(parsed_timestamp)

    return _build_result(
        contract=contract,
        batch_id=batch_id,
        observed_at=observed_at,
        valid_records=valid_records,
        quarantined_records=quarantined_records,
        corrupt_records=corrupt_records,
        duplicate_records=duplicate_records,
        valid_timestamps=valid_timestamps,
    )


def _build_result(
    *,
    contract: DataContract,
    batch_id: str,
    observed_at: datetime,
    valid_records: list[dict[str, Any]],
    quarantined_records: list[QuarantinedRecord],
    corrupt_records: int,
    duplicate_records: int,
    valid_timestamps: list[datetime],
) -> BatchValidationResult:
    """Calculate deterministic batch metrics and gate status."""
    total_records = len(valid_records) + len(quarantined_records)

    completeness = len(valid_records) / total_records if total_records else 0.0

    duplicate_rate = duplicate_records / total_records if total_records else 0.0

    freshness_minutes = _calculate_freshness_minutes(
        observed_at=observed_at,
        timestamps=valid_timestamps,
    )

    failed_rules: list[str] = []

    if total_records == 0:
        failed_rules.append("batch.empty")

    if corrupt_records:
        failed_rules.append("batch.corrupt_records")

    if completeness < contract.quality_rules.minimum_completeness:
        failed_rules.append("quality.minimum_completeness")

    if duplicate_rate > contract.quality_rules.maximum_duplicate_rate:
        failed_rules.append("quality.maximum_duplicate_rate")

    if contract.source.watermark_column is not None:
        if freshness_minutes is None:
            failed_rules.append("quality.freshness_unavailable")
        elif freshness_minutes > contract.quality_rules.freshness_minutes:
            failed_rules.append("quality.freshness_minutes")

    unique_failed_rules = tuple(sorted(set(failed_rules)))

    status = (
        QualityGateStatus.FAILED if unique_failed_rules else QualityGateStatus.PASSED
    )

    report = BatchValidationReport(
        contract_name=contract.contract.name,
        contract_version=contract.contract.version,
        batch_id=batch_id,
        total_records=total_records,
        valid_records=len(valid_records),
        quarantined_records=len(quarantined_records),
        corrupt_records=corrupt_records,
        duplicate_records=duplicate_records,
        completeness=completeness,
        duplicate_rate=duplicate_rate,
        freshness_minutes=freshness_minutes,
        status=status,
        failed_rules=unique_failed_rules,
    )

    return BatchValidationResult(
        report=report,
        valid_records=tuple(valid_records),
        quarantined_records=tuple(quarantined_records),
    )


def _parse_utc_timestamp(
    value: object,
) -> datetime | None:
    """Parse the canonical raw UTC timestamp representation."""
    if not isinstance(value, str):
        return None

    if not value.endswith("Z"):
        return None

    try:
        return datetime.fromisoformat(f"{value[:-1]}+00:00")
    except ValueError:
        return None


def _calculate_freshness_minutes(
    *,
    observed_at: datetime,
    timestamps: list[datetime],
) -> float | None:
    """Measure age of the newest accepted source record."""
    if not timestamps:
        return None

    latest_timestamp = max(timestamps)
    observed_utc = observed_at.astimezone(UTC)

    elapsed_seconds = (observed_utc - latest_timestamp).total_seconds()

    return max(0.0, elapsed_seconds / 60.0)
