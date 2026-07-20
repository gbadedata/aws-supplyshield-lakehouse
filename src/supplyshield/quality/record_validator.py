"""Contract-driven validation for raw source records."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from supplyshield.quality.models import (
    RecordValidationResult,
    ValidationIssue,
)
from supplyshield.validation.models import (
    DataContract,
    FieldDefinition,
)

_FIXED_DECIMAL_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")


def validate_record(
    contract: DataContract,
    record: Mapping[str, object],
) -> RecordValidationResult:
    """Validate one raw JSON record against a data contract."""
    issues: list[ValidationIssue] = []
    contract_fields = set(contract.fields)
    record_fields = set(record)

    for field_name in sorted(contract_fields - record_fields):
        issues.append(
            ValidationIssue(
                rule_id="field.required",
                field=field_name,
                message=f"{field_name} is required",
            )
        )

    for field_name in sorted(record_fields - contract_fields):
        issues.append(
            ValidationIssue(
                rule_id="schema.unknown_field",
                field=field_name,
                message=(
                    f"{field_name} is not declared in contract "
                    f"{contract.contract.name} v"
                    f"{contract.contract.version}"
                ),
            )
        )

    for field_name, definition in contract.fields.items():
        if field_name not in record:
            continue

        issues.extend(
            _validate_field(
                field_name,
                definition,
                record[field_name],
            )
        )

    return RecordValidationResult(
        record=dict(record),
        issues=tuple(issues),
    )


def _validate_field(
    field_name: str,
    definition: FieldDefinition,
    value: object,
) -> list[ValidationIssue]:
    """Validate one present field value."""
    if value is None:
        if definition.nullable:
            return []

        return [
            ValidationIssue(
                rule_id="field.nullable",
                field=field_name,
                message=f"{field_name} must not be null",
            )
        ]

    if definition.type == "string":
        return _validate_string(
            field_name,
            definition,
            value,
        )

    if definition.type == "integer":
        return _validate_integer(
            field_name,
            definition,
            value,
        )

    if definition.type == "decimal":
        return _validate_decimal(
            field_name,
            definition,
            value,
        )

    if definition.type == "timestamp":
        return _validate_timestamp(
            field_name,
            definition,
            value,
        )

    return [
        ValidationIssue(
            rule_id="contract.unsupported_type",
            field=field_name,
            message=(f"unsupported contract type {definition.type!r}"),
        )
    ]


def _validate_string(
    field_name: str,
    definition: FieldDefinition,
    value: object,
) -> list[ValidationIssue]:
    """Validate a contract string field."""
    if type(value) is not str:
        return [_type_issue(field_name, "string", value)]

    issues: list[ValidationIssue] = []

    if definition.minimum_length is not None and len(value) < definition.minimum_length:
        issues.append(
            ValidationIssue(
                rule_id="string.minimum_length",
                field=field_name,
                message=(
                    f"{field_name} must contain at least "
                    f"{definition.minimum_length} characters"
                ),
            )
        )

    if definition.maximum_length is not None and len(value) > definition.maximum_length:
        issues.append(
            ValidationIssue(
                rule_id="string.maximum_length",
                field=field_name,
                message=(
                    f"{field_name} must contain at most "
                    f"{definition.maximum_length} characters"
                ),
            )
        )

    if definition.allowed_values is not None and value not in definition.allowed_values:
        issues.append(
            ValidationIssue(
                rule_id="string.allowed_values",
                field=field_name,
                message=(f"{field_name} must be one of {definition.allowed_values}"),
            )
        )

    if definition.pattern is not None:
        try:
            matches = re.fullmatch(
                definition.pattern,
                value,
            )
        except re.error:
            issues.append(
                ValidationIssue(
                    rule_id="contract.invalid_pattern",
                    field=field_name,
                    message=(f"contract pattern for {field_name} is invalid"),
                )
            )
        else:
            if matches is None:
                issues.append(
                    ValidationIssue(
                        rule_id="string.pattern",
                        field=field_name,
                        message=(f"{field_name} does not match the contract pattern"),
                    )
                )

    return issues


def _validate_integer(
    field_name: str,
    definition: FieldDefinition,
    value: object,
) -> list[ValidationIssue]:
    """Validate a contract integer field."""
    if type(value) is not int:
        return [_type_issue(field_name, "integer", value)]

    return _validate_numeric_boundaries(
        field_name,
        definition,
        Decimal(value),
    )


def _validate_decimal(
    field_name: str,
    definition: FieldDefinition,
    value: object,
) -> list[ValidationIssue]:
    """Validate a fixed-point decimal encoded as a JSON string."""
    if type(value) is not str:
        return [
            _type_issue(
                field_name,
                "fixed-point decimal string",
                value,
            )
        ]

    if _FIXED_DECIMAL_PATTERN.fullmatch(value) is None:
        return [
            ValidationIssue(
                rule_id="decimal.format",
                field=field_name,
                message=(f"{field_name} must be a fixed-point decimal string"),
            )
        ]

    try:
        decimal_value = Decimal(value)
    except InvalidOperation:
        return [
            ValidationIssue(
                rule_id="decimal.format",
                field=field_name,
                message=f"{field_name} is not a valid decimal",
            )
        ]

    issues = _validate_numeric_boundaries(
        field_name,
        definition,
        decimal_value,
    )

    unsigned_value = value.removeprefix("-")
    integer_part, separator, fractional_part = unsigned_value.partition(".")
    scale = len(fractional_part) if separator else 0
    significant_integer_digits = max(
        1,
        len(integer_part.lstrip("0")),
    )
    precision = significant_integer_digits + scale

    if definition.scale is not None and scale > definition.scale:
        issues.append(
            ValidationIssue(
                rule_id="decimal.scale",
                field=field_name,
                message=(
                    f"{field_name} has scale {scale}; maximum is {definition.scale}"
                ),
            )
        )

    if definition.precision is not None and precision > definition.precision:
        issues.append(
            ValidationIssue(
                rule_id="decimal.precision",
                field=field_name,
                message=(
                    f"{field_name} has precision "
                    f"{precision}; maximum is "
                    f"{definition.precision}"
                ),
            )
        )

    return issues


def _validate_timestamp(
    field_name: str,
    definition: FieldDefinition,
    value: object,
) -> list[ValidationIssue]:
    """Validate an ISO-8601 timestamp string."""
    if type(value) is not str:
        return [_type_issue(field_name, "timestamp string", value)]

    if definition.timezone == "UTC" and not value.endswith("Z"):
        return [
            ValidationIssue(
                rule_id="timestamp.utc_format",
                field=field_name,
                message=(f"{field_name} must use canonical UTC format ending in Z"),
            )
        ]

    candidate = f"{value[:-1]}+00:00" if value.endswith("Z") else value

    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return [
            ValidationIssue(
                rule_id="timestamp.format",
                field=field_name,
                message=(f"{field_name} must be a valid ISO-8601 timestamp"),
            )
        ]

    if parsed.tzinfo is None:
        return [
            ValidationIssue(
                rule_id="timestamp.timezone",
                field=field_name,
                message=(f"{field_name} must include a timezone"),
            )
        ]

    if definition.timezone == "UTC" and parsed.utcoffset() != UTC.utcoffset(parsed):
        return [
            ValidationIssue(
                rule_id="timestamp.timezone",
                field=field_name,
                message=f"{field_name} must be in UTC",
            )
        ]

    return []


def _validate_numeric_boundaries(
    field_name: str,
    definition: FieldDefinition,
    value: Decimal,
) -> list[ValidationIssue]:
    """Validate minimum and maximum numeric boundaries."""
    issues: list[ValidationIssue] = []

    if definition.minimum is not None and value < definition.minimum:
        issues.append(
            ValidationIssue(
                rule_id="numeric.minimum",
                field=field_name,
                message=(
                    f"{field_name} must be greater than or "
                    f"equal to {definition.minimum}"
                ),
            )
        )

    if definition.maximum is not None and value > definition.maximum:
        issues.append(
            ValidationIssue(
                rule_id="numeric.maximum",
                field=field_name,
                message=(
                    f"{field_name} must be less than or equal to {definition.maximum}"
                ),
            )
        )

    return issues


def _type_issue(
    field_name: str,
    expected_type: str,
    value: object,
) -> ValidationIssue:
    """Create a consistent physical-type validation issue."""
    return ValidationIssue(
        rule_id="field.type",
        field=field_name,
        message=(
            f"{field_name} must be {expected_type}; received {type(value).__name__}"
        ),
    )
