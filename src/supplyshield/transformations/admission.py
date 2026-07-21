"""Admission control for reconciliation-approved curated inputs."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from supplyshield.reconciliation.engine import create_reconciliation_id
from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.reconciliation.quality_loader import (
    LoadedQualityArtifact,
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
    load_quality_artifact,
)

_REPORT_FILE = "reconciliation-report.json"
_ORPHAN_FILE = "orphan-order-lines.jsonl"
_EXPECTED_FILES = frozenset({_REPORT_FILE, _ORPHAN_FILE})
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class TransformationAdmissionError(RuntimeError):
    """Raised when curated transformation inputs cannot be trusted."""


class PromotionNotEligibleError(RuntimeError):
    """Raised when reconciliation explicitly blocks promotion."""


@dataclass(frozen=True, slots=True)
class CuratedInputBundle:
    """Verified records and lineage admitted to transformation."""

    reconciliation_id: str
    reconciliation_report_sha256: str
    orders: LoadedQualityArtifact
    order_lines: LoadedQualityArtifact


def load_curated_inputs(
    *,
    reconciliation_path: Path,
    orders_quality_path: Path,
    order_lines_quality_path: Path,
) -> CuratedInputBundle:
    """Verify a passed reconciliation and its exact quality inputs."""
    if not reconciliation_path.is_dir():
        raise TransformationAdmissionError(
            f"reconciliation artifact directory does not exist: {reconciliation_path}"
        )

    _verify_exact_files(reconciliation_path)

    report_path = reconciliation_path / _REPORT_FILE
    orphan_path = reconciliation_path / _ORPHAN_FILE
    report = _load_json_object(report_path)

    if report.get("publication_version") != 1:
        raise TransformationAdmissionError(
            "unsupported reconciliation publication version"
        )

    reconciliation_id = _required_string(
        report,
        "reconciliation_id",
    )

    if reconciliation_path.name != (f"reconciliation_id={reconciliation_id}"):
        raise TransformationAdmissionError(
            "reconciliation directory does not match its ID"
        )

    status = _required_string(report, "status")
    promotion_eligible = report.get("promotion_eligible")
    failed_rules = _required_string_list(
        report,
        "failed_rules",
    )

    if status != "passed" or promotion_eligible is not True or failed_rules:
        raise PromotionNotEligibleError(
            "reconciliation does not permit curated promotion"
        )

    metrics = _required_object(report, "metrics")
    orders_record_count = _required_integer(
        metrics,
        "orders_record_count",
        minimum=0,
    )
    order_lines_record_count = _required_integer(
        metrics,
        "order_lines_record_count",
        minimum=0,
    )
    orphan_count = _required_integer(
        metrics,
        "orphan_order_line_count",
        minimum=0,
    )
    duplicate_order_count = _required_integer(
        metrics,
        "duplicate_order_count",
        minimum=0,
    )
    duplicate_order_line_count = _required_integer(
        metrics,
        "duplicate_order_line_count",
        minimum=0,
    )

    if orphan_count or duplicate_order_count or duplicate_order_line_count:
        raise TransformationAdmissionError(
            "passed reconciliation contains failed-gate metrics"
        )

    _verify_orphan_artifact(
        report=report,
        orphan_path=orphan_path,
        expected_records=orphan_count,
    )

    inputs = _required_object(report, "inputs")
    expected_orders = _parse_input_summary(
        _required_object(inputs, "orders"),
        expected_dataset="orders",
    )
    expected_order_lines = _parse_input_summary(
        _required_object(inputs, "order_lines"),
        expected_dataset="order_lines",
    )

    try:
        orders = load_quality_artifact(
            artifact_path=orders_quality_path,
            expected_dataset="orders",
        )
        order_lines = load_quality_artifact(
            artifact_path=order_lines_quality_path,
            expected_dataset="order_lines",
        )
    except (
        QualityArtifactVerificationError,
        QualityInputNotPassedError,
    ) as error:
        raise TransformationAdmissionError(
            "a reconciliation-linked quality input is untrusted"
        ) from error

    if orders.summary != expected_orders:
        raise TransformationAdmissionError(
            "orders quality input does not match reconciliation lineage"
        )

    if order_lines.summary != expected_order_lines:
        raise TransformationAdmissionError(
            "order-lines quality input does not match reconciliation lineage"
        )

    if (
        orders_record_count != orders.summary.accepted_records
        or orders_record_count != len(orders.records)
    ):
        raise TransformationAdmissionError(
            "orders reconciliation count does not match accepted input"
        )

    if (
        order_lines_record_count != order_lines.summary.accepted_records
        or order_lines_record_count != len(order_lines.records)
    ):
        raise TransformationAdmissionError(
            "order-lines reconciliation count does not match accepted input"
        )

    expected_reconciliation_id = create_reconciliation_id(
        orders=orders.summary,
        order_lines=order_lines.summary,
    )

    if reconciliation_id != expected_reconciliation_id:
        raise TransformationAdmissionError(
            "reconciliation ID does not match immutable input identity"
        )

    return CuratedInputBundle(
        reconciliation_id=reconciliation_id,
        reconciliation_report_sha256=_sha256_file(report_path),
        orders=orders,
        order_lines=order_lines,
    )


def _verify_exact_files(path: Path) -> None:
    """Require the exact reconciliation publication layout."""
    try:
        names = {child.name for child in path.iterdir()}
    except OSError as error:
        raise TransformationAdmissionError(
            "reconciliation directory is unreadable"
        ) from error

    if names != _EXPECTED_FILES:
        missing = sorted(_EXPECTED_FILES - names)
        unexpected = sorted(names - _EXPECTED_FILES)
        raise TransformationAdmissionError(
            "reconciliation artifact files are inconsistent: "
            f"missing={missing}, unexpected={unexpected}"
        )

    for file_name in _EXPECTED_FILES:
        if not (path / file_name).is_file():
            raise TransformationAdmissionError(
                f"reconciliation artifact member is not a file: {file_name}"
            )


def _verify_orphan_artifact(
    *,
    report: dict[str, Any],
    orphan_path: Path,
    expected_records: int,
) -> None:
    """Verify retained orphan evidence and its report metadata."""
    artifacts = _required_object(report, "artifacts")
    metadata = _required_object(
        artifacts,
        "orphan_order_lines",
    )
    file_name = _required_string(metadata, "file")
    records = _required_integer(
        metadata,
        "records",
        minimum=0,
    )
    expected_sha256 = _required_string(
        metadata,
        "sha256",
    )

    if file_name != _ORPHAN_FILE:
        raise TransformationAdmissionError("reconciliation orphan filename is invalid")

    if records != expected_records:
        raise TransformationAdmissionError(
            "reconciliation orphan count is inconsistent"
        )

    if _SHA256_PATTERN.fullmatch(expected_sha256) is None:
        raise TransformationAdmissionError("reconciliation orphan checksum is invalid")

    if _sha256_file(orphan_path) != expected_sha256:
        raise TransformationAdmissionError(
            "orphan evidence checksum does not match report"
        )

    physical_records = _count_nonempty_lines(orphan_path)

    if physical_records != records:
        raise TransformationAdmissionError(
            "orphan evidence record count does not match report"
        )


def _parse_input_summary(
    document: dict[str, Any],
    *,
    expected_dataset: str,
) -> QualityInputSummary:
    """Parse one immutable quality-input identity."""
    dataset = _required_string(document, "dataset")
    contract_name = _required_string(
        document,
        "contract_name",
    )

    if dataset != expected_dataset or contract_name != expected_dataset:
        raise TransformationAdmissionError(
            "reconciliation quality-input role is invalid"
        )

    try:
        return QualityInputSummary(
            dataset=dataset,
            contract_name=contract_name,
            contract_version=_required_integer(
                document,
                "contract_version",
                minimum=1,
            ),
            batch_id=_required_string(
                document,
                "batch_id",
            ),
            accepted_records=_required_integer(
                document,
                "accepted_records",
                minimum=0,
            ),
            valid_sha256=_required_string(
                document,
                "valid_sha256",
            ),
            report_sha256=_required_string(
                document,
                "report_sha256",
            ),
        )
    except ValueError as error:
        raise TransformationAdmissionError(
            "reconciliation quality-input identity is invalid"
        ) from error


def _load_json_object(path: Path) -> dict[str, Any]:
    """Read a JSON object."""
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise TransformationAdmissionError(
            f"JSON document is unreadable: {path}"
        ) from error

    if not isinstance(value, dict):
        raise TransformationAdmissionError(
            f"JSON document must contain an object: {path}"
        )

    return cast(dict[str, Any], value)


def _sha256_file(path: Path) -> str:
    """Calculate a bounded-memory SHA-256 digest."""
    digest = hashlib.sha256()

    try:
        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)
    except OSError as error:
        raise TransformationAdmissionError(
            f"artifact file is unreadable: {path}"
        ) from error

    return digest.hexdigest()


def _count_nonempty_lines(path: Path) -> int:
    """Count physical JSONL records."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return sum(1 for line in handle if line.strip())
    except OSError as error:
        raise TransformationAdmissionError(
            f"artifact file is unreadable: {path}"
        ) from error


def _required_string(
    document: dict[str, Any],
    key: str,
) -> str:
    """Read a required non-empty string."""
    value = document.get(key)

    if not isinstance(value, str) or not value:
        raise TransformationAdmissionError(f"reconciliation report {key} is invalid")

    return value


def _required_integer(
    document: dict[str, Any],
    key: str,
    *,
    minimum: int,
) -> int:
    """Read a required integer while rejecting booleans."""
    value = document.get(key)

    if type(value) is not int or value < minimum:
        raise TransformationAdmissionError(f"reconciliation report {key} is invalid")

    return value


def _required_object(
    document: dict[str, Any],
    key: str,
) -> dict[str, Any]:
    """Read a required nested JSON object."""
    value = document.get(key)

    if not isinstance(value, dict):
        raise TransformationAdmissionError(f"reconciliation report {key} is invalid")

    return cast(dict[str, Any], value)


def _required_string_list(
    document: dict[str, Any],
    key: str,
) -> tuple[str, ...]:
    """Read a list containing only non-empty strings."""
    value = document.get(key)

    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise TransformationAdmissionError(f"reconciliation report {key} is invalid")

    return tuple(value)
