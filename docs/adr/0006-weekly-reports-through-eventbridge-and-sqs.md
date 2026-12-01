# Weekly reports run from EventBridge Scheduler through SQS

Every Friday each user with an active program gets a report on their past week. Building one means reading five weeks of logged sets and making one OpenAI call, so it can't run in a request, and doing every user in one loop would lose them all on a single timeout or restart.

EventBridge Scheduler fires `cron(0 12 ? * FRI *)` in UTC and puts one `{"type": "fan_out", "scheduled_time": …}` message on the `weekly-reports` SQS queue. The existing worker (ADR-0005) polls that queue in a second thread, pages through users with an active program, and queues one `user_report` message per user. Each user's report is built separately, so retries and the dead-letter queue work per user.

A report covers Friday to Thursday, and the week comes from the schedule's fire time, not from when the worker runs. `completed_at` holds the user's local date. By Friday 12:00 UTC, Thursday has ended in every time zone, so no session lands after its week's report was built.

Python computes every number. The model, `gpt-5-nano` with minimal reasoning, gets a compact summary and writes only the coaching text, in a fixed schema. A week with nothing logged gets a fixed report with no model call. If the model fails validation twice, or on the final SQS attempt, a rule-based fallback is saved instead.

Results go in Postgres (`weekly_reports`, unique on `user_id, week_start`), not Redis: they're a permanent record, not job state. The worker checks for an existing row before doing any work, so duplicate deliveries cost no model calls.

## Considered options

- **Sending raw set logs to the model and letting it analyse them**: many times the tokens, and the model can misstate numbers.
- **A cron endpoint that loops over every user**: one timeout loses every report, and the endpoint would need protecting.
- **Generating on the first Home visit after Friday**: cheapest, but the report is never ready when the user arrives.
- **The OpenAI Batch API**: half the token price, but a submit-then-poll state machine and up to 24 hours of delay, to save cents a week at this scale.
- **Render cron jobs or GitHub Actions schedules**: Render cron is billed and adds a service. GitHub schedules run late and need a public endpoint.
- **Reusing the `program-generation` queue**: report jobs would wait behind programs someone is watching, and the two would share a dead-letter queue.

## Consequences

- Production needs `WEEKLY_REPORTS_QUEUE_URL` on both the API and the worker, because they share the config. It is a required setting, so it must be set on both services before the deploy that includes this change, or they won't start.
- The worker's IAM user can now also send to `weekly-reports`, for the fan-out.
- A session logged later with a date in an already-reported week isn't added to that report.
- Queue settings are declared in both `infra/terraform/sqs.tf` and `infra/elasticmq/elasticmq.conf`, and must be kept in step by hand.
- `POST /api/v1/reports/generate` exists for testing and only works when `REPORTS_MANUAL_TRIGGER=true`. Leave it unset in production.
