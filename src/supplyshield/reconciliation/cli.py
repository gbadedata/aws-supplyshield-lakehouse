"""Command-line interface for cross-dataset reconciliation."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from supplyshield.reconciliation.engine import (
    ReconciliationInputError,
)
from supplyshield.reconciliation.publisher import (
    ReconciliationPublicationError,
)
from supplyshield.reconciliation.quality_loader import (
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
)
from supplyshield.reconciliation.runner import (
    run_reconciliation_for_artifacts,
)

EXIT_SUCCESS = 0
EXIT_OPERATIONAL_ERROR = 1
EXIT_RECONCILIATION_FAILED = 2

_OPERATIONAL_ERRORS = (
    QualityArtifactVerificationError,
    QualityInputNotPassedError,
    ReconciliationInputError,
    ReconciliationPublicationError,
    OSError,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the reconciliation CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Verify quality artifacts, reconcile orders "
            "with order lines, and publish promotion evidence."
        )
    )
    parser.add_argument(
        "--orders-quality-path",
        type=Path,
        required=True,
        help=("Published orders quality artifact directory."),
    )
    parser.add_argument(
        "--order-lines-quality-path",
        type=Path,
        required=True,
        help=("Published order_lines quality artifact directory."),
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(".local/reconciliation"),
        help=("Root directory for reconciliation evidence."),
    )

    return parser


def main(
    argv: Sequence[str] | None = None,
) -> int:
    """Run the reconciliation CLI and return a process exit code."""
    arguments = build_parser().parse_args(argv)

    try:
        outcome = run_reconciliation_for_artifacts(
            orders_quality_path=(arguments.orders_quality_path),
            order_lines_quality_path=(arguments.order_lines_quality_path),
            output_root=arguments.output_root,
        )
    except _OPERATIONAL_ERRORS as error:
        _write_json(
            {
                "status": "error",
                "error_type": type(error).__name__,
                "message": str(error),
            },
            stream=sys.stderr,
        )
        return EXIT_OPERATIONAL_ERROR

    _write_json(
        outcome.to_dict(),
        stream=sys.stdout,
    )

    if outcome.passed:
        return EXIT_SUCCESS

    return EXIT_RECONCILIATION_FAILED


def _write_json(
    document: dict[str, object],
    *,
    stream: TextIO,
) -> None:
    """Write one deterministic JSON document."""
    stream.write(
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )


if __name__ == "__main__":
    raise SystemExit(main())
