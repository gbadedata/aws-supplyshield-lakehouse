# Runtime Compatibility Policy

## Cloud runtime

SupplyShield targets AWS Glue version 5.1.

The corresponding principal processing versions are:

- Apache Spark 3.5.6
- Apache Iceberg 1.10.0
- Java 17-compatible cloud runtime
- Python version supplied by AWS Glue 5.1

## Local runtime strategy

The host operating system is not expected to reproduce the AWS Glue runtime
directly.

Local distributed-processing tests will run inside a version-controlled Docker
container aligned with the selected Spark and Iceberg versions.

The host installations are used as follows:

- Python 3.12: repository tooling, lightweight unit tests and automation
- Java 21: host installation only; not the compatibility baseline
- Docker: Spark and Iceberg compatibility environment
- Terraform 1.15.7 or later within the 1.15 release line
- AWS CLI v2: deployment and evidence-export operations

## Engineering rule

Transformation code should use standard Spark DataFrame and SQL APIs wherever
possible.

AWS Glue-specific APIs must be isolated behind adapters.

This prevents business transformation logic from becoming inseparable from the
managed cloud runtime and keeps most tests executable locally.

## Version-change policy

Runtime versions must not be upgraded casually.

A version change requires:

1. An architecture decision record
2. Dependency compatibility review
3. Successful unit and integration tests
4. Iceberg read/write compatibility testing
5. Local and AWS Glue validation
6. Updated deployment documentation
