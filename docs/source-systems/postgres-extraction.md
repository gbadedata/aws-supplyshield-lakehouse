# PostgreSQL Incremental Extraction

## Boundary strategy

SupplyShield uses compound incremental boundaries rather than relying only on
`updated_at > previous_watermark`.

Orders use:

`(updated_at, order_id)`

Order lines use:

`(updated_at, order_id, order_line_id)`

This prevents records from being skipped when multiple rows share the same
`updated_at` timestamp.

## Source consistency

Each dataset is read inside a PostgreSQL repeatable-read, read-only
transaction.

This gives one consistent snapshot for that dataset. Orders and order lines are
still extracted independently, so cross-dataset consistency must be verified
through reconciliation.

## Raw batch publication

Every non-empty extraction produces an immutable batch containing:

- `data.jsonl`
- `manifest.json`
- deterministic batch ID
- source and contract metadata
- row count
- start and end watermarks
- SHA-256 checksum

The batch is published before the watermark state advances.

## Idempotency evidence

The PostgreSQL integration test proves:

1. Five baseline orders are extracted.
2. Eight baseline order lines are extracted.
3. An immediate rerun produces no changes.
4. Three changed orders are extracted.
5. One changed order line is extracted.
6. Repeating the source mutation creates no duplicate changes.
7. Each dataset ends with two immutable batches.
8. Data-file checksums match their manifests.
9. Dataset watermarks are persisted independently.
10. Containers are stopped after the integration run.

## Local-state limitation

The local JSON watermark store supports single-process portfolio execution.

It is not safe for concurrent distributed writers. The AWS implementation must
use orchestration-controlled single-writer execution or a managed state store
supporting conditional updates.
