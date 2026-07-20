"""Typed models for SupplyShield data contracts."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    """Base model that rejects undocumented contract attributes."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ContractMetadata(StrictModel):
    """Metadata identifying and owning a data contract."""

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    owner: str = Field(min_length=1)
    compatibility: Literal["backward", "forward", "full", "none"]


class SourceDefinition(StrictModel):
    """Description of the source and its extraction behaviour."""

    type: Literal["postgresql", "object_storage_file", "rest_api"]
    extraction_mode: Literal["incremental", "full"] | None = None
    watermark_column: str | None = None
    accepted_formats: list[Literal["csv", "json", "parquet"]] | None = None
    delivery_mode: Literal["snapshot", "incremental", "full"] | None = None

    @model_validator(mode="after")
    def validate_source_configuration(self) -> Self:
        """Ensure source-specific configuration is internally consistent."""
        if self.extraction_mode == "incremental" and not self.watermark_column:
            raise ValueError("incremental extraction requires a watermark_column")

        if self.type == "object_storage_file" and not self.accepted_formats:
            raise ValueError("object_storage_file sources require accepted_formats")

        if self.type != "object_storage_file" and self.accepted_formats:
            raise ValueError(
                "accepted_formats is only valid for object_storage_file sources"
            )

        return self


class FieldDefinition(StrictModel):
    """Schema and validation constraints for one source field."""

    type: Literal["string", "integer", "decimal", "timestamp"]
    nullable: bool
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    precision: int | None = Field(default=None, ge=1)
    scale: int | None = Field(default=None, ge=0)
    allowed_values: list[str] | None = None
    timezone: str | None = None
    pattern: str | None = None
    minimum_length: int | None = Field(default=None, ge=0)
    maximum_length: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_type_constraints(self) -> Self:
        """Reject constraints that conflict with the declared field type."""
        if self.type == "decimal":
            if self.precision is None or self.scale is None:
                raise ValueError("decimal fields require precision and scale")

            if self.scale > self.precision:
                raise ValueError("decimal scale cannot exceed decimal precision")
        elif self.precision is not None or self.scale is not None:
            raise ValueError("precision and scale are only valid for decimal fields")

        if (
            self.minimum_length is not None
            and self.maximum_length is not None
            and self.minimum_length > self.maximum_length
        ):
            raise ValueError("minimum_length cannot exceed maximum_length")

        return self


class QualityRules(StrictModel):
    """Dataset-level quality thresholds."""

    freshness_minutes: int = Field(ge=0)
    maximum_duplicate_rate: float = Field(ge=0, le=1)
    minimum_completeness: float = Field(ge=0, le=1)
    require_parent_order: bool | None = None


class BusinessRule(StrictModel):
    """Business validation expression attached to a contract."""

    name: str = Field(min_length=1)
    expression: str = Field(min_length=1)


class DerivedFieldDefinition(StrictModel):
    """Definition of a field derived during validation or transformation."""

    expression: str = Field(min_length=1)
    minimum: Decimal | None = None
    maximum: Decimal | None = None


class SchemaEvolutionPolicy(StrictModel):
    """Allowed and rejected source-schema changes."""

    allow: list[str] = Field(min_length=1)
    reject: list[str] = Field(min_length=1)


class SlowlyChangingDimension(StrictModel):
    """Slowly changing dimension configuration."""

    type: Literal[2]
    tracked_fields: list[str] = Field(min_length=1)


class DataContract(StrictModel):
    """Complete executable source data contract."""

    contract: ContractMetadata
    source: SourceDefinition
    primary_key: list[str] = Field(min_length=1)
    fields: dict[str, FieldDefinition] = Field(min_length=1)
    quality_rules: QualityRules
    business_rules: list[BusinessRule] = Field(default_factory=list)
    derived_fields: dict[str, DerivedFieldDefinition] = Field(default_factory=dict)
    schema_evolution: SchemaEvolutionPolicy
    slowly_changing_dimension: SlowlyChangingDimension | None = None

    @model_validator(mode="after")
    def validate_field_references(self) -> Self:
        """Ensure keys, watermarks and SCD attributes reference real fields."""
        missing_primary_keys = sorted(set(self.primary_key) - set(self.fields))

        if missing_primary_keys:
            missing = ", ".join(missing_primary_keys)
            raise ValueError(f"primary key fields are not defined: {missing}")

        watermark = self.source.watermark_column
        if watermark is not None and watermark not in self.fields:
            raise ValueError(f"watermark field is not defined: {watermark}")

        if self.slowly_changing_dimension is not None:
            missing_tracked_fields = sorted(
                set(self.slowly_changing_dimension.tracked_fields) - set(self.fields)
            )

            if missing_tracked_fields:
                missing = ", ".join(missing_tracked_fields)
                raise ValueError(f"SCD tracked fields are not defined: {missing}")

        overlapping_fields = sorted(set(self.derived_fields) & set(self.fields))

        if overlapping_fields:
            overlapping = ", ".join(overlapping_fields)
            raise ValueError(f"derived fields overlap source fields: {overlapping}")

        return self
