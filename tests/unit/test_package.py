"""Tests for the SupplyShield package metadata."""

import supplyshield


def test_package_version() -> None:
    """The package must expose its current semantic version."""
    assert supplyshield.__version__ == "0.1.0"
