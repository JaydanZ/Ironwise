# AWS infrastructure

Maintainer notes for the hosted deployment.

SQS queues and IAM users live in [`infra/terraform/`](../infra/terraform/). Change them only there, never in the AWS console.

```
cd infra/terraform
terraform init
terraform plan
terraform apply
terraform output program_queue_url
```

Terraform uses the `ironwise` AWS CLI profile. API and worker access keys are created by hand in IAM so secrets stay out of Terraform state. Keep [`infra/elasticmq/elasticmq.conf`](../infra/elasticmq/elasticmq.conf) in sync with `sqs.tf`.

## Weekly reports

`scheduler.tf` defines the `weekly-reports-fan-out` schedule (Fridays 12:00 UTC). It assumes `ironwise-weekly-reports-scheduler` to send a fan-out message to the `weekly-reports` queue, and the worker consumes and sends on that queue. After `terraform apply` and before merging, set `WEEKLY_REPORTS_QUEUE_URL` (from `terraform output weekly_reports_queue_url`) on Render for both the API and the worker. Leave `REPORTS_MANUAL_TRIGGER` unset in production. Locally, queue a fan-out with `docker compose exec ironwise-worker python -m app.scripts.send_report_fanout`.
