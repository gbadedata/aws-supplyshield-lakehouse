"""Atomic and idempotent local publication of curated order marts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.transformations.models import (
    CuratedTransformationResult,
)

_FACT_FILE = "fact_order_line.jsonl"
_DATE_FILE = "dim_date.jsonl"
_MANIFEST_FILE = "transformation-manifest.json"
_EXPECTED_FILES = frozenset(
    {
        _FACT_FILE,
        _DATE_FILE,
        _MANIFEST_FILE,
    }
)
_PUBLICATION_VERSION = 1
_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class CuratedPublicationError(RuntimeError):
    """Raised when curated output cannot be published safely."""


@dataclass(frozen=True, slots=True)
class CuratedPublication:
    """Paths and reuse status for one curated publication."""

    destination: Path
    fact_order_line_path: Path
    dim_date_path: Path
    manifest_path: Path
    reused_existing_artifact: bool


def publish_curated_transformation(
    *,
    result: CuratedTransformationResult,
    output_root: Path,
) -> CuratedPublication:
    """Publish one curated result atomically and idempotently."""
    component = _safe_component(
        result.lineage.transformation_id,
        name="transformation_id",
    )
    destination = output_root / f"transformation_id={component}"

    output_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    staging_directory = Path(
        tempfile.mkdtemp(
            prefix=f".{component}.staging-",
            dir=output_root,
        )
    )

    try:
        fact_content = _encode_jsonl(
            tuple(fact.to_dict() for fact in result.fact_order_lines)
        )
        date_content = _encode_jsonl(tuple(row.to_dict() for row in result.dim_dates))
        manifest_content = _encode_manifest(
            result=result,
            fact_sha256=_sha256_bytes(fact_content),
            date_sha256=_sha256_bytes(date_content),
        )

        _write_bytes(
            staging_directory / _FACT_FILE,
            fact_content,
        )
        _write_bytes(
            staging_directory / _DATE_FILE,
            date_content,
        )
        _write_bytes(
            staging_directory / _MANIFEST_FILE,
            manifest_content,
        )
        _sync_directory(staging_directory)

        if destination.exists():
            if not _directories_match(
                staging_directory,
                destination,
            ):
                raise CuratedPublicationError(
                    "curated publication conflicts with an "
                    "existing transformation identity"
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
) -> CuratedPublication:
    """Create publication metadata for one destination."""
    return CuratedPublication(
        destination=destination,
        fact_order_line_path=(destination / _FACT_FILE),
        dim_date_path=destination / _DATE_FILE,
        manifest_path=(destination / _MANIFEST_FILE),
        reused_existing_artifact=reused,
    )


def _encode_manifest(
    *,
    result: CuratedTransformationResult,
    fact_sha256: str,
    date_sha256: str,
) -> bytes:
    """Encode canonical lineage and artifact integrity metadata."""
    lineage = result.lineage
    document = {
        "publication_version": _PUBLICATION_VERSION,
        "transformation_id": lineage.transformation_id,
        "transformation_version": (lineage.transformation_version),
        "reconciliation": {
            "reconciliation_id": (lineage.reconciliation_id),
            "report_sha256": (lineage.reconciliation_report_sha256),
        },
        "inputs": {
            "orders": _encode_input_summary(lineage.orders),
            "order_lines": _encode_input_summary(lineage.order_lines),
        },
        "metrics": {
            "fact_order_line_records": len(result.fact_order_lines),
            "dim_date_records": len(result.dim_dates),
        },
        "artifacts": {
            "fact_order_line": {
                "file": _FACT_FILE,
                "records": len(result.fact_order_lines),
                "sha256": fact_sha256,
            },
            "dim_date": {
                "file": _DATE_FILE,
                "records": len(result.dim_dates),
                "sha256": date_sha256,
            },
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
    """Encode one immutable upstream quality identity."""
    return {
        "dataset": summary.dataset,
        "contract_name": summary.contract_name,
        "contract_version": summary.contract_version,
        "batch_id": summary.batch_id,
        "accepted_records": summary.accepted_records,
        "valid_sha256": summary.valid_sha256,
        "report_sha256": summary.report_sha256,
    }


def _encode_jsonl(
    records: tuple[dict[str, object], ...],
) -> bytes:
    """Encode canonical JSON Lines in supplied deterministic order."""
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
    """Reject unsafe output-path components."""
    if _SAFE_COMPONENT.fullmatch(value) is None:
        raise CuratedPublicationError(f"{name} is not a safe path component")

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

    left_names = {path.name for path in left.iterdir() if path.is_file()}
    right_names = {path.name for path in right.iterdir() if path.is_file()}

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
        raise CuratedPublicationError(
            f"published artifact is unreadable: {path}"
        ) from error

    return digest.hexdigest()
