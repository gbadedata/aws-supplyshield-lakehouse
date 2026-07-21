"""Deterministic analytical surrogate-key generation."""

from __future__ import annotations

import hashlib


class SurrogateKeyError(ValueError):
    """Raised when surrogate-key identity components are invalid."""


def deterministic_surrogate_key(
    *,
    entity_type: str,
    source_system: str,
    business_key: str | tuple[str, ...],
) -> str:
    """Hash a stable entity, source and business-key identity."""
    key_parts = (business_key,) if isinstance(business_key, str) else business_key
    components = (entity_type, source_system, *key_parts)

    if not key_parts:
        raise SurrogateKeyError("business_key must contain at least one component")

    for component in components:
        if not isinstance(component, str) or not component:
            raise SurrogateKeyError(
                "surrogate-key components must be non-empty strings"
            )

    canonical_identity = "|".join(
        _escape_component(component) for component in components
    )

    return hashlib.sha256(canonical_identity.encode("utf-8")).hexdigest()


def _escape_component(value: str) -> str:
    """Escape separators without changing ordinary documented examples."""
    return value.replace("\\", "\\\\").replace("|", "\\|")
