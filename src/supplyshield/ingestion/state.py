"""Atomic local persistence for incremental extraction state."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from supplyshield.ingestion.watermarks import Watermark, WatermarkError


class StateStoreError(RuntimeError):
    """Raised when extraction state cannot be read or written safely."""


class JsonWatermarkStore:
    """Persist independent dataset watermarks in one JSON document."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self, dataset: str, key_count: int) -> Watermark:
        """Load a dataset watermark or return its initial boundary."""
        document = self._read_document()
        datasets = document["datasets"]
        dataset_state = datasets.get(dataset)

        if dataset_state is None:
            return Watermark.initial(key_count)

        if not isinstance(dataset_state, dict):
            raise StateStoreError(f"invalid state for dataset: {dataset}")

        try:
            return Watermark.from_dict(dataset_state, key_count)
        except WatermarkError as exc:
            raise StateStoreError(
                f"invalid watermark state for {dataset}: {exc}"
            ) from exc

    def save(self, dataset: str, watermark: Watermark) -> None:
        """Atomically persist a dataset watermark."""
        document = self._read_document()
        document["datasets"][dataset] = watermark.to_dict()

        self.path.parent.mkdir(parents=True, exist_ok=True)

        temporary_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                json.dump(
                    document,
                    temporary_file,
                    indent=2,
                    sort_keys=True,
                )
                temporary_file.write("\n")
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(temporary_path, self.path)
        except OSError as exc:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

            raise StateStoreError(f"could not persist extraction state: {exc}") from exc

    def _read_document(self) -> dict[str, Any]:
        """Read and validate the state-document envelope."""
        if not self.path.exists():
            return {
                "version": 1,
                "datasets": {},
            }

        try:
            with self.path.open(encoding="utf-8") as state_file:
                document = json.load(state_file)
        except (OSError, json.JSONDecodeError) as exc:
            raise StateStoreError(f"could not read extraction state: {exc}") from exc

        if not isinstance(document, dict):
            raise StateStoreError("state document must be a mapping")

        if document.get("version") != 1:
            raise StateStoreError("unsupported state document version")

        datasets = document.get("datasets")

        if not isinstance(datasets, dict):
            raise StateStoreError("state document datasets must be a mapping")

        return document
