"""Verified transition from raw extraction to quality validation."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, cast

from supplyshield.ingestion.extractor import (
    ExtractionResult,
    create_batch_id,
)
from supplyshield.quality.batch_validator import (
    validate_jsonl_batch,
)
from supplyshield.quality.publisher import (
    QualityPublication,
    publish_quality_result,
)
from supplyshield.validation.contracts import load_contracts
from supplyshield.validation.models import DataContract

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class RawBatchVerificationError(RuntimeError):
    """Raised when an extracted batch cannot be trusted."""


class RawBatchReference(Protocol):
    """Minimum raw-batch metadata required for validation."""

    @property
    def dataset(self) -> str:
        """Return the source dataset name."""
        ...

    @property
    def row_count(self) -> int:
        """Return the extracted record count."""
        ...

    @property
    def batch_id(self) -> str | None:
        """Return the deterministic batch identifier."""
        ...

    @property
    def artifact_path(self) -> Path | None:
        """Return the immutable raw artifact path."""
        ...

    @property
    def no_changes(self) -> bool:
        """Return whether the reference contains no records."""
        ...


@dataclass(frozen=True, slots=True)
class _ArtifactReference:
    """Raw-batch reference reconstructed from a manifest."""

    dataset: str
    row_count: int
    batch_id: str | None
    artifact_path: Path | None

    @property
    def no_changes(self) -> bool:
        """An artifact reference always represents a batch."""
        return False


@dataclass(frozen=True, slots=True)
class QualityRunOutcome:
    """Outcome of quality processing for one extraction result."""

    dataset: str
    batch_id: str | None
    skipped: bool
    passed: bool | None
    publication: QualityPublication | None
    failed_rules: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable outcome."""
        return {
            "dataset": self.dataset,
            "batch_id": self.batch_id,
            "skipped": self.skipped,
            "passed": self.passed,
            "failed_rules": list(self.failed_rules),
            "quality_artifact_path": (
                str(self.publication.destination)
                if self.publication is not None
                else None
            ),
            "reused_existing_artifact": (
                self.publication.reused_existing_artifact
                if self.publication is not None
                else False
            ),
        }


def run_quality_for_extraction(
    *,
    extraction: ExtractionResult,
    contracts_directory: Path,
    output_root: Path,
    observed_at: datetime,
) -> QualityRunOutcome:
    """Verify, validate and publish one extraction result."""
    return _run_quality_for_reference(
        reference=extraction,
        contracts_directory=contracts_directory,
        output_root=output_root,
        observed_at=observed_at,
    )


def run_quality_for_artifact(
    *,
    artifact_path: Path,
    contracts_directory: Path,
    output_root: Path,
    observed_at: datetime,
) -> QualityRunOutcome:
    """Verify, validate and publish an existing raw artifact."""
    manifest = _load_manifest(artifact_path / "manifest.json")

    dataset = manifest.get("dataset")
    if type(dataset) is not str or not dataset:
        raise RawBatchVerificationError("raw manifest dataset is invalid")

    row_count = manifest.get("row_count")
    if type(row_count) is not int or row_count < 1:
        raise RawBatchVerificationError("raw manifest row_count is invalid")

    batch_id = manifest.get("batch_id")
    if not isinstance(batch_id, str) or not batch_id:
        raise RawBatchVerificationError("raw manifest batch_id is invalid")

    reference = _ArtifactReference(
        dataset=dataset,
        row_count=row_count,
        batch_id=batch_id,
        artifact_path=artifact_path,
    )

    return _run_quality_for_reference(
        reference=reference,
        contracts_directory=contracts_directory,
        output_root=output_root,
        observed_at=observed_at,
        manifest=manifest,
    )


def _run_quality_for_reference(
    *,
    reference: RawBatchReference,
    contracts_directory: Path,
    output_root: Path,
    observed_at: datetime,
    manifest: dict[str, Any] | None = None,
) -> QualityRunOutcome:
    """Execute the verified raw-to-quality transition."""
    if reference.no_changes:
        if reference.batch_id is not None or reference.artifact_path is not None:
            raise RawBatchVerificationError(
                "a no-change extraction cannot reference a batch artifact"
            )

        return QualityRunOutcome(
            dataset=reference.dataset,
            batch_id=None,
            skipped=True,
            passed=None,
            publication=None,
            failed_rules=(),
        )

    if reference.batch_id is None:
        raise RawBatchVerificationError("a non-empty extraction must have a batch ID")

    if reference.artifact_path is None:
        raise RawBatchVerificationError(
            "a non-empty extraction must have an artifact path"
        )

    artifact_path = reference.artifact_path

    if not artifact_path.is_dir():
        raise RawBatchVerificationError(
            f"raw batch directory does not exist: {artifact_path}"
        )

    expected_directory_name = f"batch_id={reference.batch_id}"
    if artifact_path.name != expected_directory_name:
        raise RawBatchVerificationError(
            "raw batch directory does not match its batch ID"
        )

    manifest_document = (
        manifest
        if manifest is not None
        else _load_manifest(artifact_path / "manifest.json")
    )

    contract_version = _verify_manifest(
        manifest=manifest_document,
        extraction=reference,
    )

    data_path = artifact_path / "data.jsonl"

    _verify_data_file(
        data_path=data_path,
        expected_sha256=cast(
            str,
            manifest_document["data_sha256"],
        ),
        expected_rows=reference.row_count,
    )

    contract = _resolve_contract(
        contracts_directory=contracts_directory,
        dataset=reference.dataset,
        contract_version=contract_version,
    )

    validation_result = validate_jsonl_batch(
        contract=contract,
        batch_id=reference.batch_id,
        data_path=data_path,
        observed_at=observed_at,
    )

    publication = publish_quality_result(
        result=validation_result,
        output_root=output_root,
    )

    return QualityRunOutcome(
        dataset=reference.dataset,
        batch_id=reference.batch_id,
        skipped=False,
        passed=validation_result.report.passed,
        publication=publication,
        failed_rules=(validation_result.report.failed_rules),
    )


def _load_manifest(path: Path) -> dict[str, Any]:
    """Read one raw extraction manifest."""
    try:
        document: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RawBatchVerificationError(
            f"raw manifest is unreadable: {path}"
        ) from error

    if not isinstance(document, dict):
        raise RawBatchVerificationError("raw manifest must contain a JSON object")

    return cast(dict[str, Any], document)


def _verify_manifest(
    *,
    manifest: dict[str, Any],
    extraction: RawBatchReference,
) -> int:
    """Verify manifest identity and structural metadata."""
    if manifest.get("manifest_version") != 1:
        raise RawBatchVerificationError("unsupported raw manifest version")

    if manifest.get("dataset") != extraction.dataset:
        raise RawBatchVerificationError(
            "raw manifest dataset does not match extraction"
        )

    if manifest.get("batch_id") != extraction.batch_id:
        raise RawBatchVerificationError(
            "raw manifest batch ID does not match extraction"
        )

    identity_document = dict(manifest)
    identity_document.pop("batch_id", None)
    calculated_batch_id = create_batch_id(identity_document)

    if calculated_batch_id != extraction.batch_id:
        raise RawBatchVerificationError(
            "raw manifest deterministic batch ID is invalid"
        )

    row_count = manifest.get("row_count")
    if type(row_count) is not int:
        raise RawBatchVerificationError("raw manifest row_count must be an integer")

    if row_count != extraction.row_count:
        raise RawBatchVerificationError(
            "raw manifest row count does not match extraction"
        )

    contract_version = manifest.get("contract_version")
    if type(contract_version) is not int or contract_version < 1:
        raise RawBatchVerificationError("raw manifest contract_version is invalid")

    if manifest.get("data_file") != "data.jsonl":
        raise RawBatchVerificationError("raw manifest must reference data.jsonl")

    data_sha256 = manifest.get("data_sha256")
    if (
        not isinstance(data_sha256, str)
        or _SHA256_PATTERN.fullmatch(data_sha256) is None
    ):
        raise RawBatchVerificationError("raw manifest data_sha256 is invalid")

    source = manifest.get("source")
    if not isinstance(source, dict) or source.get("type") != "postgresql":
        raise RawBatchVerificationError("raw manifest source must be PostgreSQL")

    return contract_version


def _verify_data_file(
    *,
    data_path: Path,
    expected_sha256: str,
    expected_rows: int,
) -> None:
    """Verify raw data integrity and physical row count."""
    try:
        content = data_path.read_bytes()
    except OSError as error:
        raise RawBatchVerificationError(
            f"raw data file is unreadable: {data_path}"
        ) from error

    actual_sha256 = hashlib.sha256(content).hexdigest()

    if actual_sha256 != expected_sha256:
        raise RawBatchVerificationError("raw data checksum does not match manifest")

    actual_rows = len(content.splitlines())

    if actual_rows != expected_rows:
        raise RawBatchVerificationError("raw data row count does not match manifest")


def _resolve_contract(
    *,
    contracts_directory: Path,
    dataset: str,
    contract_version: int,
) -> DataContract:
    """Resolve the exact dataset contract referenced by a batch."""
    try:
        contracts = load_contracts(contracts_directory)
    except (OSError, ValueError) as error:
        raise RawBatchVerificationError("data contracts could not be loaded") from error

    dataset_contracts = [
        contract for contract in contracts.values() if contract.contract.name == dataset
    ]

    if not dataset_contracts:
        raise RawBatchVerificationError(f"no contract found for dataset {dataset}")

    for contract in dataset_contracts:
        if contract.contract.version == contract_version:
            return contract

    available_versions = sorted(
        contract.contract.version for contract in dataset_contracts
    )

    raise RawBatchVerificationError(
        f"contract version {contract_version} is unavailable "
        f"for {dataset}; available versions: "
        f"{available_versions}"
    )
