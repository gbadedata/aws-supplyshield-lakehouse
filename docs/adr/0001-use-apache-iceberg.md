# ADR 0001: Use Apache Iceberg for Curated Lakehouse Tables

## Status

Accepted

## Context

SupplyShield requires:

- incremental updates;
- atomic table publication;
- schema evolution;
- partition evolution;
- snapshot history;
- reproducible backfills;
- rollback support;
- protection from partially visible writes.

A collection of unmanaged Parquet files does not provide these table-level
capabilities.

## Decision

Use Apache Iceberg for validated and curated lakehouse tables.

Raw source objects remain immutable in their original or source-aligned format.

AWS Glue provides the primary Spark execution environment. Athena provides
serverless SQL access to supported Iceberg tables.

## Consequences

### Positive

- Atomic metadata commits
- Snapshot history
- Schema evolution
- Partition evolution
- Incremental table operations
- Time-travel capability
- Compatibility with more than one processing engine
- Recovery from some erroneous publications

### Negative

- Additional metadata and maintenance requirements
- Compaction and snapshot-expiration operations are required
- Engine feature support may differ
- Incorrect catalogue or write configuration can cause operational failures
- Snapshot history increases storage until expired
- Iceberg does not solve source-level duplicate delivery automatically

## Alternatives considered

### Plain Parquet

Rejected because it does not provide transactional table metadata, snapshots or
atomic table-level publication.

### Delta Lake

Technically suitable.

Rejected for the first release because Iceberg aligns directly with the chosen
AWS Glue and Athena architecture while retaining open-table-format portability.

### Apache Hudi

Technically suitable for update-heavy workloads.

Rejected because SupplyShield is primarily a governed batch analytical
lakehouse rather than a record-level streaming upsert platform.

### Warehouse-only architecture

Rejected because the project is specifically intended to demonstrate
object-storage lakehouse design, distributed Spark processing and open table
formats.

## Implementation constraint

Business transformation logic must not depend unnecessarily on AWS
Glue-specific DynamicFrame behaviour.

Standard Spark DataFrame and SQL APIs are preferred, with Glue integration
isolated at infrastructure and adapter boundaries.
