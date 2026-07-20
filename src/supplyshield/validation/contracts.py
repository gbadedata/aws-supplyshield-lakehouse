"""Load and validate SupplyShield YAML data contracts."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from supplyshield.validation.models import DataContract


class ContractLoadError(ValueError):
    """Raised when a contract cannot be loaded or validated."""


def _read_yaml(path: Path) -> dict[str, Any]:
    """Read one YAML document and require a mapping at its root."""
    try:
        with path.open(encoding="utf-8") as contract_file:
            document = yaml.safe_load(contract_file)
    except OSError as exc:
        raise ContractLoadError(f"could not read contract {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ContractLoadError(f"invalid YAML in contract {path}: {exc}") from exc

    if not isinstance(document, dict):
        raise ContractLoadError(f"contract root must be a mapping: {path}")

    return document


def load_contract(path: Path) -> DataContract:
    """Load and validate one YAML data contract."""
    document = _read_yaml(path)

    try:
        return DataContract.model_validate(document)
    except ValidationError as exc:
        raise ContractLoadError(
            f"contract validation failed for {path}:\n{exc}"
        ) from exc


def load_contracts(directory: Path) -> dict[str, DataContract]:
    """Load all YAML contracts from a directory."""
    if not directory.is_dir():
        raise ContractLoadError(f"contract directory does not exist: {directory}")

    paths = sorted(directory.glob("*.yaml"))

    if not paths:
        raise ContractLoadError(f"no YAML contracts found in: {directory}")

    contracts: dict[str, DataContract] = {}

    for path in paths:
        contract = load_contract(path)
        contract_name = contract.contract.name

        if contract_name in contracts:
            raise ContractLoadError(f"duplicate contract name: {contract_name}")

        contracts[contract_name] = contract

    return contracts


def main(argv: Sequence[str] | None = None) -> int:
    """Validate a directory of contracts from the command line."""
    parser = argparse.ArgumentParser(
        description="Validate SupplyShield YAML data contracts."
    )
    parser.add_argument(
        "contract_directory",
        type=Path,
        nargs="?",
        default=Path("quality/contracts"),
    )
    arguments = parser.parse_args(argv)

    try:
        contracts = load_contracts(arguments.contract_directory)
    except ContractLoadError as exc:
        print(f"Contract validation failed: {exc}", file=sys.stderr)
        return 1

    for contract_name, contract in sorted(contracts.items()):
        print(
            f"validated {contract_name} "
            f"v{contract.contract.version} "
            f"owner={contract.contract.owner}"
        )

    print(f"validated {len(contracts)} contracts")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
