"""Incremental extraction into immutable JSONL batch artefacts."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from supplyshield.ingestion.specs import DatasetSpec
from supplyshield.ingestion.watermarks import Watermark


class ExtractionError(RuntimeError):
    """Raised when an extraction cannot be completed safely."""


class RowReader(Protocol):
    """Interface implemented by incremental source readers."""

    def read_rows(
        self,
        spec: DatasetSpec,
        start: Watermark,
    ) -> Iterable[Mapping[str, object]]:
        """Yield ordered source rows after the supplied watermark."""
        ...


class WatermarkStore(Protocol):
    """Interface implemented by extraction-state stores."""

    def load(self, dataset: str, key_count: int) -> Watermark:
        """Load a dataset watermark."""
        ...

    def save(self, dataset: str, watermark: Watermark) -> None:
        """Persist a dataset watermark."""
        ...


@dataclass(frozen=True)
class ExtractionResult:
    """Outcome of one dataset extraction."""

    dataset: str
    row_count: int
    start_watermark: Watermark
    end_watermark: Watermark
    batch_id: str | None
    artifact_path: Path | None
    reused_existing_artifact: bool

    @property
    def no_changes(self) -> bool:
        """Return whether no source changes were extracted."""
        return self.row_count == 0

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable result."""
        return {
            "dataset": self.dataset,
            "row_count": self.row_count,
            "start_watermark": self.start_watermark.to_dict(),
            "end_watermark": self.end_watermark.to_dict(),
            "batch_id": self.batch_id,
            "artifact_path": (
                str(self.artifact_path) if self.artifact_path is not None else None
            ),
            "reused_existing_artifact": (self.reused_existing_artifact),
            "no_changes": self.no_changes,
        }


class IncrementalExtractor:
    """Create immutable batches and advance state after durable publication."""

    def __init__(
        self,
        output_root: Path,
        state_store: WatermarkStore,
    ) -> None:
        self.output_root = output_root
        self.state_store = state_store

    def extract(
        self,
        spec: DatasetSpec,
        reader: RowReader,
    ) -> ExtractionResult:
        """Extract one dataset and atomically publish its batch."""
        start = self.state_store.load(
            spec.name,
            len(spec.key_columns),
        )
        staging_root = self.output_root / ".staging"
        staging_root.mkdir(parents=True, exist_ok=True)

        staging_directory = Path(
            tempfile.mkdtemp(
                prefix=f"{spec.name}-",
                dir=staging_root,
            )
        )
        data_path = staging_directory / "data.jsonl"

        row_count = 0
        data_hasher = hashlib.sha256()
        previous_watermark = start
        end_watermark = start

        try:
            with data_path.open("wb") as data_file:
                for row in reader.read_rows(spec, start):
                    current_watermark = Watermark.from_row(
                        row,
                        spec.key_columns,
                    )

                    if current_watermark.sort_key <= previous_watermark.sort_key:
                        raise ExtractionError(
                            "source rows are not strictly ordered "
                            "after the starting watermark"
                        )

                    encoded_record = encode_record(row)
                    data_file.write(encoded_record)
                    data_hasher.update(encoded_record)

                    row_count += 1
                    previous_watermark = current_watermark
                    end_watermark = current_watermark

                data_file.flush()
                os.fsync(data_file.fileno())

            if row_count == 0:
                shutil.rmtree(staging_directory)

                return ExtractionResult(
                    dataset=spec.name,
                    row_count=0,
                    start_watermark=start,
                    end_watermark=start,
                    batch_id=None,
                    artifact_path=None,
                    reused_existing_artifact=False,
                )

            manifest = build_manifest(
                spec=spec,
                start=start,
                end=end_watermark,
                row_count=row_count,
                data_sha256=data_hasher.hexdigest(),
            )
            batch_id = create_batch_id(manifest)
            manifest["batch_id"] = batch_id

            manifest_path = staging_directory / "manifest.json"
            manifest_path.write_text(
                json.dumps(
                    manifest,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )

            destination = (
                self.output_root
                / "source=postgresql"
                / f"dataset={spec.name}"
                / f"batch_id={batch_id}"
            )
            destination.parent.mkdir(parents=True, exist_ok=True)

            reused_existing = False

            if destination.exists():
                verify_existing_artifact(destination, manifest)
                shutil.rmtree(staging_directory)
                reused_existing = True
            else:
                os.replace(staging_directory, destination)

            self.state_store.save(spec.name, end_watermark)

            return ExtractionResult(
                dataset=spec.name,
                row_count=row_count,
                start_watermark=start,
                end_watermark=end_watermark,
                batch_id=batch_id,
                artifact_path=destination,
                reused_existing_artifact=reused_existing,
            )
        except Exception:
            if staging_directory.exists():
                shutil.rmtree(staging_directory)

            raise


def normalise_value(value: object) -> object:
    """Convert source values into deterministic JSON representations."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ExtractionError("source datetimes must be timezone-aware")

        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, Decimal):
        return format(value, "f")

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    raise ExtractionError(f"unsupported source value type: {type(value).__name__}")


def encode_record(row: Mapping[str, object]) -> bytes:
    """Encode one source row as canonical newline-delimited JSON."""
    normalised = {key: normalise_value(value) for key, value in row.items()}
    document = json.dumps(
        normalised,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )

    return f"{document}\n".encode()


def build_manifest(
    spec: DatasetSpec,
    start: Watermark,
    end: Watermark,
    row_count: int,
    data_sha256: str,
) -> dict[str, object]:
    """Build deterministic metadata for one immutable batch."""
    return {
        "manifest_version": 1,
        "dataset": spec.name,
        "source": {
            "type": "postgresql",
            "schema": spec.schema,
            "table": spec.table,
        },
        "contract_version": spec.contract_version,
        "start_watermark": start.to_dict(),
        "end_watermark": end.to_dict(),
        "row_count": row_count,
        "data_file": "data.jsonl",
        "data_sha256": data_sha256,
    }


def create_batch_id(manifest: Mapping[str, object]) -> str:
    """Generate a deterministic identity from batch content metadata."""
    encoded_manifest = json.dumps(
        manifest,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()

    return hashlib.sha256(encoded_manifest).hexdigest()[:24]


def verify_existing_artifact(
    destination: Path,
    expected_manifest: Mapping[str, object],
) -> None:
    """Verify an existing deterministic batch before reusing it."""
    manifest_path = destination / "manifest.json"
    data_path = destination / "data.jsonl"

    try:
        existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExtractionError(
            f"existing batch manifest is unreadable: {destination}"
        ) from exc

    if existing_manifest != expected_manifest:
        raise ExtractionError(f"existing batch manifest does not match: {destination}")

    expected_checksum = expected_manifest.get("data_sha256")

    if not isinstance(expected_checksum, str):
        raise ExtractionError("expected manifest checksum is invalid")

    actual_checksum = sha256_file(data_path)

    if actual_checksum != expected_checksum:
        raise ExtractionError(
            f"existing batch data checksum does not match: {destination}"
        )


def sha256_file(path: Path) -> str:
    """Calculate the SHA-256 checksum of a file."""
    hasher = hashlib.sha256()

    try:
        with path.open("rb") as source_file:
            for chunk in iter(
                lambda: source_file.read(1024 * 1024),
                b"",
            ):
                hasher.update(chunk)
    except OSError as exc:
        raise ExtractionError(f"could not checksum batch data: {path}") from exc

    return hasher.hexdigest()
