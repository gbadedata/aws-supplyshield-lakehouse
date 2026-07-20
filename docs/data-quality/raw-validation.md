# Raw Validation and Quarantine

## Purpose

SupplyShield validates immutable raw JSONL batches before records are eligible
for transformation.

Validation is contract-driven and uses the executable YAML contracts in
`quality/contracts`.

## Raw representation

The validator enforces the representation produced by the PostgreSQL
extractor:

- strings remain JSON strings;
- integers remain JSON integers;
- booleans are not accepted as integers;
- decimals are fixed-point JSON strings;
- timestamps are ISO-8601 UTC strings ending in `Z`;
- null values are accepted only for nullable fields.

The validator does not silently coerce malformed values.

## Record-level rules

Each record is checked for:

- required fields;
- nullability;
- declared physical type;
- unknown fields;
- string length;
- allowed values;
- regular-expression patterns;
- numeric minimum and maximum;
- decimal precision and scale;
- timestamp format and timezone.

Validation failures use stable rule identifiers suitable for monitoring and
quarantine analysis.

## Batch-level rules

Each JSONL batch is checked for:

- malformed JSON;
- non-object JSON values;
- duplicate primary keys;
- empty batches;
- minimum completeness;
- maximum duplicate rate;
- freshness of the newest valid watermark value.

For this implementation, completeness is the accepted-record ratio:

`valid records / total source records`

The first valid occurrence of a primary key is retained. Later occurrences in
the same batch are quarantined as duplicates.

Freshness is measured between the observation time and the newest accepted
watermark timestamp. Future timestamps are currently treated as zero minutes
old rather than as negative freshness.

## Published artifacts

Quality results are published under:

`contract=<name>/batch_id=<batch-id>/`

Each publication contains:

- `valid.jsonl`;
- `quarantine.jsonl`;
- `quality-report.json`.

The report contains batch metrics, failed gates, and SHA-256 checksums for the
valid and quarantine files.

Local publication uses a staging directory, durable file writes, directory
synchronisation, and atomic rename. An identical rerun reuses the existing
artifact. Conflicting content for the same batch ID is rejected.

## Current limitations

The current implementation does not yet provide:

- parent-order referential-integrity validation;
- evaluation of free-form business-rule expressions;
- cross-batch duplicate detection;
- concurrent distributed writers;
- S3 publication semantics;
- orchestration-controlled promotion into curated tables.

The local filesystem publisher is a proof of deterministic publication, not a
claim that filesystem rename behaviour applies directly to Amazon S3.

## Executable quality gate

An existing immutable raw batch can be verified and validated with:

```bash
make quality-batch \
  ARTIFACT_PATH=.local/raw/source=postgresql/dataset=orders/batch_id=<id>
```

Optional variables:

- `OBSERVED_AT`: timezone-aware observation timestamp
- `CONTRACTS_DIRECTORY`: contract-directory override
- `QUALITY_OUTPUT_ROOT`: quality-publication directory override

Exit codes:

- `0`: quality gate passed
- `1`: raw artifact verification or publication failed
- `2`: validation completed, but the quality gate failed

Exit codes `1` and `2` must stop downstream promotion.
