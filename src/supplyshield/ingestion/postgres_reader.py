"""Consistent incremental reads from PostgreSQL."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Any, cast

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from supplyshield.ingestion.specs import DatasetSpec
from supplyshield.ingestion.watermarks import Watermark


class PostgresRowReader:
    """Read ordered source rows after a compound watermark."""

    def __init__(
        self,
        conninfo: str,
        fetch_size: int = 1_000,
        connect_factory: Callable[..., Any] = psycopg.connect,
    ) -> None:
        if fetch_size < 1:
            raise ValueError("fetch_size must be at least one")

        self.conninfo = conninfo
        self.fetch_size = fetch_size
        self.connect_factory = connect_factory

    def read_rows(
        self,
        spec: DatasetSpec,
        start: Watermark,
    ) -> Iterator[Mapping[str, object]]:
        """Yield rows from one repeatable-read snapshot."""
        query = build_incremental_query(spec)

        with (
            self.connect_factory(
                self.conninfo,
                row_factory=dict_row,
            ) as connection,
            connection.transaction(),
        ):
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )

            with connection.cursor() as cursor:
                cursor.execute(query, start.boundary_values)

                while True:
                    rows = cursor.fetchmany(self.fetch_size)

                    if not rows:
                        break

                    for row in rows:
                        yield cast(Mapping[str, object], row)


def build_incremental_query(spec: DatasetSpec) -> sql.Composed:
    """Build a safely quoted compound-watermark extraction query."""
    selected_columns = sql.SQL(", ").join(
        sql.Identifier(column) for column in spec.columns
    )
    boundary_columns = sql.SQL(", ").join(
        sql.Identifier(column) for column in spec.boundary_columns
    )
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in spec.boundary_columns)

    return sql.SQL(
        """
        SELECT {selected_columns}
        FROM {schema}.{table}
        WHERE ({boundary_columns}) > ({placeholders})
        ORDER BY {boundary_columns}
        """
    ).format(
        selected_columns=selected_columns,
        schema=sql.Identifier(spec.schema),
        table=sql.Identifier(spec.table),
        boundary_columns=boundary_columns,
        placeholders=placeholders,
    )
