"""Deterministic publication of reconciliation evidence."""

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

from supplyshield.reconciliation.models import (
    QualityInputSummary,
    ReconciliationReport,
    ReconciliationResult,
)

_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_REPORT_FILE = "reconciliation-report.json"
_ORPHAN_FILE = "orphan-order-lines.jsonl"

_EXPECTED_FILES = frozenset(
    {
        _REPORT_FILE,
        _ORPHAN_FILE,
    }
)

_PUBLICATION_VERSION = 1


class ReconciliationPublicationError(RuntimeError):
    """Raised when reconciliation evidence cannot be published safely."""


@dataclass(frozen=True, slots=True)
class ReconciliationPublication:
    """Published reconciliation artifact locations."""

    destination: Path
    report_path: Path
    orphan_path: Path
    reused_existing_artifact: bool


def publish_reconciliation_result(
    *,
    result: ReconciliationResult,
    output_root: Path,
) -> ReconciliationPublication:
    """Publish one reconciliation result atomically and idempotently."""
    reconciliation_component = _safe_component(
        result.report.reconciliation_id,
        name="reconciliation_id",
    )
    destination = output_root / f"reconciliation_id={reconciliation_component}"

    output_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    staging_directory = Path(
        tempfile.mkdtemp(
            prefix=(f".{reconciliation_component}.staging-"),
            dir=output_root,
        )
    )

    try:
        orphan_content = _encode_orphan_records(result.orphan_order_lines)
        report_content = _encode_report(
            report=result.report,
            orphan_sha256=_sha256_bytes(orphan_content),
        )

        _write_bytes(
            staging_directory / _ORPHAN_FILE,
            orphan_content,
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
                raise ReconciliationPublicationError(
                    "existing reconciliation artifact "
                    "conflicts with reconciliation "
                    f"{result.report.reconciliation_id}"
                )

            shutil.rmtree(staging_directory)

            return _publication(
                destination=destination,
                reused=True,
            )

        os.replace(
            staging_directory,
            destination,
        )
        _sync_directory(output_root)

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
) -> ReconciliationPublication:
    """Build one publication result."""
    return ReconciliationPublication(
        destination=destination,
        report_path=destination / _REPORT_FILE,
        orphan_path=destination / _ORPHAN_FILE,
        reused_existing_artifact=reused,
    )


def _encode_report(
    *,
    report: ReconciliationReport,
    orphan_sha256: str,
) -> bytes:
    """Encode the deterministic machine-readable report."""
    document = {
        "publication_version": _PUBLICATION_VERSION,
        "reconciliation_id": (report.reconciliation_id),
        "status": report.status.value,
        "promotion_eligible": report.passed,
        "failed_rules": list(report.failed_rules),
        "inputs": {
            "orders": _encode_input_summary(report.orders),
            "order_lines": _encode_input_summary(report.order_lines),
        },
        "metrics": {
            "orders_record_count": (report.orders_record_count),
            "order_lines_record_count": (report.order_lines_record_count),
            "orphan_order_line_count": (report.orphan_order_line_count),
            "duplicate_order_count": (report.duplicate_order_count),
            "duplicate_order_line_count": (report.duplicate_order_line_count),
        },
        "artifacts": {
            "orphan_order_lines": {
                "file": _ORPHAN_FILE,
                "records": (report.orphan_order_line_count),
                "sha256": orphan_sha256,
            }
        },
    }

    return (
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _encode_input_summary(
    summary: QualityInputSummary,
) -> dict[str, object]:
    """Encode immutable quality-input identity."""
    return {
        "dataset": summary.dataset,
        "contract_name": summary.contract_name,
        "contract_version": summary.contract_version,
        "batch_id": summary.batch_id,
        "accepted_records": (summary.accepted_records),
        "valid_sha256": summary.valid_sha256,
        "report_sha256": summary.report_sha256,
    }


def _encode_orphan_records(
    records: tuple[dict[str, Any], ...],
) -> bytes:
    """Encode retained orphan evidence as canonical JSON Lines."""
    return b"".join(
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


def _safe_component(
    value: str,
    *,
    name: str,
) -> str:
    """Validate one filesystem path component."""
    if _SAFE_COMPONENT.fullmatch(value) is None:
        raise ReconciliationPublicationError(f"{name} is not a safe path component")

    return value


def _write_bytes(
    path: Path,
    content: bytes,
) -> None:
    """Write and synchronise one staged file."""
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _sync_directory(path: Path) -> None:
    """Synchronise directory metadata on supported systems."""
    descriptor = os.open(
        path,
        os.O_RDONLY,
    )

    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _directories_match(
    left: Path,
    right: Path,
) -> bool:
    """Compare exact expected files and their content digests."""
    if not right.is_dir():
        return False

    try:
        left_names = {child.name for child in left.iterdir()}
        right_names = {child.name for child in right.iterdir()}
    except OSError:
        return False

    if left_names != _EXPECTED_FILES or right_names != _EXPECTED_FILES:
        return False

    return all(
        _sha256_file(left / file_name) == _sha256_file(right / file_name)
        for file_name in _EXPECTED_FILES
    )


def _sha256_bytes(content: bytes) -> str:
    """Calculate a byte-string SHA-256 digest."""
    return hashlib.sha256(content).hexdigest()


def _sha256_file(path: Path) -> str:
    """Calculate a file SHA-256 digest using bounded memory."""
    digest = hashlib.sha256()

    try:
        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)
    except OSError as error:
        raise ReconciliationPublicationError(
            f"published artifact is unreadable: {path}"
        ) from error

    return digest.hexdigest()
