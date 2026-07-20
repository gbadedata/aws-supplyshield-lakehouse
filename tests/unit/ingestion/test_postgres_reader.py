"""Tests for the PostgreSQL incremental reader boundary."""

from datetime import UTC, datetime

from supplyshield.ingestion.postgres_reader import PostgresRowReader
from supplyshield.ingestion.specs import ORDERS_SPEC
from supplyshield.ingestion.watermarks import Watermark


class FakeCursor:
    """Minimal cursor implementing batched source reads."""

    def __init__(self) -> None:
        self.execute_parameters = None
        self.batches = [
            [
                {
                    "order_id": "ORD-1002",
                    "updated_at": datetime(
                        2026,
                        7,
                        2,
                        10,
                        0,
                        tzinfo=UTC,
                    ),
                }
            ],
            [],
        ]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        del exc_type
        del exc
        del traceback
        return False

    def execute(self, query, parameters) -> None:
        del query
        self.execute_parameters = parameters

    def fetchmany(self, size: int):
        assert size == 100
        return self.batches.pop(0)


class FakeTransaction:
    """Minimal transaction context."""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        del exc_type
        del exc
        del traceback
        return False


class FakeConnection:
    """Minimal connection used to verify reader behaviour."""

    def __init__(self) -> None:
        self.cursor_instance = FakeCursor()
        self.transaction_statement = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        del exc_type
        del exc
        del traceback
        return False

    def transaction(self):
        return FakeTransaction()

    def execute(self, statement: str) -> None:
        self.transaction_statement = statement

    def cursor(self):
        return self.cursor_instance


def test_reader_uses_compound_boundary_and_repeatable_read() -> None:
    """The reader must preserve ordering and snapshot consistency."""
    connection = FakeConnection()

    def connect_factory(conninfo, row_factory):
        assert conninfo == "postgresql://example"
        assert row_factory is not None
        return connection

    start = Watermark(
        datetime(2026, 7, 1, 18, 20, tzinfo=UTC),
        ("ORD-1005",),
    )
    reader = PostgresRowReader(
        conninfo="postgresql://example",
        fetch_size=100,
        connect_factory=connect_factory,
    )

    rows = list(reader.read_rows(ORDERS_SPEC, start))

    assert len(rows) == 1
    assert connection.cursor_instance.execute_parameters == (
        start.updated_at,
        "ORD-1005",
    )
    assert connection.transaction_statement == (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    )
