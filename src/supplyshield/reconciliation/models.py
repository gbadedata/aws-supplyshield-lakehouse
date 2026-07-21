"""Models for cross-dataset reconciliation and promotion control."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class ReconciliationStatus(StrEnum):
    """Final status of a reconciliation gate."""

    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class QualityInputSummary:
    """Verified identity of one quality-published dataset."""

    dataset: str
    contract_name: str
    contract_version: int
    batch_id: str
    accepted_records: int
    valid_sha256: str
    report_sha256: str

    def __post_init__(self) -> None:
        """Reject invalid quality-input metadata."""
        for name, value in (
            ("dataset", self.dataset),
            ("contract_name", self.contract_name),
            ("batch_id", self.batch_id),
        ):
            if not value:
                raise ValueError(f"{name} must not be empty")

        if self.contract_version < 1:
            raise ValueError("contract_version must be at least 1")

        if self.accepted_records < 0:
            raise ValueError("accepted_records must not be negative")

        if _SHA256_PATTERN.fullmatch(self.valid_sha256) is None:
            raise ValueError("valid_sha256 must be a lowercase SHA-256 digest")

        if _SHA256_PATTERN.fullmatch(self.report_sha256) is None:
            raise ValueError("report_sha256 must be a lowercase SHA-256 digest")


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Machine-readable cross-dataset reconciliation report."""

    reconciliation_id: str
    orders: QualityInputSummary
    order_lines: QualityInputSummary
    orders_record_count: int
    order_lines_record_count: int
    orphan_order_line_count: int
    duplicate_order_count: int
    duplicate_order_line_count: int
    status: ReconciliationStatus
    failed_rules: tuple[str, ...]

    def __post_init__(self) -> None:
        """Enforce internally consistent reconciliation metrics."""
        if not self.reconciliation_id:
            raise ValueError("reconciliation_id must not be empty")

        if self.orders.dataset != "orders":
            raise ValueError("orders input must use dataset orders")

        if self.order_lines.dataset != "order_lines":
            raise ValueError("order-lines input must use dataset order_lines")

        counts = {
            "orders_record_count": self.orders_record_count,
            "order_lines_record_count": (self.order_lines_record_count),
            "orphan_order_line_count": (self.orphan_order_line_count),
            "duplicate_order_count": (self.duplicate_order_count),
            "duplicate_order_line_count": (self.duplicate_order_line_count),
        }

        for count_name, count_value in counts.items():
            if count_value < 0:
                raise ValueError(f"{count_name} must not be negative")

        if self.orders_record_count != self.orders.accepted_records:
            raise ValueError("orders record count must match its quality input")

        if self.order_lines_record_count != self.order_lines.accepted_records:
            raise ValueError("order-lines record count must match its quality input")

        if self.orphan_order_line_count > self.order_lines_record_count:
            raise ValueError("orphan count cannot exceed order-lines record count")

        if self.status is ReconciliationStatus.PASSED and self.failed_rules:
            raise ValueError("a passed reconciliation cannot contain failed rules")

        if self.status is ReconciliationStatus.FAILED and not self.failed_rules:
            raise ValueError("a failed reconciliation must contain failed rules")

    @property
    def passed(self) -> bool:
        """Return whether downstream promotion is eligible."""
        return self.status is ReconciliationStatus.PASSED


@dataclass(frozen=True, slots=True)
class ReconciliationResult:
    """Reconciliation report and retained orphan records."""

    report: ReconciliationReport
    orphan_order_lines: tuple[dict[str, Any], ...]

    def __post_init__(self) -> None:
        """Ensure attached evidence agrees with the report."""
        if len(self.orphan_order_lines) != self.report.orphan_order_line_count:
            raise ValueError("orphan payload count does not match the report")
