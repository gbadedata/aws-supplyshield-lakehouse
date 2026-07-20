# Evidence and Teardown Policy

AWS infrastructure is temporary.

Portfolio evidence must remain available after all AWS resources have been destroyed.

## Evidence to preserve

- Terraform plans and deployment logs
- CI/CD results
- unit and integration test reports
- data-contract test reports
- data-quality reports
- reconciliation results
- sanitised structured logs
- CloudWatch dashboard screenshots
- exported metrics
- Step Functions execution evidence
- Athena query results
- Apache Iceberg snapshot history
- quarantine examples
- replay and backfill evidence
- IAM access-denial evidence
- cost reports
- Terraform destroy logs
- post-destroy resource audit

## Evidence restrictions

The repository must never contain:

- AWS access keys
- secret values
- unredacted account identifiers
- Terraform state containing secrets
- private endpoints
- unrestricted customer information
- sensitive raw logs

## Teardown completion criteria

Teardown is complete only when:

1. Terraform destroy succeeds.
2. Tagged AWS resources are searched for independently.
3. Running data-processing jobs are confirmed stopped.
4. Storage resources created for the project are removed.
5. CloudWatch resources are reviewed.
6. IAM roles and policies created for the project are removed.
7. Secrets are deleted or scheduled for deletion.
8. KMS key deletion status is documented.
9. Final billing evidence is captured.
10. The post-destroy audit is stored in `docs/evidence/teardown`.
