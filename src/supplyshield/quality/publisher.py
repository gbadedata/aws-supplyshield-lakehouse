"""Atomic publication of validated raw-quality artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from supplyshield.quality.models import (
    BatchValidationReport,
    BatchValidationResult,
    QuarantinedRecord,
)

_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_VALID_FILE = "valid.jsonl"
_QUARANTINE_FILE = "quarantine.jsonl"
_REPORT_FILE = "quality-report.json"

_EXPECTED_FILES = {
    _VALID_FILE,
    _QUARANTINE_FILE,
    _REPORT_FILE,
}


class QualityPublicationError(RuntimeError):
    """Raised when quality artifacts cannot be published safely."""


@dataclass(frozen=True, slots=True)
class QualityPublication:
    """Published quality artifact locations."""

    destination: Path
    valid_path: Path
    quarantine_path: Path
    report_path: Path
    reused_existing_artifact: bool


def publish_quality_result(
    *,
    result: BatchValidationResult,
    output_root: Path,
) -> QualityPublication:
    """Publish one deterministic quality result atomically."""
    report = result.report

    contract_component = _safe_component(
        report.contract_name,
        name="contract_name",
    )
    batch_component = _safe_component(
        report.batch_id,
        name="batch_id",
    )

    contract_directory = output_root / f"contract={contract_component}"
    destination = contract_directory / f"batch_id={batch_component}"

    contract_directory.mkdir(parents=True, exist_ok=True)

    staging_directory = Path(
        tempfile.mkdtemp(
            prefix=f".{batch_component}.staging-",
            dir=contract_directory,
        )
    )

    try:
        valid_content = _encode_valid_records(result.valid_records)
        quarantine_content = _encode_quarantine_records(result.quarantined_records)

        _write_bytes(
            staging_directory / _VALID_FILE,
            valid_content,
        )
        _write_bytes(
            staging_directory / _QUARANTINE_FILE,
            quarantine_content,
        )

        report_content = _encode_report(
            report=report,
            valid_sha256=_sha256_bytes(valid_content),
            quarantine_sha256=_sha256_bytes(quarantine_content),
        )

        _write_bytes(
            staging_directory / _REPORT_FILE,
            report_content,
        )

        _sync_directory(staging_directory)

        if destination.exists():
            if not _directories_match(
                staging_directory,
                destination,
            ):
                raise QualityPublicationError(
                    f"existing quality artifact conflicts with batch {report.batch_id}"
                )

            shutil.rmtree(staging_directory)

            return _publication(
                destination=destination,
                reused=True,
            )

        os.replace(staging_directory, destination)
        _sync_directory(contract_directory)

        return _publication(
            destination=destination,
            reused=False,
        )
    except Exception:
        if staging_directory.exists():
            shutil.rmtree(staging_directory)

        raise


def _publication(
    *,
    destination: Path,
    reused: bool,
) -> QualityPublication:
    """Build the publication result."""
    return QualityPublication(
        destination=destination,
        valid_path=destination / _VALID_FILE,
        quarantine_path=destination / _QUARANTINE_FILE,
        report_path=destination / _REPORT_FILE,
        reused_existing_artifact=reused,
    )


def _encode_valid_records(
    records: tuple[dict[str, Any], ...],
) -> bytes:
    """Encode accepted records as canonical JSONL."""
    return b"".join(
        _canonical_json(record).encode("utf-8") + b"\n" for record in records
    )


def _encode_quarantine_records(
    records: tuple[QuarantinedRecord, ...],
) -> bytes:
    """Encode quarantine entries as canonical JSONL."""
    return b"".join(
        _canonical_json(_quarantine_document(record)).encode("utf-8") + b"\n"
        for record in records
    )


def _quarantine_document(
    record: QuarantinedRecord,
) -> dict[str, Any]:
    """Convert one quarantine entry to a JSON document."""
    return {
        "line_number": record.line_number,
        "raw_line": record.raw_line,
        "record": record.record,
        "issues": [
            {
                "rule_id": issue.rule_id,
                "field": issue.field,
                "message": issue.message,
                "severity": issue.severity.value,
            }
            for issue in record.issues
        ],
    }


def _encode_report(
    *,
    report: BatchValidationReport,
    valid_sha256: str,
    quarantine_sha256: str,
) -> bytes:
    """Encode a report with artifact integrity metadata."""
    document = {
        "contract_name": report.contract_name,
        "contract_version": report.contract_version,
        "batch_id": report.batch_id,
        "total_records": report.total_records,
        "valid_records": report.valid_records,
        "quarantined_records": (report.quarantined_records),
        "corrupt_records": report.corrupt_records,
        "duplicate_records": report.duplicate_records,
        "completeness": report.completeness,
        "duplicate_rate": report.duplicate_rate,
        "freshness_minutes": report.freshness_minutes,
        "status": report.status.value,
        "failed_rules": list(report.failed_rules),
        "artifacts": {
            "valid_records": {
                "file": _VALID_FILE,
                "sha256": valid_sha256,
            },
            "quarantine_records": {
                "file": _QUARANTINE_FILE,
                "sha256": quarantine_sha256,
            },
        },
    }

    return (
        json.dumps(
            document,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _canonical_json(document: object) -> str:
    """Encode deterministic compact JSON."""
    return json.dumps(
        document,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _safe_component(
    value: str,
    *,
    name: str,
) -> str:
    """Reject unsafe output-path components."""
    if _SAFE_COMPONENT.fullmatch(value) is None:
        raise QualityPublicationError(f"{name} contains unsafe characters")

    return value


def _write_bytes(path: Path, content: bytes) -> None:
    """Durably write one file before directory publication."""
    with path.open("xb") as output_file:
        output_file.write(content)
        output_file.flush()
        os.fsync(output_file.fileno())


def _sha256_bytes(content: bytes) -> str:
    """Calculate a SHA-256 digest."""
    return hashlib.sha256(content).hexdigest()


def _directories_match(
    candidate: Path,
    existing: Path,
) -> bool:
    """Compare the exact expected artifact files."""
    if not existing.is_dir():
        return False

    candidate_files = {path.name for path in candidate.iterdir() if path.is_file()}
    existing_files = {path.name for path in existing.iterdir() if path.is_file()}

    if candidate_files != _EXPECTED_FILES or existing_files != _EXPECTED_FILES:
        return False

    return all(
        (candidate / filename).read_bytes() == (existing / filename).read_bytes()
        for filename in sorted(_EXPECTED_FILES)
    )


def _sync_directory(path: Path) -> None:
    """Flush directory metadata on POSIX filesystems."""
    descriptor = os.open(path, os.O_RDONLY)

    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
