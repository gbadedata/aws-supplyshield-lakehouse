"""Tests for executable SupplyShield data contracts."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml

from supplyshield.validation.contracts import (
    ContractLoadError,
    load_contract,
    load_contracts,
    main,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_DIRECTORY = REPOSITORY_ROOT / "quality" / "contracts"


def read_contract_document(filename: str) -> dict[str, Any]:
    """Read a repository contract as a mutable test document."""
    path = CONTRACT_DIRECTORY / filename

    with path.open(encoding="utf-8") as contract_file:
        document = yaml.safe_load(contract_file)

    assert isinstance(document, dict)
    return document


def write_contract(
    directory: Path,
    filename: str,
    document: dict[str, Any],
) -> Path:
    """Write a YAML contract fixture."""
    path = directory / filename
    path.write_text(
        yaml.safe_dump(document, sort_keys=False),
        encoding="utf-8",
    )
    return path


def test_all_repository_contracts_are_valid() -> None:
    """Every committed source contract must pass executable validation."""
    contracts = load_contracts(CONTRACT_DIRECTORY)

    assert set(contracts) == {
        "inventory",
        "order_lines",
        "orders",
        "products",
        "supplier_shipments",
    }

    for contract in contracts.values():
        assert set(contract.primary_key).issubset(contract.fields)


def test_load_contract_rejects_invalid_yaml(tmp_path: Path) -> None:
    """Malformed YAML must fail before model validation."""
    path = tmp_path / "broken.yaml"
    path.write_text("contract: [", encoding="utf-8")

    with pytest.raises(ContractLoadError, match="invalid YAML"):
        load_contract(path)


def test_load_contract_rejects_non_mapping_root(
    tmp_path: Path,
) -> None:
    """A contract document must use a mapping at its root."""
    path = tmp_path / "list.yaml"
    path.write_text("- contract\n- source\n", encoding="utf-8")

    with pytest.raises(
        ContractLoadError,
        match="contract root must be a mapping",
    ):
        load_contract(path)


def test_missing_primary_key_field_is_rejected(
    tmp_path: Path,
) -> None:
    """Primary keys must reference declared source fields."""
    document = read_contract_document("orders-v1.yaml")
    document["primary_key"] = ["missing_order_id"]

    path = write_contract(tmp_path, "orders.yaml", document)

    with pytest.raises(
        ContractLoadError,
        match="primary key fields are not defined",
    ):
        load_contract(path)


def test_missing_watermark_field_is_rejected(
    tmp_path: Path,
) -> None:
    """Incremental watermark columns must exist in the source schema."""
    document = read_contract_document("orders-v1.yaml")
    document["source"]["watermark_column"] = "missing_updated_at"

    path = write_contract(tmp_path, "orders.yaml", document)

    with pytest.raises(
        ContractLoadError,
        match="watermark field is not defined",
    ):
        load_contract(path)


def test_missing_scd_tracked_field_is_rejected(
    tmp_path: Path,
) -> None:
    """SCD configuration must reference declared source fields."""
    document = read_contract_document("products-v1.yaml")
    document["slowly_changing_dimension"]["tracked_fields"].append("missing_attribute")

    path = write_contract(tmp_path, "products.yaml", document)

    with pytest.raises(
        ContractLoadError,
        match="SCD tracked fields are not defined",
    ):
        load_contract(path)


def test_decimal_field_requires_precision_and_scale(
    tmp_path: Path,
) -> None:
    """Decimal contracts must declare precision and scale."""
    document = read_contract_document("products-v1.yaml")
    del document["fields"]["standard_price"]["precision"]

    path = write_contract(tmp_path, "products.yaml", document)

    with pytest.raises(
        ContractLoadError,
        match="decimal fields require precision and scale",
    ):
        load_contract(path)


def test_unknown_contract_attribute_is_rejected(
    tmp_path: Path,
) -> None:
    """Undocumented attributes must not be silently accepted."""
    document = read_contract_document("orders-v1.yaml")
    document["fields"]["order_id"]["undocumented_rule"] = True

    path = write_contract(tmp_path, "orders.yaml", document)

    with pytest.raises(ContractLoadError, match="Extra inputs"):
        load_contract(path)


def test_duplicate_contract_names_are_rejected(
    tmp_path: Path,
) -> None:
    """A registry cannot contain two contracts with the same name."""
    orders = read_contract_document("orders-v1.yaml")
    duplicate = deepcopy(orders)

    write_contract(tmp_path, "orders-v1.yaml", orders)
    write_contract(tmp_path, "orders-v2.yaml", duplicate)

    with pytest.raises(
        ContractLoadError,
        match="duplicate contract name: orders",
    ):
        load_contracts(tmp_path)


def test_missing_contract_directory_is_rejected(
    tmp_path: Path,
) -> None:
    """Validation must fail when the configured directory is absent."""
    missing_directory = tmp_path / "missing"

    with pytest.raises(
        ContractLoadError,
        match="contract directory does not exist",
    ):
        load_contracts(missing_directory)


def test_empty_contract_directory_is_rejected(
    tmp_path: Path,
) -> None:
    """Validation must fail when no contracts exist."""
    with pytest.raises(
        ContractLoadError,
        match="no YAML contracts found",
    ):
        load_contracts(tmp_path)


def test_cli_validates_repository_contracts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command-line validator reports successful contracts."""
    exit_code = main([str(CONTRACT_DIRECTORY)])
    output = capsys.readouterr()

    assert exit_code == 0
    assert "validated 5 contracts" in output.out
    assert output.err == ""


def test_cli_returns_failure_for_missing_directory(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command-line validator returns a failure status."""
    exit_code = main([str(tmp_path / "missing")])
    output = capsys.readouterr()

    assert exit_code == 1
    assert "Contract validation failed" in output.err


def test_repository_contracts_contain_required_business_fields() -> None:
    """Contracts must include fields required by the approved data model."""
    contracts = load_contracts(CONTRACT_DIRECTORY)

    expected_fields = {
        "orders": {
            "order_id",
            "customer_id",
            "order_status",
            "order_timestamp",
            "currency",
            "updated_at",
        },
        "order_lines": {
            "order_id",
            "order_line_id",
            "product_id",
            "ordered_quantity",
            "unit_price",
            "discount_amount",
            "tax_amount",
            "updated_at",
        },
        "inventory": {
            "warehouse_id",
            "product_id",
            "snapshot_timestamp",
            "quantity_on_hand",
            "quantity_reserved",
            "quantity_damaged",
        },
        "products": {
            "product_id",
            "product_name",
            "category",
            "brand",
            "standard_price",
            "currency",
            "product_status",
            "updated_at",
        },
        "supplier_shipments": {
            "shipment_id",
            "shipment_line_id",
            "supplier_id",
            "product_id",
            "shipped_quantity",
            "received_quantity",
            "expected_delivery_timestamp",
            "actual_delivery_timestamp",
            "updated_at",
        },
    }

    for contract_name, required_fields in expected_fields.items():
        actual_fields = set(contracts[contract_name].fields)

        assert required_fields.issubset(actual_fields), (
            f"{contract_name} is missing required business fields: "
            f"{sorted(required_fields - actual_fields)}"
        )
