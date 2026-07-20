# SupplyShield Reliability Model

## Delivery semantics

The ingestion system assumes at-least-once source delivery.

SupplyShield does not claim end-to-end exactly-once processing.

Effectively-once curated results are produced through:

- immutable raw inputs;
- deterministic batch identities;
- source checksums;
- stable business keys;
- duplicate detection;
- idempotent transformations;
- atomic Apache Iceberg commits;
- source-target reconciliation.

## Batch identity

Every batch must contain:

- source name;
- business date;
- extraction timestamp;
- content checksum;
- data-contract version;
- ingestion run identifier.

A repeated delivery with the same source identity and checksum must not create
additional curated records.

## Raw-data policy

Raw source data is immutable.

Corrections create a new source object or source version. Existing raw data is
not overwritten silently.

## Retry policy

Automatic retries are allowed for transient failures such as:

- temporary network errors;
- service throttling;
- temporary compute unavailability;
- retryable object-storage errors.

Automatic retries are not allowed for:

- contract violations;
- incompatible schema changes;
- corrupt payloads;
- failed business reconciliation;
- unauthorised access;
- invalid configuration.

Retries must use bounded exponential backoff and a maximum-attempt limit.

## Idempotency

A rerun of the same batch must produce the same curated state.

Idempotency must be tested at:

- ingestion level;
- validation level;
- Iceberg merge level;
- dimensional-model level;
- backfill level.

## Quarantine policy

Rejected records must preserve:

- original payload or safe source reference;
- source path;
- batch identifier;
- rule identifier;
- failure reason;
- first-seen timestamp;
- contract version;
- processing version.

Quarantined data cannot enter curated or serving tables until remediated and
reprocessed.

## Late-data policy

Late data is data that is valid but arrives after its expected processing
window.

Late data must:

1. Be stored normally in the raw zone
2. Be assigned to its correct business period
3. Reprocess only affected partitions where possible
4. Re-run dependent reconciliation
5. Record whether previously published results changed

## Schema-change policy

Allowed without manual approval:

- addition of an optional nullable column.

Requires explicit review:

- removal of a field;
- incompatible type change;
- primary-key change;
- required-field addition;
- semantic change without physical type change;
- introduction of sensitive data.

Breaking changes fail closed.

## Replay policy

Replay uses immutable raw data.

A replay creates a new execution identifier while preserving a reference to the
original source batch.

Replay must not modify the original evidence.

## Backfill policy

Backfills must:

- require explicit start and end dates;
- use bounded concurrency;
- be separated from normal scheduled processing;
- produce an execution manifest;
- write quality results independently;
- reconcile before publication;
- support dry-run mode;
- retain evidence of changed outputs.

## Partial failure

Failure of one source must not erase successful independent work.

However, consolidated serving datasets must not be published when a mandatory
source is incomplete.

Publication state must distinguish:

- complete;
- complete with permitted warning;
- incomplete;
- blocked;
- stale.

## Recovery objectives

Portfolio targets:

- Recovery time objective: four hours
- Recovery point objective: last successfully preserved raw source batch

These are design targets for demonstrations, not historical production service
levels.

## Manual intervention

Manual intervention requires:

1. Incident or run identifier
2. Failure classification
3. Evidence review
4. Approved recovery action
5. Reconciliation
6. Recorded outcome

Direct editing of curated data is prohibited.
