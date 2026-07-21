"""Deterministic dim_date transformation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from supplyshield.transformations.admission import CuratedInputBundle
from supplyshield.transformations.keys import deterministic_surrogate_key

_MONTH_NAMES = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_DAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


class DateDimensionError(RuntimeError):
    """Raised when admitted timestamps cannot form dim_date."""


@dataclass(frozen=True, slots=True)
class DimDate:
    """One curated row at the calendar-date grain."""

    date_key: str
    calendar_date: date
    calendar_year: int
    calendar_quarter: int
    calendar_month: int
    calendar_month_name: str
    day_of_month: int
    iso_week: int
    iso_weekday: int
    day_name: str
    is_weekend: bool

    def to_dict(self) -> dict[str, object]:
        """Return a canonical JSON-compatible representation."""
        return {
            "date_key": self.date_key,
            "calendar_date": self.calendar_date.isoformat(),
            "calendar_year": self.calendar_year,
            "calendar_quarter": self.calendar_quarter,
            "calendar_month": self.calendar_month,
            "calendar_month_name": self.calendar_month_name,
            "day_of_month": self.day_of_month,
            "iso_week": self.iso_week,
            "iso_weekday": self.iso_weekday,
            "day_name": self.day_name,
            "is_weekend": self.is_weekend,
        }


def build_dim_dates(bundle: CuratedInputBundle) -> tuple[DimDate, ...]:
    """Build one deterministic date row per admitted UTC order date."""
    unique_dates: set[date] = set()

    for position, order in enumerate(bundle.orders.records, start=1):
        timestamp = _required_utc_timestamp(
            order,
            "order_timestamp",
            position=position,
        )
        unique_dates.add(timestamp.date())

    return tuple(
        _build_date_row(calendar_date) for calendar_date in sorted(unique_dates)
    )


def _build_date_row(calendar_date: date) -> DimDate:
    """Build one locale-independent date-dimension row."""
    iso_calendar = calendar_date.isocalendar()
    iso_weekday = iso_calendar.weekday

    return DimDate(
        date_key=deterministic_surrogate_key(
            entity_type="date",
            source_system="calendar",
            business_key=calendar_date.isoformat(),
        ),
        calendar_date=calendar_date,
        calendar_year=calendar_date.year,
        calendar_quarter=((calendar_date.month - 1) // 3) + 1,
        calendar_month=calendar_date.month,
        calendar_month_name=_MONTH_NAMES[calendar_date.month],
        day_of_month=calendar_date.day,
        iso_week=iso_calendar.week,
        iso_weekday=iso_weekday,
        day_name=_DAY_NAMES[iso_weekday - 1],
        is_weekend=iso_weekday >= 6,
    )


def _required_utc_timestamp(
    record: dict[str, Any],
    field_name: str,
    *,
    position: int,
) -> datetime:
    """Read a timezone-aware ISO timestamp and normalise it to UTC."""
    value = record.get(field_name)

    if not isinstance(value, str) or not value:
        raise DateDimensionError(f"orders record {position} has invalid {field_name}")

    canonical = f"{value[:-1]}+00:00" if value.endswith("Z") else value

    try:
        parsed = datetime.fromisoformat(canonical)
    except ValueError as error:
        raise DateDimensionError(
            f"orders record {position} has invalid {field_name}"
        ) from error

    if parsed.tzinfo is None:
        raise DateDimensionError(
            f"orders record {position} has timezone-naive {field_name}"
        )

    return parsed.astimezone(UTC)
