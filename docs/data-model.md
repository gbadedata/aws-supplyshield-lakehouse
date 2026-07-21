# SupplyShield Data Model

## Modelling principles

- Every fact table has an explicit grain.
- Source business keys are preserved.
- Analytical surrogate keys are generated independently.
- Monetary values use fixed-precision decimal types.
- Timestamps are stored in UTC.
- Raw source values remain available for audit and replay.
- Historical attribute changes are modelled explicitly.
- Unknown dimension members use controlled default rows rather than null keys.

## Source entities

### Orders

Grain: one row per order.

Business key:

- `order_id`

Important attributes:

- customer reference;
- order status;
- order timestamp;
- currency;
- source update timestamp.

### Order lines

Grain: one row per product line within an order.

Business key:

- `order_id`
- `order_line_id`

Important measures:

- ordered quantity;
- unit price;
- discount amount;
- tax amount.

### Inventory snapshots

Grain: one product at one warehouse at one snapshot timestamp.

Business key:

- `warehouse_id`
- `product_id`
- `snapshot_timestamp`

Important measures:

- quantity on hand;
- quantity reserved;
- quantity damaged;
- quantity available.

### Products

Grain: one current source record per product.

Business key:

- `product_id`

Important attributes:

- product name;
- category;
- brand;
- standard price;
- product status;
- source update timestamp.

Product descriptive changes are preserved in `dim_product_scd2`.

### Supplier shipments

Grain: one product line within one supplier shipment.

Business key:

- `shipment_id`
- `shipment_line_id`

Important measures:

- shipped quantity;
- received quantity;
- expected delivery timestamp;
- actual delivery timestamp.

## Curated dimensional model

### fact_order_line

Grain:

One row per order line.

Keys:

- `order_line_key`
- `order_id`
- `order_line_id`
- `product_key`
- `order_date_key`
- `customer_id`

Measures:

- `ordered_quantity`
- `unit_price`
- `gross_amount`
- `discount_amount`
- `tax_amount`
- `net_amount`

Degenerate dimensions:

- `order_id`
- `order_status`

### fact_inventory_snapshot

Grain:

One product at one warehouse at one snapshot timestamp.

Keys:

- `inventory_snapshot_key`
- `product_key`
- `warehouse_key`
- `snapshot_date_key`

Measures:

- `quantity_on_hand`
- `quantity_reserved`
- `quantity_damaged`
- `quantity_available`

### fact_supplier_delivery

Grain:

One supplier shipment line.

Keys:

- `supplier_delivery_key`
- `shipment_id`
- `shipment_line_id`
- `supplier_key`
- `product_key`
- `expected_delivery_date_key`
- `actual_delivery_date_key`

Measures:

- `shipped_quantity`
- `received_quantity`
- `short_quantity`
- `delivery_delay_hours`

### dim_product_scd2

Grain:

One historical version of a product's descriptive attributes.

Keys:

- `product_key`
- `product_id`

Historical columns:

- `valid_from`
- `valid_to`
- `is_current`
- `record_hash`

Tracked attributes:

- product name;
- category;
- brand;
- standard price;
- status.

### dim_supplier

Grain:

One supplier.

### dim_warehouse

Grain:

One warehouse.

### dim_date

Grain:

One calendar date.

Keys:

- `date_key`
- `calendar_date`

Calendar attributes:

- `calendar_year`
- `calendar_quarter`
- `calendar_month`
- `calendar_month_name`
- `day_of_month`
- `iso_week`
- `iso_weekday`
- `day_name`
- `is_weekend`

`calendar_date` is derived only after the source timestamp has been
normalised to UTC. Calendar labels are generated deterministically and do not
depend on the host locale.

## Surrogate-key policy

Surrogate keys are deterministic hashes during the portfolio implementation.

This simplifies idempotent backfills and local testing.

The hash input must include:

- entity type;
- source system;
- stable business key.

Example:

`sha256("product|product-api|P10027")`

The project must not rely on execution-order-dependent sequence values.

## Unknown members

Every required dimension has an unknown member.

Example:

`product_key = "UNKNOWN_PRODUCT"`

Unknown members allow facts to remain visible when dimension resolution is
temporarily incomplete.

Unknown-member usage must generate a quality warning and metric.

## Slowly changing dimensions

`dim_product_scd2` uses Type 2 history.

A new version is created when a tracked attribute changes.

Rules:

- the previous row receives `valid_to`;
- the previous row receives `is_current = false`;
- the new row receives `is_current = true`;
- only one current row may exist per `product_id`;
- repeated identical source records must not create new versions.

## Referential-integrity policy

Curated facts must reference valid dimension members.

Unresolved relationships use the controlled unknown member and generate a
quality event.

Serving models must report the unknown-member rate.

## Monetary values

Use fixed-precision decimals.

Do not use floating-point types for:

- prices;
- tax;
- discounts;
- revenue;
- supplier commercial values.

## Timestamp policy

All timestamps are normalised to UTC.

Source timezone and original source timestamp are retained when supplied.

Business dates are derived only after timezone normalisation.

## Record metadata

Validated and curated records must include:

- `source_system`
- `source_object`
- `source_batch_id`
- `ingestion_run_id`
- `contract_version`
- `ingested_at`
- `processed_at`
- `record_checksum`
