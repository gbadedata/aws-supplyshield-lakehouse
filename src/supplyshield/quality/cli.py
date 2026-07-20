"""Command-line boundary for raw-batch quality processing."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from supplyshield.quality.publisher import (
    QualityPublicationError,
)
from supplyshield.quality.runner import (
    RawBatchVerificationError,
    run_quality_for_artifact,
)

EXIT_SUCCESS = 0
EXIT_OPERATIONAL_ERROR = 1
EXIT_QUALITY_FAILED = 2


def _parse_observed_at(value: str) -> datetime:
    """Parse a timezone-aware ISO-8601 observation time."""
    candidate = f"{value[:-1]}+00:00" if value.endswith("Z") else value

    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "observed-at must be a valid ISO-8601 timestamp"
        ) from error

    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("observed-at must include a timezone")

    return parsed.astimezone(UTC)


def build_parser() -> argparse.ArgumentParser:
    """Build the raw-quality command-line parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Verify an immutable raw batch, apply its data "
            "contract and publish quality artifacts."
        )
    )

    parser.add_argument(
        "--artifact-path",
        type=Path,
        required=True,
        help=(
            "Path to a raw batch_id=<id> directory containing "
            "manifest.json and data.jsonl."
        ),
    )
    parser.add_argument(
        "--contracts-directory",
        type=Path,
        default=Path("quality/contracts"),
        help="Directory containing executable YAML contracts.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(".local/quality"),
        help="Root directory for published quality artifacts.",
    )
    parser.add_argument(
        "--observed-at",
        type=_parse_observed_at,
        default=None,
        help=(
            "Timezone-aware ISO-8601 quality observation time. "
            "Defaults to the current UTC time."
        ),
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run quality processing and return a promotion-safe exit code."""
    arguments = build_parser().parse_args(argv)

    observed_at: datetime = arguments.observed_at or datetime.now(UTC)

    try:
        outcome = run_quality_for_artifact(
            artifact_path=arguments.artifact_path,
            contracts_directory=(arguments.contracts_directory),
            output_root=arguments.output_root,
            observed_at=observed_at,
        )
    except (
        RawBatchVerificationError,
        QualityPublicationError,
        OSError,
    ) as error:
        print(
            json.dumps(
                {
                    "status": "error",
                    "error_type": type(error).__name__,
                    "message": str(error),
                },
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return EXIT_OPERATIONAL_ERROR

    document = outcome.to_dict()

    if outcome.skipped:
        document["status"] = "skipped"
    elif outcome.passed:
        document["status"] = "passed"
    else:
        document["status"] = "failed"

    print(json.dumps(document, sort_keys=True))

    if outcome.passed is False:
        return EXIT_QUALITY_FAILED

    return EXIT_SUCCESS


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
