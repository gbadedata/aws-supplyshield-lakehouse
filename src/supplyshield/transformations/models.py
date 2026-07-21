"""Models for deterministic curated transformation results."""

from __future__ import annotations

import re
from dataclasses import dataclass

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.transformations.dates import DimDate
from supplyshield.transformations.order_lines import FactOrderLine

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")


@dataclass(frozen=True, slots=True)
class TransformationLineage:
    """Immutable identity and upstream lineage for one curated run."""

    transformation_id: str
    transformation_version: int
    reconciliation_id: str
    reconciliation_report_sha256: str
    orders: QualityInputSummary
    order_lines: QualityInputSummary

    def __post_init__(self) -> None:
        """Reject invalid transformation identity and lineage."""
        if _ID_PATTERN.fullmatch(self.transformation_id) is None:
            raise ValueError(
                "transformation_id must be a 24-character lowercase hexadecimal digest"
            )

        if self.transformation_version < 1:
            raise ValueError("transformation_version must be at least 1")

        if not self.reconciliation_id:
            raise ValueError("reconciliation_id must not be empty")

        if _SHA256_PATTERN.fullmatch(self.reconciliation_report_sha256) is None:
            raise ValueError(
                "reconciliation_report_sha256 must be a lowercase SHA-256 digest"
            )

        if self.orders.dataset != "orders":
            raise ValueError("orders lineage must reference the orders dataset")

        if self.order_lines.dataset != "order_lines":
            raise ValueError(
                "order_lines lineage must reference the order_lines dataset"
            )


@dataclass(frozen=True, slots=True)
class CuratedTransformationResult:
    """Complete deterministic order-mart transformation result."""

    lineage: TransformationLineage
    fact_order_lines: tuple[FactOrderLine, ...]
    dim_dates: tuple[DimDate, ...]

    def __post_init__(self) -> None:
        """Validate grains, source-target counts and date references."""
        if len(self.fact_order_lines) != (self.lineage.order_lines.accepted_records):
            raise ValueError(
                "fact_order_line count must match accepted order-lines count"
            )

        fact_keys = {fact.order_line_key for fact in self.fact_order_lines}

        if len(fact_keys) != len(self.fact_order_lines):
            raise ValueError("fact_order_line contains duplicate surrogate keys")

        date_keys = {row.date_key for row in self.dim_dates}

        if len(date_keys) != len(self.dim_dates):
            raise ValueError("dim_date contains duplicate surrogate keys")

        unresolved_dates = sorted(
            {
                fact.order_date_key
                for fact in self.fact_order_lines
                if fact.order_date_key not in date_keys
            }
        )

        if unresolved_dates:
            raise ValueError("fact_order_line references missing dim_date members")
