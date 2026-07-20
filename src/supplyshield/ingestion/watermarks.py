"""Compound watermark representation for incremental extraction."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


class WatermarkError(ValueError):
    """Raised when watermark data is invalid."""


@dataclass(frozen=True)
class Watermark:
    """Incremental boundary formed from timestamp and business keys."""

    updated_at: datetime
    keys: tuple[str, ...]

    def __post_init__(self) -> None:
        """Require a valid UTC timestamp and compound-key boundary."""
        if self.updated_at.tzinfo is None:
            raise WatermarkError("watermark timestamp must be timezone-aware")

        if not self.keys:
            raise WatermarkError("watermark must contain at least one key")

        normalised = self.updated_at.astimezone(UTC)
        object.__setattr__(self, "updated_at", normalised)

        initial_timestamp = datetime(
            1970,
            1,
            1,
            tzinfo=UTC,
        )
        is_initial = normalised == initial_timestamp and all(
            key == "" for key in self.keys
        )

        if any(key == "" for key in self.keys) and not is_initial:
            raise WatermarkError("non-initial watermark keys cannot be empty")

    @classmethod
    def initial(cls, key_count: int) -> Watermark:
        """Return the boundary used before the first extraction."""
        if key_count < 1:
            raise WatermarkError("key_count must be at least one")

        return cls(
            updated_at=datetime(
                1970,
                1,
                1,
                tzinfo=UTC,
            ),
            keys=tuple("" for _ in range(key_count)),
        )

    @classmethod
    def from_dict(
        cls,
        document: Mapping[str, Any],
        key_count: int,
    ) -> Watermark:
        """Create a watermark from persisted JSON data."""
        timestamp_value = document.get("updated_at")
        keys_value = document.get("keys")

        if not isinstance(timestamp_value, str):
            raise WatermarkError("watermark updated_at must be a string")

        if not isinstance(keys_value, list):
            raise WatermarkError("watermark keys must be a list")

        if len(keys_value) != key_count:
            raise WatermarkError(
                f"expected {key_count} watermark keys, found {len(keys_value)}"
            )

        if not all(isinstance(key, str) for key in keys_value):
            raise WatermarkError("watermark keys must contain strings")

        try:
            timestamp = datetime.fromisoformat(timestamp_value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise WatermarkError(
                f"invalid watermark timestamp: {timestamp_value}"
            ) from exc

        return cls(timestamp, tuple(keys_value))

    @classmethod
    def from_row(
        cls,
        row: Mapping[str, object],
        key_columns: tuple[str, ...],
    ) -> Watermark:
        """Build a watermark from an extracted source row."""
        updated_at = row.get("updated_at")

        if not isinstance(updated_at, datetime):
            raise WatermarkError("source row updated_at must be a datetime")

        key_values: list[str] = []

        for column in key_columns:
            value = row.get(column)

            if value is None:
                raise WatermarkError(f"source row key cannot be null: {column}")

            key_values.append(str(value))

        return cls(updated_at, tuple(key_values))

    @property
    def sort_key(self) -> tuple[datetime, tuple[str, ...]]:
        """Return a safely comparable compound-watermark key."""
        return self.updated_at, self.keys

    @property
    def boundary_values(self) -> tuple[object, ...]:
        """Return parameters in SQL compound-boundary order."""
        return self.updated_at, *self.keys

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable representation."""
        timestamp = self.updated_at.isoformat().replace("+00:00", "Z")

        return {
            "updated_at": timestamp,
            "keys": list(self.keys),
        }
