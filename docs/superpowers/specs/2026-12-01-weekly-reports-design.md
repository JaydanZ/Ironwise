# Weekly reports

Every Friday, each user with an active program gets a report on their past week: what went well, what improved, what they missed, what to focus on next, and whether to take a lighter week. The home page shows a card when the report is ready, and the card opens a page with the full report.

**Status:** Design approved 2026-12-01. Not planned or started.

## Goals

- A useful weekly review built from the user's own logged data, with every number traceable to the database.
- AI cost kept as low as possible: at most one small model call per active user per week, and no call when there is nothing to analyse.
- Generation that survives retries, duplicate messages and worker restarts without duplicate reports or duplicate model calls.

## Scope

**In scope**

- A Friday schedule that builds one report per user with an active program.
- Metrics computed in Python over this week and a 4-week baseline.
- One `gpt-5-nano` call per report with logged sessions, a fixed report when nothing was logged, and a rule-based fallback when the model fails.
- A `weekly_reports` table, `GET /api/v1/reports/latest`, and a test-only `POST /api/v1/reports/generate`.
- A home page card and a `/weeklyReport` page with an exercise progress chart.
- Terraform, ElasticMQ, README, CHANGELOG and ADR-0006 updates.

**Out of scope**

- The OpenAI Batch API (worth revisiting at thousands of users; see Considered options).
- A list of past reports. Older rows are kept, so a list can be added later without a migration.
- Email or push notifications.
- Per-user time zones.
- Rebuilding a report when a session is later logged with a date in an already-reported week.

## Decisions

### Report week and schedule

- **The job runs Friday at 12:00 UTC, and a report covers Friday to Thursday.** `completed_at` holds the user's local date, and by Friday 12:00 UTC, Thursday has ended in every time zone. A Friday-evening UTC run with a Saturday-to-Friday week was rejected: a late-Friday session in the Americas would arrive after the run, and the next week starts on Saturday, so that session would never appear in any report.
- **The week comes from the schedule's fire time, not the time the worker runs.** `week_end` is the latest Thursday before the fire date, and `week_start = week_end − 6 days`. A message redelivered hours later still builds the same week.
- **Baseline:** the 4 previous Friday-to-Thursday weeks, `[week_start − 28 days, week_start − 1 day]`.
- **Who gets a report:** users whose `active_program` is set and points at a program that isn't soft-deleted. Users with no active program get nothing.

### Data flow

```
EventBridge Scheduler  cron(0 12 ? * FRI *), UTC
  └─▶ SQS weekly-reports  {"type": "fan_out", "scheduled_time": "<aws.scheduler.scheduled-time>"}
        └─▶ worker: page through users with an active program
              └─▶ SQS weekly-reports  {"type": "user_report", "user_id", "week_start"}  (SendMessageBatch, 10 per call)
                    └─▶ worker: report already exists? ack and skip
                          └─▶ build_report(user_id, week_end)
                                ├─ build_metrics()                      pure Python
                                ├─ nothing logged → fixed report         no model call
                                └─ otherwise → one gpt-5-nano call      fallback text if it fails
                          └─▶ insert into weekly_reports, then ack
Home ─▶ GET /reports/latest ─▶ WeeklyReportCard (new / last week's) ─▶ /weeklyReport
```

- **SQS carries work and Postgres holds the result.** Messages carry only the IDs and dates above. This follows ADR-0005, except the result is a permanent record, so it goes in Postgres, not Redis.
- **New queue, same worker process.** A `weekly-reports` queue with a `weekly-reports-dlq` dead-letter queue, using the same visibility timeout and `max_receive_count` (3) as `program-generation`. `backend/worker.py` runs a second polling loop in its own thread, so report jobs never wait behind program generation and there's no new Render service. Both loops honour the existing `stop_requested` flag.
- **The fan-out acks only after every user message is sent.** If it fails partway, SQS redelivers it and users already queued are queued again. The per-user step handles that.
- **Retries are safe.** The table is unique on `(user_id, week_start)`. The worker checks for an existing row before doing any work, and inserts with `ON CONFLICT DO NOTHING`. A duplicate message costs one cheap read and no model call.

### Data model

New table `public.weekly_reports`, added to `backend/supabase/schemas/` with a matching migration:

| column | type | notes |
|---|---|---|
| `id` | uuid | primary key, `gen_random_uuid()` |
| `user_id` | uuid | references `users`, `ON DELETE CASCADE` |
| `program_id` | uuid, nullable | references `workout_programs`, `ON DELETE SET NULL` |
| `week_start` | date | the Friday |
| `week_end` | date | the Thursday |
| `metrics` | jsonb | every number on the report page |
| `insights` | jsonb, nullable | coaching text; null for a fixed report |
| `source` | text | check: `ai`, `template` or `fallback` |
| `model` | text, nullable | for example `gpt-5-nano`; null unless the model was called |
| `input_tokens`, `output_tokens` | integer, nullable | recorded from the model response, to track cost |
| `created_at` | timestamptz | `now()` |

Unique `(user_id, week_start)`, and an index on `(user_id, week_end desc)` for the latest-report read. Row-level security is enabled with an "own rows" policy and grants, matching the other tables. The backend uses the service role, so authorisation is enforced in the route.

### Metrics

These are pure functions in `backend/utils/weeklyReport/metrics.py`. One query reads `completed_workouts` joined with `exercise_set_logs` for `[week_start − 28 days, week_end]`, and the active program's `program_structure` supplies the plan.

- **Matching:** plan days map to weekdays with the existing `utils/streak.get_weekday`. Exercise names are matched case-insensitively after trimming. A plan day name that doesn't parse is ignored, not counted as missed.
- **Units:** weights are converted to kg for comparisons (1 lb = 0.45359237 kg). Each exercise is shown in the unit the user logged most for it in the 5 weeks.

`metrics` contains:

- `attendance`: `planned`, `completed`, `missed_days` (`[{date, day, focus}]`), `extra_sessions`, plus `planned` and `completed` for each baseline week.
- `exercise_completion`: `skipped` (planned exercises not logged in a session this week), `short_sets` (logged fewer sets than planned), and `often_skipped` (exercises skipped in 3 or more of the 5 weeks).
- `progress`: one entry per exercise logged this week:
  - `status`: `improved`, `held`, `dropped` or `new`
  - the change in estimated one-rep max against the baseline best
  - this week's volume against the baseline weekly average
  
  Estimated one-rep max uses the Epley formula already in `utils/lifts`. An exercise with no baseline history is `new`, not "improved by 100%". `held` means within ±2.5% of the baseline best. Sets with no weight count toward reps, not volume.
- `new_prs`: exercises whose best estimated one-rep max this week beats every set in the 365 days before `week_start`. That's the same window as the existing lift-history endpoint (`LIFT_HISTORY_DAYS`), read with one extra query that returns the best set per exercise.
- `streak`: `users.current_streak`.
- `exercise_trends`: up to 8 exercises, the ones logged in the most sessions over the 5 weeks. Each has up to 5 weekly points `{date: week_start, value: best e1RM, set: {weight, unit, reps}}`, one per week with sets. This matches the frontend `ExerciseTrend` shape.
- `rest`: `{suggested: bool, reasons: [...]}`. It's suggested when any of these rules fires:
  - `sustained_load`: 100% attendance in each of the last 4 weeks (this week and the 3 before it), and this week's total volume at or above the baseline weekly average.
  - `strength_drop`: this week's best e1RM is 5% or more below the baseline best on 2 or more exercises, with this week's attendance at 75% or higher.
  - `plateau`: at least 3 exercises in `exercise_trends`, and 60% or more of them stalled. An exercise is stalled when no weekly best in the last 3 weeks (baseline weeks 3–4 and this week) beats its best from baseline weeks 1–2. Exercises with no sets in baseline weeks 1–2 aren't counted.
  
  Rules that need attendance are skipped when `planned` is 0.

### Report building

`build_report(user_id, week_end, *, allow_fallback) -> Report` in `backend/utils/weeklyReport/builder.py` is the single entry point, used by both the worker and the test endpoint.

- **Nothing logged this week:** `source = 'template'`, no model call. The page shows attendance and missed days with fixed copy chosen in code.
- **Something logged:** one call to `ChatOpenAI(model="gpt-5-nano", reasoning_effort="minimal", max_completion_tokens=800)`, with `.with_structured_output(WeeklyInsights, method="json_schema", include_raw=True)`.
  - `minimal` reasoning matters because nano is a reasoning model and bills hidden reasoning as output tokens.
  - Strict JSON-schema mode means the prompt carries no format instructions.
  - `include_raw` gives `usage_metadata`, which is where the token counts come from.
- **Persona:** the fixed instructions open by telling the model to write the coaching text as a professional trainer with over 20 years of experience in weightlifting, bodybuilding, nutrition and calisthenics. Its tone stays direct, specific and encouraging, and it addresses the user as their coach.
- **Prompt input:** fixed coaching instructions first, so OpenAI's automatic prefix caching can apply, then the program name and a compact JSON of the metrics. The JSON leaves out `exercise_trends` points and caps lists at 8 items. Target: roughly 1–1.5k input tokens. The instructions say to use only the numbers given, give no medical advice, and write `rest_note` only when `rest.suggested` is true.
- **`WeeklyInsights`** (`backend/models/reports.py`):
  - `headline`: 80 characters or fewer
  - `wins`: 1–3 items, 140 characters or fewer each
  - `focus_areas`: 1–3 items, 140 characters or fewer each
  - `rest_note`: optional, 200 characters or fewer, and dropped by the builder unless `rest.suggested`
  - `next_week_tip`: 140 characters or fewer
- **Failures:**
  - Output that fails validation is retried once, as `programGenerator.invoke_with_retry` does.
  - If it fails again, the report is saved with `source = 'fallback'` and `insights` built from rules in `metrics`, with the same shape as `WeeklyInsights`.
  - If the OpenAI API errors and `allow_fallback` is false, the error is raised.
- **Numbers are never taken from the model.** The page shows every figure from `metrics`.

### Worker

- `fan_out`: pages through users with an active program, 1000 per page, sends `user_report` messages in batches of 10, then acks.
- `user_report`:
  - If a row already exists, ack.
  - Otherwise call `build_report(..., allow_fallback=receive_count >= 3)`.
  - Before the last attempt, an OpenAI error leaves the message unacked for SQS to redeliver.
  - On the last attempt, the fallback report is saved instead, so the user still gets a report.
  - A database error on the last attempt dead-letters the message, and the user gets no report that week. The error is logged with `user_id` and `week_start`.

### API

- **`GET /api/v1/reports/latest`** requires login and returns `{"report": WeeklyReport | null}`. It's the caller's newest row by `week_end`, with `id`, `week_start`, `week_end`, `created_at`, `source`, `metrics` and `insights`. When there's no report it returns `null`, not 404, so the home page has no error case to handle.
- **`POST /api/v1/reports/generate`** is test-only.
  - **The router is only registered when `REPORTS_MANUAL_TRIGGER=true`.** The flag is a new `Settings` field defaulting to `False`, so production returns 404. It's set to true in `docker-compose.yml` and in local `.env`.
  - It always uses the caller's own data, from the token.
  - Body: `{"week_end"?: date, "persist"?: bool = false}`. `week_end` defaults to the latest Thursday before today (UTC), and setting it replays older weeks.
  - It runs `build_report(..., allow_fallback=False)` synchronously and returns the report with `source`, `model`, `input_tokens` and `output_tokens`. An OpenAI error returns 502.
  - `persist: false` is a dry run that writes nothing, so testing never blocks the Friday job. `persist: true` upserts that week's row.
  - Rate limit: `5/minute` per user, with the existing SlowAPI `user_key`.
- New files follow the existing layout: `routes/reports.py`, `Database/reports.py` and `models/reports.py`.

### Frontend

- **`services/reportsAPI.ts`:** an RTK Query `getLatestReport` endpoint.
- **`utils/reportFreshness.ts`:** `reportFreshness(weekEnd, today): 'new' | 'old'`. It's `'new'` while the local date is before `week_end + 4 days` (the Monday after), so Friday to Sunday, and `'old'` from Monday.
- **`components/home/WeeklyReportCard.tsx`** goes on Home, above `WeekStrip`:
  - **New:** lime accent, "Your weekly report is ready", the headline, and a link to `/weeklyReport`.
  - **Old:** muted styling, "Last week's report", the date range, and the same link.
  - **No report but an active program:** "Your first weekly report arrives Friday."
  - **No active program:** hidden.
  - **Loading:** `skeletonClass`.
- **`routes/weeklyReport.tsx`** is protected with the same `beforeLoad` check as `/home`. In order:
  1. A header with the date range (for example "Nov 20 – Nov 26") and the headline.
  2. Stat tiles: sessions done out of planned, volume against the 4-week average, new PRs, and streak.
  3. Wins and focus areas.
  4. The rest note, highlighted, only when present.
  5. Missed days with their focus.
  6. **Exercise progress as a chart.** It reuses `ExerciseTrendChart`, lazy-loaded the same way as in `ProgressPanel`, with a shadcn `Select` to switch exercise. It defaults to the exercise with the largest absolute change this week. A badge shows the status and the change, for example "+5 kg est. 1RM". An exercise with a single weekly point shows the badge and its best set instead of a chart.
  7. Exercises skipped often.
  
  A fixed report shows only the header, the attendance tile, missed days and the fixed copy. When there's no report, the page links back to Home.
- **`ExerciseTrendChart` change:** an optional `periodLabel` prop for its aria-label, which currently says "in the past year". It defaults to the current text, so `ProgressPanel` doesn't change.
- Styling reuses `panelClass`, `skeletonClass` and the existing palette.

### Infrastructure

- **`infra/terraform/sqs.tf`:** add `weekly_reports` and `weekly_reports_dlq`.
- **`infra/terraform/iam.tf`:**
  - The worker user gets receive, delete and get-attributes on `weekly-reports`, plus send (for the fan-out).
  - A new `aws_iam_role` that the scheduler can assume, with `sqs:SendMessage` on `weekly-reports` only.
- **New `infra/terraform/scheduler.tf`:** `aws_scheduler_schedule` with `cron(0 12 ? * FRI *)`, time zone `UTC`, and flexible window `OFF`. It targets the queue's ARN, and the input is the `fan_out` JSON with `<aws.scheduler.scheduled-time>`.
- **`infra/elasticmq/elasticmq.conf`:** the same two queues, kept in step with `sqs.tf` by hand, as ADR-0005 notes.
- **Config:**
  - `WEEKLY_REPORTS_QUEUE_URL` is a new required `Settings` field. It's set in `docker-compose.yml` and on Render for both the API and the worker. The API needs it only for the shared config.
  - `REPORTS_MANUAL_TRIGGER` as above.
- **New `backend/scripts/send_report_fanout.py`:** sends a `fan_out` message with an optional `--scheduled-time`, so the worker path can be run against ElasticMQ, where there's no scheduler.

## Cost

Assuming about 1.5k input tokens and about 600 output tokens (visible output plus minimal reasoning) per AI report, and gpt-5-nano at about $0.05 per million input tokens and $0.40 per million output, a report costs roughly $0.0003, and 1,000 active users about $0.30 a week. Those prices come from third-party trackers ([Developers Digest](https://www.developersdigest.tech/models/gpt-5-nano), [LLM Reference](https://www.llmreference.com/model/gpt-5-nano/openai-api)); check them against OpenAI's pricing page before launch. Fixed reports and duplicate deliveries cost nothing. EventBridge Scheduler and SQS fall within the AWS free tier at this volume. `input_tokens` and `output_tokens` on each row make real spend a single query.

## Considered options

- **Sending raw workout data to OpenAI and letting it do the analysis** (the original diagram). Rejected: many times the tokens, and the model can misstate numbers. Python computes the facts, and the model only writes the commentary.
- **The scheduler calls an API endpoint that loops over every user.** Rejected: one timeout or restart loses every report, and the endpoint would need protecting from public calls.
- **Generating lazily on the first Home visit after Friday.** The cheapest option, but the report is never ready when the user arrives.
- **The OpenAI Batch API.** About half the token price, but it adds a submit-then-poll state machine and up to 24 hours of delay. At this scale it saves cents a week.
- **A Render cron job, or a GitHub Actions schedule.** Render cron jobs are billed and add a service. GitHub schedules often run late and need a secret-protected endpoint. EventBridge Scheduler is in Terraform, free at this volume, and sends straight to SQS.
- **Reusing the `program-generation` queue with a message type.** Rejected: report jobs would queue behind program generation, and the two would share a dead-letter queue.

## Tests

Only tests of the main flow and real edge cases.

**Backend unit tests** (`backend/tests/test_weekly_report_metrics.py`):

- Week window:
  - A Friday 12:00 UTC fire time gives the Friday-to-Thursday week.
  - A fire time redelivered later gives the same week.
  - A week that spans the change of year works.
- Attendance: missed planned days, extra unplanned sessions, and a plan day name that doesn't parse (ignored).
- Progress:
  - Change against baseline with mixed kg and lb.
  - An exercise with no baseline is `new`.
  - Sets with no weight don't break volume.
- Rest rules: `sustained_load`, `strength_drop` and `plateau` each fire at their threshold and not just below it. They're skipped when `planned` is 0.
- `exercise_trends`: capped at 8 exercises, and a single-week exercise has one valid point.

**Backend integration tests** (moto SQS, a mocked model, the FastAPI test client):

- **Full flow:** a `fan_out` message leads to one `user_report` per active user, then rows:
  - a user with sessions gets `ai`
  - a user with nothing logged gets `template`, and the model is never called
  - a user with no active program gets no row
- **Idempotency:** a duplicate fan-out and a duplicate user message still leave exactly one row per user and week, and one model call.
- **Model failure:** invalid output is retried once, then `fallback` is saved.
- **`GET /reports/latest`:** returns `null` with no report, and never returns another user's report.
- **`POST /reports/generate`:** 404 when the flag is off, a dry run writes nothing, and `persist` overwrites the existing row.

**Frontend** (Vitest and Testing Library):

- `reportFreshness`: Sunday 23:59 to Monday 00:00 local time, and Thursday to Friday when a new report lands.
- `WeeklyReportCard`: the new, old and "first report arrives Friday" states from mocked API responses.
- Report page:
  - An AI report shows the stat tiles, the chart and a working exercise switcher.
  - A fixed report shows missed days and no chart.
  - A single-point exercise shows the badge instead of a chart.

**Manual check:** run `docker compose up`, call `POST /reports/generate` with `persist: true` on a seeded account, and check the card and page. Then run `scripts/send_report_fanout.py` and confirm the worker writes rows.

## Documentation

Updated in the same change, per `AGENTS.md`:

- `README.md`:
  - Features: a "Weekly reports" item.
  - Tech stack: add Amazon EventBridge Scheduler.
- `CHANGELOG.md`: an **Added** entry covering:
  - the route, the endpoints, the migration, the queue and the schedule
  - the `ExerciseTrendChart` prop
  - the test-only endpoint and its flag
  - the new required `WEEKLY_REPORTS_QUEUE_URL`
- `docs/adr/0006-weekly-reports-through-eventbridge-and-sqs.md`: the schedule, the fan-out, Postgres for results, the Friday-to-Thursday week and why, and the late-logged-session limitation.
- `docs/aws-infrastructure.md`: the schedule, the new queues and the scheduler role.

## Rollout

1. Before merging, run `terraform apply` for the queues, IAM changes and schedule. Add `WEEKLY_REPORTS_QUEUE_URL` on Render for the API and the worker, since the setting is required and the services won't start without it. Leave `REPORTS_MANUAL_TRIGGER` unset in production.
2. Merge. GitHub Actions applies the migration on `main`, and the API and the worker deploy.
3. Check that both services started.
4. After the first Friday run:
   - The number of `weekly_reports` rows for that week matches the number of users with an active program.
   - `weekly-reports-dlq` is empty.
   - Summing the token columns gives the real cost.
