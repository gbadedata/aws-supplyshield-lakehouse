"""Tests for deterministic analytical surrogate keys."""

import hashlib

import pytest

from supplyshield.transformations.keys import (
    SurrogateKeyError,
    deterministic_surrogate_key,
)


def test_documented_product_example_uses_canonical_hash() -> None:
    """Ordinary components follow the documented pipe identity."""
    expected = hashlib.sha256(b"product|product-api|P10027").hexdigest()
    actual = deterministic_surrogate_key(
        entity_type="product",
        source_system="product-api",
        business_key="P10027",
    )
    assert actual == expected
    assert len(actual) == 64


def test_composite_business_key_is_stable() -> None:
    """Composite fact identities are deterministic."""
    first = deterministic_surrogate_key(
        entity_type="order_line",
        source_system="postgresql",
        business_key=("ORD-1001", "LINE-001"),
    )
    second = deterministic_surrogate_key(
        entity_type="order_line",
        source_system="postgresql",
        business_key=("ORD-1001", "LINE-001"),
    )
    assert first == second


def test_identity_component_change_changes_key() -> None:
    """Entity, source and business identity all affect the digest."""
    original = deterministic_surrogate_key(
        entity_type="product",
        source_system="postgresql",
        business_key="PROD-001",
    )
    changed = deterministic_surrogate_key(
        entity_type="product",
        source_system="postgresql",
        business_key="PROD-002",
    )
    assert changed != original


def test_separator_escaping_prevents_component_collision() -> None:
    """Embedded separators cannot collapse distinct identities."""
    combined = deterministic_surrogate_key(
        entity_type="entity",
        source_system="source",
        business_key=("A|B", "C"),
    )
    shifted = deterministic_surrogate_key(
        entity_type="entity",
        source_system="source",
        business_key=("A", "B|C"),
    )
    assert combined != shifted


@pytest.mark.parametrize("business_key", ["", ()])
def test_empty_business_identity_is_rejected(
    business_key: str | tuple[str, ...],
) -> None:
    """Surrogate keys require stable business identity."""
    with pytest.raises(
        SurrogateKeyError,
        match=r"business_key|non-empty",
    ):
        deterministic_surrogate_key(
            entity_type="product",
            source_system="postgresql",
            business_key=business_key,
        )
