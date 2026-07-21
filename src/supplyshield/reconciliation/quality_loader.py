"""Verification and loading of published quality artifacts."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from supplyshield.reconciliation.models import QualityInputSummary

_REPORT_FILE = "quality-report.json"
_VALID_FILE = "valid.jsonl"
_QUARANTINE_FILE = "quarantine.jsonl"

_EXPECTED_FILES = frozenset(
    {
        _REPORT_FILE,
        _VALID_FILE,
        _QUARANTINE_FILE,
    }
)

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class QualityArtifactVerificationError(RuntimeError):
    """Raised when a quality artifact cannot be trusted."""


class QualityInputNotPassedError(RuntimeError):
    """Raised when a trusted quality input failed its gate."""


@dataclass(frozen=True, slots=True)
class LoadedQualityArtifact:
    """Verified quality metadata and accepted records."""

    artifact_path: Path
    summary: QualityInputSummary
    records: tuple[dict[str, Any], ...]

    def __post_init__(self) -> None:
        """Ensure the payload count matches verified metadata."""
        if len(self.records) != self.summary.accepted_records:
            raise ValueError("loaded records do not match accepted_records")


def load_quality_artifact(
    *,
    artifact_path: Path,
    expected_dataset: str,
) -> LoadedQualityArtifact:
    """Verify and load one deterministic quality artifact."""
    if not expected_dataset:
        raise ValueError("expected_dataset must not be empty")

    if not artifact_path.is_dir():
        raise QualityArtifactVerificationError(
            f"quality artifact directory does not exist: {artifact_path}"
        )

    _verify_artifact_files(artifact_path)

    report_path = artifact_path / _REPORT_FILE
    valid_path = artifact_path / _VALID_FILE

    report = _load_json_object(report_path)

    contract_name = _required_string(
        report,
        "contract_name",
    )
    contract_version = _required_integer(
        report,
        "contract_version",
        minimum=1,
    )
    batch_id = _required_string(
        report,
        "batch_id",
    )
    accepted_records = _required_integer(
        report,
        "valid_records",
        minimum=0,
    )
    status = _required_string(
        report,
        "status",
    )

    if contract_name != expected_dataset:
        raise QualityArtifactVerificationError(
            f"quality contract does not match expected dataset {expected_dataset}"
        )

    expected_contract_directory = f"contract={contract_name}"
    if artifact_path.parent.name != (expected_contract_directory):
        raise QualityArtifactVerificationError(
            "quality artifact parent directory does not match its contract"
        )

    expected_batch_directory = f"batch_id={batch_id}"
    if artifact_path.name != expected_batch_directory:
        raise QualityArtifactVerificationError(
            "quality artifact directory does not match its batch ID"
        )

    if status not in {"passed", "failed"}:
        raise QualityArtifactVerificationError("quality report status is invalid")

    artifacts = _required_object(
        report,
        "artifacts",
    )
    valid_metadata = _required_object(
        artifacts,
        "valid_records",
    )
    expected_valid_sha256 = _required_string(
        valid_metadata,
        "sha256",
    )

    if _SHA256_PATTERN.fullmatch(expected_valid_sha256) is None:
        raise QualityArtifactVerificationError(
            "quality report valid-record checksum is invalid"
        )

    actual_valid_sha256 = _sha256_file(valid_path)

    if actual_valid_sha256 != expected_valid_sha256:
        raise QualityArtifactVerificationError(
            "valid.jsonl checksum does not match the quality report"
        )

    records = _load_jsonl_objects(valid_path)

    if len(records) != accepted_records:
        raise QualityArtifactVerificationError(
            "valid.jsonl record count does not match the quality report"
        )

    try:
        summary = QualityInputSummary(
            dataset=expected_dataset,
            contract_name=contract_name,
            contract_version=contract_version,
            batch_id=batch_id,
            accepted_records=accepted_records,
            valid_sha256=actual_valid_sha256,
            report_sha256=_sha256_file(report_path),
        )
    except ValueError as error:
        raise QualityArtifactVerificationError(
            "quality report identity is invalid"
        ) from error

    loaded = LoadedQualityArtifact(
        artifact_path=artifact_path,
        summary=summary,
        records=records,
    )

    if status != "passed":
        raise QualityInputNotPassedError(
            f"quality input {expected_dataset} did not pass its upstream quality gate"
        )

    return loaded


def _verify_artifact_files(
    artifact_path: Path,
) -> None:
    """Require the exact current quality publication layout."""
    try:
        names = {child.name for child in artifact_path.iterdir()}
    except OSError as error:
        raise QualityArtifactVerificationError(
            "quality artifact directory is unreadable"
        ) from error

    if names != _EXPECTED_FILES:
        missing = sorted(_EXPECTED_FILES - names)
        unexpected = sorted(names - _EXPECTED_FILES)

        raise QualityArtifactVerificationError(
            "quality artifact files are inconsistent: "
            f"missing={missing}, unexpected={unexpected}"
        )

    for file_name in _EXPECTED_FILES:
        if not (artifact_path / file_name).is_file():
            raise QualityArtifactVerificationError(
                f"quality artifact member is not a file: {file_name}"
            )


def _load_json_object(
    path: Path,
) -> dict[str, Any]:
    """Read one JSON document and require an object."""
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise QualityArtifactVerificationError(
            f"JSON document is unreadable: {path}"
        ) from error

    if not isinstance(value, dict):
        raise QualityArtifactVerificationError(
            f"JSON document must contain an object: {path}"
        )

    return cast(dict[str, Any], value)


def _load_jsonl_objects(
    path: Path,
) -> tuple[dict[str, Any], ...]:
    """Read JSON Lines and require one object per line."""
    records: list[dict[str, Any]] = []

    try:
        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:
            for line_number, raw_line in enumerate(
                handle,
                start=1,
            ):
                if not raw_line.strip():
                    raise QualityArtifactVerificationError(
                        f"valid.jsonl contains an empty line at line {line_number}"
                    )

                try:
                    value: object = json.loads(raw_line)
                except json.JSONDecodeError as error:
                    raise QualityArtifactVerificationError(
                        f"valid.jsonl contains invalid JSON at line {line_number}"
                    ) from error

                if not isinstance(value, dict):
                    raise QualityArtifactVerificationError(
                        f"valid.jsonl record must be an object at line {line_number}"
                    )

                records.append(cast(dict[str, Any], value))
    except OSError as error:
        raise QualityArtifactVerificationError(
            f"valid.jsonl is unreadable: {path}"
        ) from error

    return tuple(records)


def _sha256_file(path: Path) -> str:
    """Calculate a file digest using bounded memory."""
    digest = hashlib.sha256()

    try:
        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)
    except OSError as error:
        raise QualityArtifactVerificationError(
            f"artifact file is unreadable: {path}"
        ) from error

    return digest.hexdigest()


def _required_string(
    document: dict[str, Any],
    key: str,
) -> str:
    """Read a required non-empty string."""
    value = document.get(key)

    if not isinstance(value, str) or not value:
        raise QualityArtifactVerificationError(f"quality report {key} is invalid")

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
        raise QualityArtifactVerificationError(f"quality report {key} is invalid")

    return value


def _required_object(
    document: dict[str, Any],
    key: str,
) -> dict[str, Any]:
    """Read a required nested JSON object."""
    value = document.get(key)

    if not isinstance(value, dict):
        raise QualityArtifactVerificationError(f"quality report {key} is invalid")

    return cast(dict[str, Any], value)
