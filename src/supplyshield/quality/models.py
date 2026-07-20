"""Models for raw-record validation and quarantine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ValidationSeverity(StrEnum):
    """Severity assigned to a validation failure."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One failed validation rule for one source record."""

    rule_id: str
    field: str | None
    message: str
    severity: ValidationSeverity = ValidationSeverity.ERROR


@dataclass(frozen=True, slots=True)
class RecordValidationResult:
    """Validation outcome for a single source record."""

    record: dict[str, Any]
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """Return whether the record has no error-level issues."""
        return not any(
            issue.severity is ValidationSeverity.ERROR for issue in self.issues
        )


class QualityGateStatus(StrEnum):
    """Final status of a batch-level quality gate."""

    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class QuarantinedRecord:
    """One source record excluded from downstream processing."""

    line_number: int
    raw_line: str
    record: dict[str, Any] | None
    issues: tuple[ValidationIssue, ...]

    def __post_init__(self) -> None:
        """Reject invalid source-line metadata."""
        if self.line_number < 1:
            raise ValueError("line_number must be at least 1")

        if not self.issues:
            raise ValueError("a quarantined record must contain an issue")


@dataclass(frozen=True, slots=True)
class BatchValidationReport:
    """Machine-readable summary of one validated raw batch."""

    contract_name: str
    contract_version: int
    batch_id: str
    total_records: int
    valid_records: int
    quarantined_records: int
    corrupt_records: int
    duplicate_records: int
    completeness: float
    duplicate_rate: float
    freshness_minutes: float | None
    status: QualityGateStatus
    failed_rules: tuple[str, ...]

    def __post_init__(self) -> None:
        """Enforce internally consistent quality metrics."""
        counts = {
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "quarantined_records": self.quarantined_records,
            "corrupt_records": self.corrupt_records,
            "duplicate_records": self.duplicate_records,
        }

        for count_name, count_value in counts.items():
            if count_value < 0:
                raise ValueError(f"{count_name} must not be negative")

        if self.valid_records + self.quarantined_records != self.total_records:
            raise ValueError(
                "valid_records and quarantined_records must equal total_records"
            )

        if self.corrupt_records > self.quarantined_records:
            raise ValueError("corrupt_records cannot exceed quarantined_records")

        if self.duplicate_records > self.quarantined_records:
            raise ValueError("duplicate_records cannot exceed quarantined_records")

        for rate_name, rate_value in (
            ("completeness", self.completeness),
            ("duplicate_rate", self.duplicate_rate),
        ):
            if not 0.0 <= rate_value <= 1.0:
                raise ValueError(f"{rate_name} must be between 0 and 1")

        if self.freshness_minutes is not None and self.freshness_minutes < 0:
            raise ValueError("freshness_minutes must not be negative")

        if self.status is QualityGateStatus.PASSED and self.failed_rules:
            raise ValueError("a passed report cannot contain failed rules")

        if self.status is QualityGateStatus.FAILED and not self.failed_rules:
            raise ValueError("a failed report must contain failed rules")

    @property
    def passed(self) -> bool:
        """Return whether the batch passed its quality gate."""
        return self.status is QualityGateStatus.PASSED


@dataclass(frozen=True, slots=True)
class BatchValidationResult:
    """Validated and quarantined records with their report."""

    report: BatchValidationReport
    valid_records: tuple[dict[str, Any], ...]
    quarantined_records: tuple[QuarantinedRecord, ...]

    def __post_init__(self) -> None:
        """Ensure payload counts agree with the report."""
        if len(self.valid_records) != self.report.valid_records:
            raise ValueError("valid record payload count does not match the report")

        if len(self.quarantined_records) != self.report.quarantined_records:
            raise ValueError("quarantine payload count does not match the report")
