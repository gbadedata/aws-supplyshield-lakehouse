"""Command-line interface for PostgreSQL incremental extraction."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Sequence
from pathlib import Path

from psycopg.conninfo import make_conninfo

from supplyshield.ingestion.extractor import IncrementalExtractor
from supplyshield.ingestion.postgres_reader import PostgresRowReader
from supplyshield.ingestion.specs import DATASET_SPECS
from supplyshield.ingestion.state import JsonWatermarkStore


def build_conninfo() -> str:
    """Build a PostgreSQL connection string from environment variables."""
    return make_conninfo(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5433"),
        dbname=os.getenv(
            "POSTGRES_DB",
            "supplyshield_orders",
        ),
        user=os.getenv("POSTGRES_USER", "supplyshield"),
        password=os.getenv(
            "POSTGRES_PASSWORD",
            "supplyshield_local_only",
        ),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Execute one or all configured PostgreSQL extractions."""
    parser = argparse.ArgumentParser(
        description="Extract PostgreSQL source changes into raw JSONL."
    )
    parser.add_argument(
        "--dataset",
        choices=("all", *sorted(DATASET_SPECS)),
        default="all",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("tmp/raw"),
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path("tmp/state/postgres-watermarks.json"),
    )
    parser.add_argument(
        "--fetch-size",
        type=int,
        default=1_000,
    )
    arguments = parser.parse_args(argv)

    selected_names = (
        sorted(DATASET_SPECS) if arguments.dataset == "all" else [arguments.dataset]
    )

    reader = PostgresRowReader(
        conninfo=build_conninfo(),
        fetch_size=arguments.fetch_size,
    )
    state_store = JsonWatermarkStore(arguments.state_file)
    extractor = IncrementalExtractor(
        output_root=arguments.output_root,
        state_store=state_store,
    )

    for dataset_name in selected_names:
        result = extractor.extract(
            DATASET_SPECS[dataset_name],
            reader,
        )
        print(json.dumps(result.to_dict(), sort_keys=True))

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
