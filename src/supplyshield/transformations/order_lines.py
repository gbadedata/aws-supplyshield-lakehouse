"""Deterministic transformation of accepted order-line records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.keys import deterministic_surrogate_key

_MONEY_QUANTUM = Decimal("0.01")
_SOURCE_SYSTEM = "postgresql"


class TransformationDataError(RuntimeError):
    """Raised when admitted records cannot form a valid curated row."""


@dataclass(frozen=True, slots=True)
class FactOrderLine:
    """One curated row at the order-line grain."""

    order_line_key: str
    order_id: str
    order_line_id: str
    product_key: str
    order_date_key: str
    customer_id: str
    ordered_quantity: int
    unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    net_amount: Decimal
    order_status: str

    def to_dict(self) -> dict[str, object]:
        """Return a canonical JSON-compatible representation."""
        return {
            "order_line_key": self.order_line_key,
            "order_id": self.order_id,
            "order_line_id": self.order_line_id,
            "product_key": self.product_key,
            "order_date_key": self.order_date_key,
            "customer_id": self.customer_id,
            "ordered_quantity": self.ordered_quantity,
            "unit_price": _format_money(self.unit_price),
            "gross_amount": _format_money(self.gross_amount),
            "discount_amount": _format_money(self.discount_amount),
            "tax_amount": _format_money(self.tax_amount),
            "net_amount": _format_money(self.net_amount),
            "order_status": self.order_status,
        }


def build_fact_order_lines(
    bundle: CuratedInputBundle,
) -> tuple[FactOrderLine, ...]:
    """Join admitted orders to lines and create deterministic facts."""
    orders = _index_orders(bundle.orders.records)
    facts: list[FactOrderLine] = []
    fact_keys: set[str] = set()

    for position, line in enumerate(bundle.order_lines.records, start=1):
        order_id = _required_string(
            line, "order_id", dataset="order_lines", position=position
        )
        order_line_id = _required_string(
            line, "order_line_id", dataset="order_lines", position=position
        )
        product_id = _required_string(
            line, "product_id", dataset="order_lines", position=position
        )
        ordered_quantity = _required_positive_integer(
            line, "ordered_quantity", dataset="order_lines", position=position
        )
        unit_price = _required_money(
            line, "unit_price", dataset="order_lines", position=position
        )
        discount_amount = _required_money(
            line, "discount_amount", dataset="order_lines", position=position
        )
        tax_amount = _required_money(
            line, "tax_amount", dataset="order_lines", position=position
        )

        order = orders.get(order_id)
        if order is None:
            raise TransformationDataError(
                f"admitted order line has no admitted parent order: {order_id}"
            )

        customer_id = _required_string(
            order, "customer_id", dataset="orders", position=order["_position"]
        )
        order_status = _required_string(
            order, "order_status", dataset="orders", position=order["_position"]
        )
        order_timestamp = _required_timestamp(
            order,
            "order_timestamp",
            dataset="orders",
            position=order["_position"],
        )
        order_date = order_timestamp.date()

        order_line_key = deterministic_surrogate_key(
            entity_type="order_line",
            source_system=_SOURCE_SYSTEM,
            business_key=(order_id, order_line_id),
        )
        if order_line_key in fact_keys:
            raise TransformationDataError(
                f"duplicate fact_order_line grain: {order_id}/{order_line_id}"
            )
        fact_keys.add(order_line_key)

        gross_amount = _money(unit_price * ordered_quantity)
        net_amount = _money(gross_amount - discount_amount + tax_amount)

        facts.append(
            FactOrderLine(
                order_line_key=order_line_key,
                order_id=order_id,
                order_line_id=order_line_id,
                product_key=deterministic_surrogate_key(
                    entity_type="product",
                    source_system=_SOURCE_SYSTEM,
                    business_key=product_id,
                ),
                order_date_key=_date_key(order_date),
                customer_id=customer_id,
                ordered_quantity=ordered_quantity,
                unit_price=unit_price,
                gross_amount=gross_amount,
                discount_amount=discount_amount,
                tax_amount=tax_amount,
                net_amount=net_amount,
                order_status=order_status,
            )
        )

    return tuple(sorted(facts, key=lambda fact: (fact.order_id, fact.order_line_id)))


def _index_orders(
    records: tuple[dict[str, Any], ...],
) -> dict[str, dict[str, Any]]:
    """Index admitted parent orders and reject duplicate business keys."""
    indexed: dict[str, dict[str, Any]] = {}

    for position, record in enumerate(records, start=1):
        order_id = _required_string(
            record, "order_id", dataset="orders", position=position
        )
        if order_id in indexed:
            raise TransformationDataError(f"duplicate admitted order_id: {order_id}")
        indexed[order_id] = {**record, "_position": position}

    return indexed


def _date_key(value: date) -> str:
    """Create the deterministic surrogate key for a calendar date."""
    return deterministic_surrogate_key(
        entity_type="date",
        source_system="calendar",
        business_key=value.isoformat(),
    )


def _required_string(
    record: dict[str, Any],
    field_name: str,
    *,
    dataset: str,
    position: int,
) -> str:
    """Read one required non-empty string."""
    value = record.get(field_name)
    if not isinstance(value, str) or not value:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )
    return value


def _required_positive_integer(
    record: dict[str, Any],
    field_name: str,
    *,
    dataset: str,
    position: int,
) -> int:
    """Read a required positive integer while rejecting booleans."""
    value = record.get(field_name)
    if type(value) is not int or value < 1:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )
    return value


def _required_money(
    record: dict[str, Any],
    field_name: str,
    *,
    dataset: str,
    position: int,
) -> Decimal:
    """Read an exact non-negative two-decimal monetary string."""
    value = record.get(field_name)
    if not isinstance(value, str):
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )
    try:
        parsed = Decimal(value)
    except InvalidOperation as error:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        ) from error
    if not parsed.is_finite() or parsed < 0:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )
    decimal_tuple = parsed.as_tuple()
    exponent = decimal_tuple.exponent

    if not isinstance(exponent, int):
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )

    if exponent < -2:
        raise TransformationDataError(
            f"{dataset} record {position} has excessive scale for {field_name}"
        )
    if len(decimal_tuple.digits) > 18:
        raise TransformationDataError(
            f"{dataset} record {position} exceeds precision for {field_name}"
        )
    return _money(parsed)


def _required_timestamp(
    record: dict[str, Any],
    field_name: str,
    *,
    dataset: str,
    position: int,
) -> datetime:
    """Read a timezone-aware ISO timestamp and normalise it to UTC."""
    value = record.get(field_name)
    if not isinstance(value, str) or not value:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        )
    canonical = f"{value[:-1]}+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(canonical)
    except ValueError as error:
        raise TransformationDataError(
            f"{dataset} record {position} has invalid {field_name}"
        ) from error
    if parsed.tzinfo is None:
        raise TransformationDataError(
            f"{dataset} record {position} has timezone-naive {field_name}"
        )
    return parsed.astimezone(UTC)


def _money(value: Decimal) -> Decimal:
    """Normalise an exact monetary result to two decimal places."""
    return value.quantize(_MONEY_QUANTUM)


def _format_money(value: Decimal) -> str:
    """Format a monetary value with exactly two decimal places."""
    return format(value, ".2f")
