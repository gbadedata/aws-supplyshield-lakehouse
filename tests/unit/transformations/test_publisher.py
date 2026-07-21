"""Tests for atomic deterministic curated publication."""

import hashlib
import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from supplyshield.reconciliation.models import QualityInputSummary
from supplyshield.transformations.dates import DimDate
from supplyshield.transformations.models import (
    CuratedTransformationResult,
    TransformationLineage,
)
from supplyshield.transformations.order_lines import FactOrderLine
from supplyshield.transformations.publisher import (
    CuratedPublicationError,
    publish_curated_transformation,
)

DIGEST = "a" * 64
DATE_KEY = "d" * 64


def sha256_file(path: Path) -> str:
    """Calculate a digest independently."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summary(
    dataset: str,
    *,
    accepted_records: int,
) -> QualityInputSummary:
    """Create one quality lineage summary."""
    return QualityInputSummary(
        dataset=dataset,
        contract_name=dataset,
        contract_version=1,
        batch_id=f"{dataset}-batch-001",
        accepted_records=accepted_records,
        valid_sha256=DIGEST,
        report_sha256=DIGEST,
    )


def result(
    *,
    transformation_id: str = "1" * 24,
    net_amount: Decimal = Decimal("12.00"),
) -> CuratedTransformationResult:
    """Create a complete curated transformation result."""
    lineage = TransformationLineage(
        transformation_id=transformation_id,
        transformation_version=1,
        reconciliation_id="reconciliation-001",
        reconciliation_report_sha256=DIGEST,
        orders=summary(
            "orders",
            accepted_records=1,
        ),
        order_lines=summary(
            "order_lines",
            accepted_records=1,
        ),
    )
    fact = FactOrderLine(
        order_line_key="f" * 64,
        order_id="ORD-1001",
        order_line_id="LINE-001",
        product_key="p" * 64,
        order_date_key=DATE_KEY,
        customer_id="CUS-1001",
        ordered_quantity=1,
        unit_price=Decimal("10.00"),
        gross_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("2.00"),
        net_amount=net_amount,
        order_status="confirmed",
    )
    date_row = DimDate(
        date_key=DATE_KEY,
        calendar_date=date(2026, 7, 21),
        calendar_year=2026,
        calendar_quarter=3,
        calendar_month=7,
        calendar_month_name="July",
        day_of_month=21,
        iso_week=30,
        iso_weekday=2,
        day_name="Tuesday",
        is_weekend=False,
    )

    return CuratedTransformationResult(
        lineage=lineage,
        fact_order_lines=(fact,),
        dim_dates=(date_row,),
    )


def test_publication_creates_complete_lineage_evidence(
    tmp_path: Path,
) -> None:
    """Publication contains two curated tables and a manifest."""
    publication = publish_curated_transformation(
        result=result(),
        output_root=tmp_path,
    )

    assert publication.reused_existing_artifact is False
    assert publication.destination.is_dir()
    assert publication.fact_order_line_path.is_file()
    assert publication.dim_date_path.is_file()
    assert publication.manifest_path.is_file()

    manifest = json.loads(publication.manifest_path.read_text(encoding="utf-8"))

    assert manifest["publication_version"] == 1
    assert manifest["transformation_version"] == 1
    assert manifest["metrics"] == {
        "dim_date_records": 1,
        "fact_order_line_records": 1,
    }
    assert manifest["reconciliation"]["reconciliation_id"] == "reconciliation-001"
    assert manifest["artifacts"]["fact_order_line"]["sha256"] == sha256_file(
        publication.fact_order_line_path
    )
    assert manifest["artifacts"]["dim_date"]["sha256"] == sha256_file(
        publication.dim_date_path
    )


def test_fact_jsonl_is_canonical_and_fixed_precision(
    tmp_path: Path,
) -> None:
    """Fact rows retain exact monetary string representation."""
    publication = publish_curated_transformation(
        result=result(),
        output_root=tmp_path,
    )

    line = publication.fact_order_line_path.read_text(encoding="utf-8")

    assert '"net_amount":"12.00"' in line
    assert line.endswith("\n")
    assert " " not in line


def test_identical_rerun_reuses_existing_artifact(
    tmp_path: Path,
) -> None:
    """Identical output safely reuses the curated publication."""
    transformation = result()

    first = publish_curated_transformation(
        result=transformation,
        output_root=tmp_path,
    )
    second = publish_curated_transformation(
        result=transformation,
        output_root=tmp_path,
    )

    assert first.reused_existing_artifact is False
    assert second.reused_existing_artifact is True
    assert second.destination == first.destination


def test_changed_output_under_same_identity_is_rejected(
    tmp_path: Path,
) -> None:
    """A transformation version cannot silently change its result."""
    original = result()
    conflicting = result(
        net_amount=Decimal("13.00"),
    )

    first = publish_curated_transformation(
        result=original,
        output_root=tmp_path,
    )
    original_manifest = first.manifest_path.read_bytes()
    original_fact = first.fact_order_line_path.read_bytes()

    with pytest.raises(
        CuratedPublicationError,
        match="conflicts",
    ):
        publish_curated_transformation(
            result=conflicting,
            output_root=tmp_path,
        )

    assert first.manifest_path.read_bytes() == original_manifest
    assert first.fact_order_line_path.read_bytes() == original_fact


def test_unsafe_transformation_id_is_rejected(
    tmp_path: Path,
) -> None:
    """Publication cannot escape its configured output root."""
    original = result()
    unsafe_lineage = replace(original.lineage)
    object.__setattr__(
        unsafe_lineage,
        "transformation_id",
        "../unsafe",
    )
    unsafe = replace(
        original,
        lineage=unsafe_lineage,
    )

    with pytest.raises(
        CuratedPublicationError,
        match="safe path component",
    ):
        publish_curated_transformation(
            result=unsafe,
            output_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


def test_partial_staging_is_removed_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed write leaves no promotable partial artifact."""
    from supplyshield.transformations import publisher

    calls = 0
    original_write = publisher._write_bytes

    def failing_write(
        path: Path,
        content: bytes,
    ) -> None:
        nonlocal calls
        calls += 1

        if calls == 2:
            raise OSError("simulated write failure")

        original_write(path, content)

    monkeypatch.setattr(
        publisher,
        "_write_bytes",
        failing_write,
    )

    with pytest.raises(
        OSError,
        match="simulated write failure",
    ):
        publish_curated_transformation(
            result=result(),
            output_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []
