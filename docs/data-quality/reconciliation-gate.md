# Cross-dataset reconciliation gate

## Purpose

The reconciliation gate links independently validated `orders` and
`order_lines` quality publications and decides whether they are eligible for
downstream transformation.

It does not trust a quality artifact merely because the directory exists.
Before reconciliation, each input is verified against its published
`quality-report.json`.

## Required inputs

The executable gate requires two passed quality artifact directories:

```text
contract=orders/batch_id=<orders-batch-id>
contract=order_lines/batch_id=<order-lines-batch-id>
```

Each directory must contain exactly:

```text
valid.jsonl
quarantine.jsonl
quality-report.json
```

The loader verifies:

- contract and batch identity against directory names;
- upstream quality status;
- accepted-record count;
- `valid.jsonl` SHA-256 checksum;
- JSON object structure for every accepted record;
- immutable report and accepted-data checksums retained as lineage.

A failed upstream quality report is not converted into an ordinary
reconciliation failure. It is rejected as operationally ineligible.

## Reconciliation rules

The current gate evaluates:

- duplicate `orders.order_id` values;
- duplicate `(order_id, order_line_id)` values in `order_lines`;
- accepted order lines whose `order_id` has no accepted parent order.

Duplicate counts represent records beyond the first occurrence of each key.

Malformed identity fields in supposedly accepted records are treated as
operational input corruption rather than business-rule failures.

## Deterministic publication

Reconciliation identity is derived from both immutable quality inputs,
including:

- dataset and contract identity;
- contract version;
- batch ID;
- accepted-record count;
- accepted-data checksum;
- quality-report checksum.

Publication uses:

```text
reconciliation_id=<id>/
├── reconciliation-report.json
└── orphan-order-lines.jsonl
```

The report includes:

- both upstream quality identities;
- physical accepted-record counts;
- duplicate and orphan metrics;
- failed rules;
- promotion eligibility;
- orphan-evidence checksum.

An identical rerun reuses the existing publication. Conflicting content under
the same reconciliation identity is rejected instead of overwritten.

## Command-line execution

Direct CLI usage:

```bash
.venv/bin/python -m supplyshield.reconciliation.cli \
  --orders-quality-path <orders-quality-directory> \
  --order-lines-quality-path <order-lines-quality-directory> \
  --output-root .local/reconciliation
```

Make usage:

```bash
make reconcile-batches \
  ORDERS_QUALITY_PATH=<orders-quality-directory> \
  ORDER_LINES_QUALITY_PATH=<order-lines-quality-directory>
```

Set `RECONCILIATION_OUTPUT_ROOT` to override the default publication root.

## Exit codes

- `0`: reconciliation passed and promotion is eligible;
- `1`: an input was untrusted or ineligible, accepted data was malformed, or
  publication failed;
- `2`: reconciliation completed and evidence was published, but duplicate or
  referential-integrity rules blocked promotion.

Exit codes `1` and `2` must stop downstream transformation.

## Current boundary

This gate proves integrity between the accepted records in the two supplied
quality publications. It does not yet prove that the two PostgreSQL extracts
were read from one atomic cross-table source snapshot.

The current extractor reads datasets independently. Reconciliation therefore
detects visible referential inconsistency, but it is not a substitute for CDC
transaction metadata, a shared snapshot identifier, or orchestration-level
batch pairing.

Publication currently demonstrates deterministic local-filesystem behavior.
Amazon S3 publication, distributed-writer coordination, object locking, and
cloud promotion controls remain separate implementation milestones.
