# SupplyShield

SupplyShield is a production-inspired retail supply-chain lakehouse built on AWS.

The system will consolidate:

- PostgreSQL order data
- warehouse inventory files
- supplier shipment files
- product REST API data

The project demonstrates:

- batch ingestion
- incremental processing
- Apache Iceberg tables
- distributed Spark transformations
- dimensional modelling
- slowly changing dimensions
- idempotent execution
- corrupt-record quarantine
- late-data correction
- replay and backfill
- source-target reconciliation
- Infrastructure as Code
- CI/CD
- observability
- security
- governance
- cost-controlled deployment
- evidence preservation and automated teardown

## Current phase

Phase 1: Discovery, requirements and repository foundation.

## Scope

This repository reproduces production engineering practices at portfolio scale.

It has not operated as a commercial production system and does not claim enterprise-scale validation.

## Planned AWS services

- Amazon S3
- AWS Glue
- AWS Glue Data Catalog
- Amazon Athena
- AWS Step Functions
- Amazon EventBridge
- AWS Lake Formation
- Amazon CloudWatch
- AWS IAM
- AWS KMS
- AWS Secrets Manager

Services may be removed if they do not provide enough engineering value to justify their cost or complexity.

## Documentation

- `docs/project-charter.md`
- `docs/reliability-model.md`
- `docs/architecture/`
- `docs/adr/`
- `docs/runbooks/`
- `docs/evidence/`
