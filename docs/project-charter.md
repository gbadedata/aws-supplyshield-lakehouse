# SupplyShield Project Charter

## Project identity

SupplyShield is a production-inspired retail supply-chain lakehouse implemented
on AWS.

It reproduces production engineering practices at portfolio scale. It has not
operated as a commercial production system and will not claim enterprise-scale
validation.

## Business problem

A retailer receives operational data from systems with different formats,
delivery schedules and reliability characteristics.

The organisation needs trustworthy analytical data for:

- order fulfilment monitoring;
- inventory availability;
- supplier delivery performance;
- stock reconciliation;
- product and revenue analysis.

A basic ETL script is insufficient because the system must handle:

- duplicate source deliveries;
- corrupt records;
- delayed files;
- schema changes;
- source outages;
- partial processing failures;
- replay;
- historical backfills;
- access restrictions;
- source-to-target reconciliation.

## Source systems

### Orders database

Pattern: PostgreSQL incremental extract

Data:

- orders;
- order lines;
- customer references;
- order statuses;
- source update timestamps.

### Warehouse inventory files

Pattern: CSV and JSON object drops

Data:

- warehouse;
- product;
- available quantity;
- reserved quantity;
- damaged quantity;
- snapshot timestamp.

### Supplier shipment files

Pattern: Parquet object drops

Data:

- supplier;
- shipment;
- product;
- expected delivery;
- actual delivery;
- shipped quantity;
- received quantity.

### Product API

Pattern: REST API

Data:

- product attributes;
- category;
- brand;
- standard price;
- status;
- source modification timestamp.

## Users

- Supply-chain analysts
- Inventory managers
- Procurement analysts
- Finance analysts
- Data stewards
- Data engineers

## Decisions enabled

- Which products are at risk of stock-out?
- Which warehouses have inventory discrepancies?
- Which suppliers repeatedly deliver late or short?
- Which orders are delayed because inventory is unavailable?
- Which product changes affected historical analysis?
- Which source submissions are incomplete or stale?

## Portfolio-scale workload

- Four source systems
- Five to twenty gigabytes for a complete demonstration
- Up to twenty-five million generated records where local resources permit
- Batch freshness target below sixty minutes
- Raw-data retention of ninety days
- Cloud development-cost ceiling of fifty-five US dollars

Actual measured volumes and performance results must be reported separately
from planned values.

## Hypothetical enterprise workload

An enterprise implementation might process terabytes per day and support many
business units.

That architecture will be documented separately. The portfolio implementation
will not claim to have tested enterprise throughput.

## Critical failure consequences

- Duplicate orders inflate order and revenue measures.
- Missing inventory creates false stock-out conclusions.
- Late files produce incomplete operational reporting.
- Corrupt price data creates incorrect financial measures.
- Incorrect joins silently remove or multiply records.
- Unauthorised access exposes commercially sensitive supplier information.
- Failed backfills rewrite historical results incorrectly.

## Primary engineering capabilities

The project must demonstrate:

- multi-source batch ingestion;
- immutable raw storage;
- incremental processing;
- Apache Iceberg tables;
- distributed Spark processing;
- dimensional modelling;
- slowly changing dimensions;
- idempotent execution;
- quality-controlled publication;
- quarantine handling;
- late-data correction;
- replay and backfill;
- reconciliation;
- Infrastructure as Code;
- CI/CD;
- observability;
- security and governance;
- evidence preservation;
- automated teardown.

## Completion criteria

The project is complete only when all of the following exist:

1. Repeatable local setup
2. Terraform-based AWS deployment
3. Incremental Iceberg processing
4. Duplicate-suppression evidence
5. Corrupt-record quarantine evidence
6. Late-file correction evidence
7. Partial-failure recovery evidence
8. Parameterised backfill
9. Source-target reconciliation
10. Automated test suite
11. Monitoring dashboard and tested alert
12. Least-privilege access model
13. Actual cost report
14. Successful teardown
15. Post-destroy resource audit
16. Tagged GitHub release
17. Technical article
18. Reproducible demonstration video

## Explicit exclusions

The first release will not include:

- Kafka;
- Kubernetes;
- machine learning;
- real-time clickstream processing;
- a second warehouse;
- multi-region disaster recovery;
- a production business-intelligence deployment.

These additions would dilute the primary batch-lakehouse objective.
