"""Source dataset specifications for PostgreSQL extraction."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DatasetSpec:
    """Configuration required to incrementally extract one source table."""

    name: str
    schema: str
    table: str
    columns: tuple[str, ...]
    key_columns: tuple[str, ...]
    contract_version: int

    def __post_init__(self) -> None:
        """Reject incomplete or internally inconsistent specifications."""
        if not self.name:
            raise ValueError("dataset name cannot be empty")

        if "updated_at" not in self.columns:
            raise ValueError("dataset columns must include updated_at")

        if not self.key_columns:
            raise ValueError("dataset must define at least one key column")

        missing_keys = sorted(set(self.key_columns) - set(self.columns))

        if missing_keys:
            missing = ", ".join(missing_keys)
            raise ValueError(f"key columns are not selected: {missing}")

    @property
    def boundary_columns(self) -> tuple[str, ...]:
        """Return the ordered compound-watermark columns."""
        return ("updated_at", *self.key_columns)


ORDERS_SPEC = DatasetSpec(
    name="orders",
    schema="commerce",
    table="orders",
    columns=(
        "order_id",
        "customer_id",
        "order_status",
        "order_timestamp",
        "currency",
        "updated_at",
    ),
    key_columns=("order_id",),
    contract_version=1,
)

ORDER_LINES_SPEC = DatasetSpec(
    name="order_lines",
    schema="commerce",
    table="order_lines",
    columns=(
        "order_id",
        "order_line_id",
        "product_id",
        "ordered_quantity",
        "unit_price",
        "discount_amount",
        "tax_amount",
        "updated_at",
    ),
    key_columns=("order_id", "order_line_id"),
    contract_version=1,
)

DATASET_SPECS = {
    ORDERS_SPEC.name: ORDERS_SPEC,
    ORDER_LINES_SPEC.name: ORDER_LINES_SPEC,
}
