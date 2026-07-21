"""Command-line interface for curated order-mart transformation."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from supplyshield.transformations.admission import (
    PromotionNotEligibleError,
    TransformationAdmissionError,
)
from supplyshield.transformations.dates import (
    DateDimensionError,
)
from supplyshield.transformations.order_lines import (
    TransformationDataError,
)
from supplyshield.transformations.publisher import (
    CuratedPublicationError,
)
from supplyshield.transformations.runner import (
    run_curated_transformation_for_artifacts,
)

EXIT_SUCCESS = 0
EXIT_OPERATIONAL_ERROR = 1

_OPERATIONAL_ERRORS = (
    PromotionNotEligibleError,
    TransformationAdmissionError,
    TransformationDataError,
    DateDimensionError,
    CuratedPublicationError,
    ValueError,
    OSError,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the curated-transformation CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Verify a passed reconciliation, transform its exact "
            "quality inputs, and publish curated order marts."
        )
    )
    parser.add_argument(
        "--reconciliation-path",
        type=Path,
        required=True,
        help=("Published reconciliation artifact directory."),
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
        default=Path(".local/curated"),
        help=("Root directory for immutable curated publications."),
    )

    return parser


def main(
    argv: Sequence[str] | None = None,
) -> int:
    """Run curated transformation and return a process exit code."""
    arguments = build_parser().parse_args(argv)

    try:
        outcome = run_curated_transformation_for_artifacts(
            reconciliation_path=(arguments.reconciliation_path),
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

    return EXIT_SUCCESS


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
