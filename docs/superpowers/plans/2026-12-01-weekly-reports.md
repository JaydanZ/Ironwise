# Weekly Reports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Friday, build a weekly training report for each user with an active program, and show it on Home and on a new `/weeklyReport` page.

**Architecture:** EventBridge Scheduler puts a `fan_out` message on a new `weekly-reports` SQS queue. The existing worker, in a second thread, queues one `user_report` message per user with an active program. For each one it computes metrics in Python, makes at most one `gpt-5-nano` call for the coaching text, and writes a row to a new `weekly_reports` table. The frontend reads the latest row through `GET /api/v1/reports/latest`.

**Tech Stack:** FastAPI, Pydantic v2, LangChain `ChatOpenAI`, Supabase (PostgREST), boto3 SQS (moto in tests), Terraform (`aws_scheduler_schedule`), React 19, RTK Query, TanStack Router, Evil Charts via `ExerciseTrendChart`, Vitest and Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-01-weekly-reports-design.md`

## Global Constraints

- Python 3.10 (`backend/Dockerfile`): no `datetime.UTC`, and `datetime.fromisoformat` doesn't accept a trailing `Z`.
- Run backend tests from `backend/` with the project venv active: `python -m pytest tests/<file> -v`. Imports use the `backend.` package prefix (`pytest.ini` sets `pythonpath = ..`).
- Run frontend tests from `frontend/`: `pnpm vitest run <path>`.
- Model: `gpt-5-nano`, `reasoning_effort="minimal"`, `max_completion_tokens=800`, `with_structured_output(WeeklyInsights, method="json_schema", strict=False, include_raw=True)`.
- Schedule: `cron(0 12 ? * FRI *)` in `UTC`. A report covers Friday to Thursday. `week_end` is the latest Thursday strictly before the fire date, and `week_start = week_end − 6 days`. The baseline is the 4 previous Friday-to-Thursday weeks.
- Table `weekly_reports` is unique on `(user_id, week_start)`. `source` is one of `ai`, `template` or `fallback`.
- Persona, verbatim from the spec: "a professional trainer with over 20 years of experience in weightlifting, bodybuilding, nutrition and calisthenics", with a tone that is "direct, specific and encouraging".
- `WeeklyInsights` limits:
  - `headline`: 80 characters or fewer
  - `wins`: 1–3 items, each 140 characters or fewer
  - `focus_areas`: 1–3 items, each 140 characters or fewer
  - `rest_note`: 200 characters or fewer
  - `next_week_tip`: 140 characters or fewer
- Metric thresholds:
  - `held` means within ±2.5% of the baseline best.
  - `sustained_load`: 4 weeks in a row at 100% attendance.
  - `strength_drop`: 5% or more below the baseline best on 2 or more exercises, with attendance at 75% or higher.
  - `plateau`: at least 3 eligible exercises and a stalled share of 60% or more.
  - `exercise_trends`: at most 8 exercises.
  - `often_skipped`: skipped in 3 or more of the 5 weeks.
  - New PRs are measured against the 365 days before `week_start`.
- Estimated one-rep max (Epley) matches the frontend's `estimateOneRepMax`: `weight if reps == 1 else weight * (1 + reps / 30)`. Use `LB_PER_KG = 2.20462`, as the frontend does.
- `POST /api/v1/reports/generate` works only when `REPORTS_MANUAL_TRIGGER=true` (default `False`), and is limited to `5/minute` per user (`user_key`).
- Comments follow `AGENTS.md`: only for a *why* the code can't show, one line each.
- Commit messages follow repo style, a past-tense sentence such as "Added …". No AI attribution lines.

**Deviations from the spec,** decided while reading the code:
- `utils/lifts.py` has no Epley function, so the formula above is implemented in `metrics.py`.
- `getLatestReport` goes in `services/protectedRoutesAPI.ts`, where every other RTK Query endpoint lives, not in a new `reportsAPI.ts`.
- The freshness helper is in `components/weeklyReport/reportDates.ts`, next to its components, following `components/home/weekPlan.ts`.
- `POST /reports/generate` is always registered, but returns 404 and is left out of the OpenAPI docs when the flag is off. This lets tests switch the flag per test.
- `WeeklyInsights.rest_note` is `""` rather than null when there's no note, so the model's JSON schema has every field required.
- The table is declared in `schemas/programs.sql`, which already holds every app table that references `users`.

## Review Focus

1. **A plan exercise whose `sets` isn't a whole number**, such as `"3-4"` from an older or hand-edited program. The report must still build, and that exercise just never counts as short on sets. Test: Task 2, `test_unparseable_planned_sets_never_count_as_short`.
2. **The same exercise named differently in the plan and the log**, such as `"Bench Press"` against `"  bench press"`. It counts as done, not skipped. Test: Task 2, `test_skipped_and_short_sets_this_week_and_often_skipped_across_weeks`, which logs `"  bench press"`.
3. **A session row with no set logs.** The planned day still counts as attended, with no crash. Test: Task 2, `test_a_session_with_no_sets_still_counts_as_attended`.
4. **The model writes a `rest_note` when no rest was suggested.** The saved report has `rest_note == ""`. Test: Task 5, `test_rest_note_is_dropped_when_rest_was_not_suggested`.
5. **PostgREST returning `numeric` weights as strings** (`"100.00"`). They must compare and convert correctly. Test: Task 3, `test_progress_compares_against_baseline_with_mixed_units`, which uses string weights.

---

## File Structure

**Backend (create)**
- `backend/utils/weeklyReport/__init__.py`: empty package marker.
- `backend/utils/weeklyReport/weeks.py`: report-week date maths.
- `backend/utils/weeklyReport/metrics.py`: pure metric functions and `build_metrics`.
- `backend/utils/weeklyReport/insights.py`: prompt, model call with one retry, and fallback text.
- `backend/utils/weeklyReport/builder.py`: `build_report`, which loads data, computes metrics and picks template, AI or fallback.
- `backend/utils/weeklyReport/jobs.py`: handles `fan_out` and `user_report` messages.
- `backend/utils/reportQueue.py`: SQS send, receive and ack for `weekly-reports`.
- `backend/models/reports.py`: `WeeklyInsights` and `WeeklyReport`.
- `backend/Database/reports.py`: Supabase reads and writes for reports.
- `backend/routes/reports.py`: `GET /reports/latest` and `POST /reports/generate`.
- `backend/scripts/send_report_fanout.py`: queues a fan-out by hand.
- `backend/supabase/migrations/20261201120000_add_weekly_reports.sql`
- Tests: `backend/tests/test_weekly_report_weeks.py`, `test_weekly_report_metrics.py`, `test_weekly_report_builder.py`, `test_weekly_report_jobs.py` and `test_report_routes.py`.

**Backend (modify)**
- `backend/config.py`: `WEEKLY_REPORTS_QUEUE_URL` and `REPORTS_MANUAL_TRIGGER`.
- `backend/worker.py`: runs a report polling loop in a second thread.
- `backend/routes/__init__.py` and `backend/main.py`: register `reports_router`.
- `backend/supabase/schemas/programs.sql`: the `weekly_reports` table.
- `backend/tests/conftest.py`: the new env vars.

**Infra (modify or create)**
- `infra/terraform/sqs.tf`, `iam.tf` and `outputs.tf`; new `infra/terraform/scheduler.tf`.
- `infra/elasticmq/elasticmq.conf` and `docker-compose.yml`.

**Frontend (create)**
- `frontend/src/types/weeklyReport.ts`
- `frontend/src/components/weeklyReport/reportDates.ts` with `reportDates.test.ts`
- `frontend/src/components/weeklyReport/reportView.ts`: pure display helpers.
- `frontend/src/components/weeklyReport/WeeklyReportPage.tsx` with `WeeklyReportPage.test.tsx`
- `frontend/src/components/home/WeeklyReportCard.tsx` with `WeeklyReportCard.test.tsx`
- `frontend/src/routes/weeklyReport.tsx`

**Frontend (modify)**
- `frontend/src/services/protectedRoutesAPI.ts`: the `getLatestReport` endpoint.
- `frontend/src/components/home/ExerciseTrendChart.tsx`: a `periodLabel` prop.
- `frontend/src/routes/home.tsx`: renders `WeeklyReportCard`.
- `frontend/src/routeTree.gen.ts`: regenerated.

**Docs**
- `README.md`, `CHANGELOG.md`, `docs/adr/0006-weekly-reports-through-eventbridge-and-sqs.md` and `docs/aws-infrastructure.md`.

---

### Task 1: Report week date maths

**Files:**
- Create: `backend/utils/weeklyReport/__init__.py`, `backend/utils/weeklyReport/weeks.py`
- Test: `backend/tests/test_weekly_report_weeks.py`

**Interfaces:**
- Produces:
  - `week_ending_before(day: date) -> tuple[date, date]`, returning `(week_start, week_end)`
  - `week_for_fire_time(fire_time: str) -> tuple[date, date]`
  - `report_weeks(week_start: date) -> list[tuple[date, date]]`: 5 weeks, oldest first, with the report week last
  - `week_of(day: date, weeks: list[tuple[date, date]]) -> int | None`
  - `BASELINE_WEEKS = 4`

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_weekly_report_weeks.py
from datetime import date

from backend.utils.weeklyReport.weeks import report_weeks, week_ending_before, week_for_fire_time, week_of


def test_friday_noon_fire_time_covers_the_previous_friday_to_thursday():
    assert week_for_fire_time("2026-11-27T12:00:00Z") == (date(2026, 11, 20), date(2026, 11, 26))


def test_fire_time_with_an_offset_is_read_in_utc():
    assert week_for_fire_time("2026-11-27T07:00:00-05:00") == (date(2026, 11, 20), date(2026, 11, 26))


def test_week_spanning_the_change_of_year():
    assert week_for_fire_time("2026-01-02T12:00:00Z") == (date(2025, 12, 26), date(2026, 1, 1))


def test_on_a_thursday_the_week_ends_on_the_thursday_before():
    assert week_ending_before(date(2026, 11, 26)) == (date(2026, 11, 13), date(2026, 11, 19))


def test_report_weeks_are_four_baseline_weeks_then_the_report_week():
    weeks = report_weeks(date(2026, 11, 20))

    assert weeks[0] == (date(2026, 10, 23), date(2026, 10, 29))
    assert weeks[-1] == (date(2026, 11, 20), date(2026, 11, 26))
    assert len(weeks) == 5
    assert week_of(date(2026, 11, 19), weeks) == 3
    assert week_of(date(2026, 11, 27), weeks) is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_weeks.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.utils.weeklyReport'`

- [ ] **Step 3: Write the implementation**

Create an empty `backend/utils/weeklyReport/__init__.py`, then:

```python
# backend/utils/weeklyReport/weeks.py
from datetime import date, datetime, timedelta, timezone

BASELINE_WEEKS = 4
THURSDAY = 3


def week_ending_before(day: date) -> tuple[date, date]:
    days_back = (day.weekday() - THURSDAY - 1) % 7 + 1
    week_end = day - timedelta(days=days_back)
    return week_end - timedelta(days=6), week_end


def week_for_fire_time(fire_time: str) -> tuple[date, date]:
    # Python 3.10's fromisoformat rejects the trailing Z that EventBridge sends
    fired = datetime.fromisoformat(fire_time.replace("Z", "+00:00"))
    return week_ending_before(fired.astimezone(timezone.utc).date())


def report_weeks(week_start: date) -> list[tuple[date, date]]:
    return [
        (week_start - timedelta(days=7 * offset), week_start - timedelta(days=7 * offset - 6))
        for offset in range(BASELINE_WEEKS, -1, -1)
    ]


def week_of(day: date, weeks: list[tuple[date, date]]) -> int | None:
    for index, (start, end) in enumerate(weeks):
        if start <= day <= end:
            return index
    return None
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_weeks.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add backend/utils/weeklyReport/__init__.py backend/utils/weeklyReport/weeks.py backend/tests/test_weekly_report_weeks.py
git commit -m "Added the weekly report week maths"
```

---

### Task 2: Metrics, part 1 (sessions, plan, attendance and exercise completion)

**Files:**
- Create: `backend/utils/weeklyReport/metrics.py`
- Test: `backend/tests/test_weekly_report_metrics.py`

**Interfaces:**
- Consumes: `report_weeks` and `week_of` from Task 1, and `get_weekday` from `backend/utils/streak.py`.
- Produces, in `metrics.py`:
  - `@dataclass(frozen=True) LoggedSet(name: str, reps: int | None, weight: float | None, unit: str)` with the property `is_weighted`
  - `@dataclass(frozen=True) Session(day: date, sets: tuple[LoggedSet, ...])`
  - `parse_sessions(rows: list[dict]) -> list[Session]`
  - `plan_by_weekday(structure: list[dict]) -> dict[int, dict]`
  - `attendance(sessions, plan, weeks) -> dict` with keys `planned`, `completed`, `extra_sessions`, `missed_days` and `baseline` (a list of `{week_start, planned, completed, extra_sessions}`)
  - `exercise_completion(sessions, plan, weeks) -> dict` with keys `skipped`, `short_sets` and `often_skipped`
  - `exercise_key(name: str) -> str`
  - `build_metrics(*, session_rows, structure, week_start, lift_history, streak) -> dict`, which Tasks 3 and 4 extend

Session rows have the shape `{"completed_at": "YYYY-MM-DD", "exercise_set_logs": [{"name", "reps", "weight", "weight_unit"}]}`, the same as `Database/reports.get_report_sessions` in Task 5.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_weekly_report_metrics.py
from datetime import date

import pytest

from backend.utils.weeklyReport.metrics import build_metrics

WEEK_START = date(2026, 11, 20)

PLAN = [
    {"day": "Monday", "focus": "Push", "exercises": [
        {"name": "Bench Press", "sets": 3, "reps": 8},
        {"name": "Overhead Press", "sets": 3, "reps": 8},
    ]},
    {"day": "Wednesday", "focus": "Legs", "exercises": [{"name": "Back Squat", "sets": 3, "reps": 5}]},
    {"day": "Friday", "focus": "Pull", "exercises": [{"name": "Pull-up", "sets": 3, "reps": 8}]},
]


def lift(name, reps, weight=None, unit="kg"):
    return (name, reps, weight, unit)


def row(day, *sets):
    return {"completed_at": day, "exercise_set_logs": [
        {"name": name, "reps": reps, "weight": weight, "weight_unit": unit} for name, reps, weight, unit in sets
    ]}


def metrics(rows, structure=PLAN, history=None, streak=0):
    return build_metrics(session_rows=rows, structure=structure, week_start=WEEK_START, lift_history=history or [], streak=streak)


## Attendance

def test_attendance_counts_missed_planned_days_and_extra_sessions():
    result = metrics([
        row("2026-11-20", lift("Pull-up", 8)),
        row("2026-11-22", lift("Bench Press", 5, 80)),
        row("2026-11-23", lift("Bench Press", 8, 80), lift("Overhead Press", 8, 40)),
    ])

    attendance = result["attendance"]
    assert (attendance["planned"], attendance["completed"], attendance["extra_sessions"]) == (3, 2, 1)
    assert attendance["missed_days"] == [{"date": "2026-11-25", "day": "Wednesday", "focus": "Legs"}]
    assert [week["week_start"] for week in attendance["baseline"]] == ["2026-10-23", "2026-10-30", "2026-11-06", "2026-11-13"]
    assert result["has_sessions"] is True


def test_plan_day_that_does_not_parse_is_ignored():
    structure = PLAN + [{"day": "Leg day", "focus": "Legs", "exercises": [{"name": "Lunge", "sets": 3, "reps": 8}]}]

    assert metrics([], structure=structure)["attendance"]["planned"] == 3


def test_a_session_with_no_sets_still_counts_as_attended():
    result = metrics([row("2026-11-25")])

    assert result["attendance"]["completed"] == 1
    assert result["has_sessions"] is True


def test_nothing_logged_this_week_has_no_sessions():
    result = metrics([row("2026-11-16", lift("Bench Press", 5, 80))])

    assert result["has_sessions"] is False
    assert result["attendance"]["completed"] == 0


## Exercise completion

def test_skipped_and_short_sets_this_week_and_often_skipped_across_weeks():
    result = metrics([
        row("2026-10-26", lift("Bench Press", 8, 80)),
        row("2026-11-02", lift("Bench Press", 8, 80)),
        row("2026-11-23", lift("  bench press", 8, 80), lift("  bench press", 8, 80)),
    ])

    completion = result["exercise_completion"]
    assert completion["skipped"] == [{"date": "2026-11-23", "exercise": "Overhead Press"}]
    assert completion["short_sets"] == [{"date": "2026-11-23", "exercise": "Bench Press", "planned": 3, "logged": 2}]
    assert completion["often_skipped"] == ["Overhead Press"]


def test_unparseable_planned_sets_never_count_as_short():
    structure = [{"day": "Monday", "focus": "Push", "exercises": [{"name": "Bench Press", "sets": "3-4", "reps": 8}]}]

    result = metrics([row("2026-11-23", lift("Bench Press", 8, 80))], structure=structure)

    assert result["exercise_completion"]["short_sets"] == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.utils.weeklyReport.metrics'`

- [ ] **Step 3: Write the implementation**

```python
# backend/utils/weeklyReport/metrics.py
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from ..streak import get_weekday
from .weeks import report_weeks, week_of

DEFAULT_UNIT = "lb"
OFTEN_SKIPPED_MIN_WEEKS = 3


@dataclass(frozen=True)
class LoggedSet:
    name: str
    reps: int | None
    weight: float | None
    unit: str

    @property
    def is_weighted(self) -> bool:
        return bool(self.weight and self.weight > 0 and self.reps and self.reps > 0)


@dataclass(frozen=True)
class Session:
    day: date
    sets: tuple[LoggedSet, ...]


def exercise_key(name: str) -> str:
    return name.strip().lower()


def parse_sessions(rows: list[dict[str, Any]]) -> list[Session]:
    sessions = [
        Session(
            day=date.fromisoformat(row["completed_at"]),
            sets=tuple(
                LoggedSet(
                    name=s["name"].strip(),
                    reps=s.get("reps"),
                    weight=float(s["weight"]) if s.get("weight") is not None else None,
                    unit=s.get("weight_unit") or DEFAULT_UNIT,
                )
                for s in row.get("exercise_set_logs") or []
            ),
        )
        for row in rows
    ]
    return sorted(sessions, key=lambda session: session.day)


def plan_by_weekday(structure: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    plan: dict[int, dict[str, Any]] = {}
    for workout in structure or []:
        weekday = get_weekday(str(workout.get("day", "")))
        if weekday is not None and weekday not in plan:
            plan[weekday] = workout
    return plan


def _days(start: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range(7)]


def _planned_sets(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def attendance(sessions: list[Session], plan: dict[int, dict], weeks: list[tuple[date, date]]) -> dict[str, Any]:
    logged = {session.day for session in sessions}
    history = []
    for start, _ in weeks:
        days = _days(start)
        planned = [day for day in days if day.weekday() in plan]
        history.append({
            "week_start": start.isoformat(),
            "planned": len(planned),
            "completed": sum(day in logged for day in planned),
            "extra_sessions": sum(day in logged and day.weekday() not in plan for day in days),
        })

    this_week = history.pop()
    missed = [
        {"date": day.isoformat(), "day": plan[day.weekday()].get("day"), "focus": plan[day.weekday()].get("focus")}
        for day in _days(weeks[-1][0])
        if day.weekday() in plan and day not in logged
    ]
    return {
        "planned": this_week["planned"],
        "completed": this_week["completed"],
        "extra_sessions": this_week["extra_sessions"],
        "missed_days": missed,
        "baseline": history,
    }


def exercise_completion(sessions: list[Session], plan: dict[int, dict], weeks: list[tuple[date, date]]) -> dict[str, Any]:
    this_week = len(weeks) - 1
    skipped, short_sets = [], []
    skipped_weeks: dict[str, set[int]] = defaultdict(set)
    names: dict[str, str] = {}

    for session in sessions:
        index = week_of(session.day, weeks)
        planned_day = plan.get(session.day.weekday())
        if index is None or planned_day is None:
            continue
        logged = Counter(exercise_key(s.name) for s in session.sets)
        for exercise in planned_day.get("exercises") or []:
            name = str(exercise.get("name", "")).strip()
            if not name:
                continue
            key = exercise_key(name)
            names.setdefault(key, name)
            count = logged.get(key, 0)
            planned = _planned_sets(exercise.get("sets"))
            if count == 0:
                skipped_weeks[key].add(index)
                if index == this_week:
                    skipped.append({"date": session.day.isoformat(), "exercise": name})
            elif count < planned and index == this_week:
                short_sets.append({"date": session.day.isoformat(), "exercise": name, "planned": planned, "logged": count})

    often = sorted(names[key] for key, found in skipped_weeks.items() if len(found) >= OFTEN_SKIPPED_MIN_WEEKS)
    return {"skipped": skipped, "short_sets": short_sets, "often_skipped": often}


def build_metrics(
    *,
    session_rows: list[dict[str, Any]],
    structure: list[dict[str, Any]],
    week_start: date,
    lift_history: list[dict[str, Any]],
    streak: int,
) -> dict[str, Any]:
    weeks = report_weeks(week_start)
    this_week = len(weeks) - 1
    sessions = [session for session in parse_sessions(session_rows) if week_of(session.day, weeks) is not None]
    plan = plan_by_weekday(structure)

    return {
        "week_start": weeks[-1][0].isoformat(),
        "week_end": weeks[-1][1].isoformat(),
        "has_sessions": any(week_of(session.day, weeks) == this_week for session in sessions),
        "attendance": attendance(sessions, plan, weeks),
        "exercise_completion": exercise_completion(sessions, plan, weeks),
        "streak": streak,
    }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add backend/utils/weeklyReport/metrics.py backend/tests/test_weekly_report_metrics.py
git commit -m "Added weekly report attendance and exercise completion metrics"
```

---

### Task 3: Metrics, part 2 (progress, volume, new PRs and exercise trends)

**Files:**
- Modify: `backend/utils/weeklyReport/metrics.py`
- Test: `backend/tests/test_weekly_report_metrics.py` (append)

**Interfaces:**
- Consumes: Task 2's `Session`, `LoggedSet`, `exercise_key` and `build_metrics`.
- Produces: the `build_metrics` output gains these keys:
  - `progress`: a list of `{exercise, measure: "e1rm"|"reps", unit: "kg"|"lb"|None, status: "improved"|"held"|"dropped"|"new", best, baseline_best, change, volume, baseline_volume}`, sorted by exercise name
  - `volume`: `{unit, this_week, baseline_average}`
  - `new_prs`: a list of `{exercise, set: {weight, unit, reps, e1rm}, e1rm, previous, unit}`
  - `exercise_trends`: a list of `{exercise, unit, points: [{date, value, set: {weight, unit, reps, e1rm}}]}`, the same shape as the frontend's `ExerciseTrend`
  
  It also adds the module constants `BASELINE_WEEKS` (re-exported from `weeks.py`) and `MAX_TRENDS = 8`.
- `lift_history` uses the shape that `Database/workouts.get_lift_history` returns in `data`: `[{"date": "YYYY-MM-DD", "exercises": [{"name", "sets": [{"reps", "weight", "weight_unit"}]}]}]`.

- [ ] **Step 1: Write the failing tests** (append to `backend/tests/test_weekly_report_metrics.py`)

```python
## Progress, volume, records and trends

def test_progress_compares_against_baseline_with_mixed_units():
    result = metrics(
        [
            row("2026-11-16", lift("Bench Press", 5, "100.00", "kg")),
            row("2026-11-23", lift("Bench Press", 5, "260.00", "lb"), lift("Bench Press", 5, "250.00", "lb")),
        ],
        history=[{"date": "2026-06-01", "exercises": [
            {"name": "Bench Press", "sets": [{"reps": 5, "weight": 100.0, "weight_unit": "kg"}]},
        ]}],
    )

    bench = next(entry for entry in result["progress"] if entry["exercise"] == "Bench Press")
    assert bench["measure"] == "e1rm"
    assert bench["status"] == "improved"
    assert bench["unit"] == "lb"
    assert bench["best"] == pytest.approx(303.3, abs=0.1)
    assert bench["baseline_best"] == pytest.approx(257.2, abs=0.1)
    assert bench["change"] == pytest.approx(46.1, abs=0.1)
    assert result["volume"]["unit"] == "lb"
    assert result["volume"]["this_week"] == pytest.approx(2550.0, abs=0.1)
    assert result["volume"]["baseline_average"] == pytest.approx(275.6, abs=0.1)
    assert [record["exercise"] for record in result["new_prs"]] == ["Bench Press"]


def test_exercise_without_baseline_is_new_and_never_a_record():
    result = metrics([row("2026-11-23", lift("Deadlift", 5, 140))])

    deadlift = result["progress"][0]
    assert (deadlift["status"], deadlift["baseline_best"], deadlift["change"]) == ("new", None, None)
    assert result["new_prs"] == []


def test_bodyweight_sets_compare_reps_and_add_no_volume():
    result = metrics([
        row("2026-11-13", lift("Pull-up", 8)),
        row("2026-11-20", lift("Pull-up", 8), lift("Pull-up", 10)),
    ])

    pull_up = result["progress"][0]
    assert pull_up["measure"] == "reps"
    assert (pull_up["best"], pull_up["baseline_best"], pull_up["change"], pull_up["status"]) == (10, 8, 2, "improved")
    assert pull_up["volume"] is None
    assert result["volume"]["this_week"] == 0
    assert result["exercise_trends"] == []


def test_exercise_trends_are_capped_at_eight_and_a_single_week_has_one_point():
    result = metrics([row("2026-11-23", *[lift(f"Lift {n}", 5, 50 + n) for n in range(10)])])

    trends = result["exercise_trends"]
    assert [trend["exercise"] for trend in trends] == [f"Lift {n}" for n in range(8)]
    assert trends[0]["points"] == [{
        "date": "2026-11-20",
        "value": pytest.approx(58.3, abs=0.1),
        "set": {"weight": 50.0, "unit": "kg", "reps": 5, "e1rm": pytest.approx(58.3, abs=0.1)},
    }]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: the 4 new tests FAIL with `KeyError: 'progress'` (or `'volume'` / `'exercise_trends'`)

- [ ] **Step 3: Write the implementation**

In `backend/utils/weeklyReport/metrics.py`, change the weeks import to `from .weeks import BASELINE_WEEKS, report_weeks, week_of` and add these constants under `OFTEN_SKIPPED_MIN_WEEKS`:

```python
LB_PER_KG = 2.20462
HELD_BAND = 0.025
RECORD_EPSILON_KG = 0.05
MAX_TRENDS = 8
```

Add these functions above `build_metrics`:

```python
def estimate_one_rep_max(weight: float, reps: int) -> float:
    return weight if reps == 1 else weight * (1 + reps / 30)


def to_kg(weight: float, unit: str) -> float:
    return weight if unit == "kg" else weight / LB_PER_KG


def from_kg(kg: float, unit: str) -> float:
    return kg if unit == "kg" else kg * LB_PER_KG


def _e1rm_kg(logged: LoggedSet) -> float:
    return to_kg(estimate_one_rep_max(logged.weight, logged.reps), logged.unit)


def _set_summary(logged: LoggedSet) -> dict[str, Any]:
    return {
        "weight": logged.weight,
        "unit": logged.unit,
        "reps": logged.reps,
        "e1rm": round(estimate_one_rep_max(logged.weight, logged.reps), 1),
    }


@dataclass
class WeekLog:
    best: LoggedSet | None = None
    best_reps: int = 0
    volume_kg: float = 0.0


def weekly_logs(sessions: list[Session], weeks: list[tuple[date, date]]) -> tuple[dict[str, dict[int, WeekLog]], dict[str, str]]:
    logs: dict[str, dict[int, WeekLog]] = defaultdict(dict)
    names: dict[str, str] = {}
    for session in sessions:
        index = week_of(session.day, weeks)
        if index is None:
            continue
        for logged in session.sets:
            key = exercise_key(logged.name)
            names[key] = logged.name
            log = logs[key].setdefault(index, WeekLog())
            if logged.is_weighted:
                log.volume_kg += to_kg(logged.weight, logged.unit) * logged.reps
                if log.best is None or _e1rm_kg(logged) > _e1rm_kg(log.best):
                    log.best = logged
            elif logged.reps:
                log.best_reps = max(log.best_reps, logged.reps)
    return logs, names


def _most_used(units: Counter) -> str:
    return min(units, key=lambda unit: (-units[unit], unit)) if units else DEFAULT_UNIT


def preferred_units(sessions: list[Session]) -> dict[str, str]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for session in sessions:
        for logged in session.sets:
            if logged.is_weighted:
                counts[exercise_key(logged.name)][logged.unit] += 1
    return {key: _most_used(units) for key, units in counts.items()}


def overall_unit(sessions: list[Session]) -> str:
    return _most_used(Counter(s.unit for session in sessions for s in session.sets if s.is_weighted))


def _status(current: float, baseline: float | None) -> str:
    if baseline is None:
        return "new"
    if baseline <= 0:
        return "improved" if current > 0 else "held"
    ratio = (current - baseline) / baseline
    if ratio > HELD_BAND:
        return "improved"
    if ratio < -HELD_BAND:
        return "dropped"
    return "held"


def progress(logs, names, units, this_week: int) -> list[dict[str, Any]]:
    entries = []
    for key, by_week in logs.items():
        current = by_week.get(this_week)
        if current is None:
            continue
        baseline_logs = [log for index, log in by_week.items() if index < this_week]

        if current.best is not None:
            unit = units[key]
            best_kg = _e1rm_kg(current.best)
            baseline_bests = [_e1rm_kg(log.best) for log in baseline_logs if log.best]
            baseline_kg = max(baseline_bests) if baseline_bests else None
            entries.append({
                "exercise": names[key],
                "measure": "e1rm",
                "unit": unit,
                "status": _status(best_kg, baseline_kg),
                "best": round(from_kg(best_kg, unit), 1),
                "baseline_best": round(from_kg(baseline_kg, unit), 1) if baseline_kg is not None else None,
                "change": round(from_kg(best_kg - baseline_kg, unit), 1) if baseline_kg is not None else None,
                "volume": round(from_kg(current.volume_kg, unit), 1),
                "baseline_volume": round(from_kg(sum(log.volume_kg for log in baseline_logs) / BASELINE_WEEKS, unit), 1),
            })
        elif current.best_reps:
            baseline_reps = [log.best_reps for log in baseline_logs if log.best_reps]
            baseline = max(baseline_reps) if baseline_reps else None
            entries.append({
                "exercise": names[key],
                "measure": "reps",
                "unit": None,
                "status": _status(current.best_reps, baseline),
                "best": current.best_reps,
                "baseline_best": baseline,
                "change": current.best_reps - baseline if baseline is not None else None,
                "volume": None,
                "baseline_volume": None,
            })
    return sorted(entries, key=lambda entry: entry["exercise"].lower())


def volume(logs, unit: str, this_week: int) -> dict[str, Any]:
    this_kg = sum(by_week[this_week].volume_kg for by_week in logs.values() if this_week in by_week)
    baseline_kg = sum(log.volume_kg for by_week in logs.values() for index, log in by_week.items() if index < this_week)
    return {
        "unit": unit,
        "this_week": round(from_kg(this_kg, unit), 1),
        "baseline_average": round(from_kg(baseline_kg / BASELINE_WEEKS, unit), 1),
    }


def prior_bests_kg(lift_history: list[dict[str, Any]], before: date) -> dict[str, float]:
    bests: dict[str, float] = {}
    for entry in lift_history:
        if date.fromisoformat(entry["date"]) >= before:
            continue
        for exercise in entry["exercises"]:
            key = exercise_key(exercise["name"])
            for s in exercise["sets"]:
                kg = to_kg(estimate_one_rep_max(float(s["weight"]), s["reps"]), s["weight_unit"])
                bests[key] = max(bests.get(key, 0.0), kg)
    return bests


def new_prs(logs, names, units, this_week: int, prior: dict[str, float]) -> list[dict[str, Any]]:
    records = []
    for key, by_week in logs.items():
        current = by_week.get(this_week)
        if current is None or current.best is None or key not in prior:
            continue
        best_kg = _e1rm_kg(current.best)
        if best_kg > prior[key] + RECORD_EPSILON_KG:
            unit = units[key]
            records.append({
                "exercise": names[key],
                "set": _set_summary(current.best),
                "e1rm": round(from_kg(best_kg, unit), 1),
                "previous": round(from_kg(prior[key], unit), 1),
                "unit": unit,
            })
    return sorted(records, key=lambda record: record["exercise"].lower())


def exercise_trends(sessions, logs, names, units, weeks) -> list[dict[str, Any]]:
    session_counts: Counter = Counter()
    last_seen: dict[str, date] = {}
    for session in sessions:
        for key in {exercise_key(s.name) for s in session.sets if s.is_weighted}:
            session_counts[key] += 1
            last_seen[key] = session.day

    ranked = sorted(session_counts, key=lambda key: (-session_counts[key], -last_seen[key].toordinal(), key))[:MAX_TRENDS]
    return [
        {
            "exercise": names[key],
            "unit": units[key],
            "points": [
                {
                    "date": weeks[index][0].isoformat(),
                    "value": round(from_kg(_e1rm_kg(log.best), units[key]), 1),
                    "set": _set_summary(log.best),
                }
                for index, log in sorted(logs[key].items())
                if log.best is not None
            ],
        }
        for key in ranked
    ]
```

Replace `build_metrics` with:

```python
def build_metrics(
    *,
    session_rows: list[dict[str, Any]],
    structure: list[dict[str, Any]],
    week_start: date,
    lift_history: list[dict[str, Any]],
    streak: int,
) -> dict[str, Any]:
    weeks = report_weeks(week_start)
    this_week = len(weeks) - 1
    sessions = [session for session in parse_sessions(session_rows) if week_of(session.day, weeks) is not None]
    plan = plan_by_weekday(structure)
    logs, names = weekly_logs(sessions, weeks)
    units = preferred_units(sessions)

    return {
        "week_start": weeks[-1][0].isoformat(),
        "week_end": weeks[-1][1].isoformat(),
        "has_sessions": any(week_of(session.day, weeks) == this_week for session in sessions),
        "attendance": attendance(sessions, plan, weeks),
        "exercise_completion": exercise_completion(sessions, plan, weeks),
        "progress": progress(logs, names, units, this_week),
        "volume": volume(logs, overall_unit(sessions), this_week),
        "new_prs": new_prs(logs, names, units, this_week, prior_bests_kg(lift_history, week_start)),
        "streak": streak,
        "exercise_trends": exercise_trends(sessions, logs, names, units, weeks),
    }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: 10 passed

- [ ] **Step 5: Commit**

```bash
git add backend/utils/weeklyReport/metrics.py backend/tests/test_weekly_report_metrics.py
git commit -m "Added weekly report progress, volume, record and trend metrics"
```

---

### Task 4: Metrics, part 3 (the rest signal)

**Files:**
- Modify: `backend/utils/weeklyReport/metrics.py`
- Test: `backend/tests/test_weekly_report_metrics.py` (append)

**Interfaces:**
- Consumes: Task 3's `attendance`, `volume`, `progress` and `exercise_trends` outputs.
- Produces: `rest_signal(attendance, volume, progress, trends, weeks) -> {"suggested": bool, "reasons": list[str]}`. Reasons come in the order `sustained_load`, `strength_drop`, `plateau`. `build_metrics` gains the key `rest`.

- [ ] **Step 1: Write the failing tests** (append)

```python
## Rest signal

SQUAT_MONDAYS = [
    {"day": "Monday", "focus": "Legs", "exercises": [{"name": "Back Squat", "sets": 1, "reps": 5}]},
]
BASELINE_MONDAYS = ["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16"]


def test_sustained_load_fires_after_four_full_weeks_at_baseline_volume():
    rows = [row(day, lift("Back Squat", 5, 100)) for day in BASELINE_MONDAYS + ["2026-11-23"]]

    assert metrics(rows, structure=SQUAT_MONDAYS)["rest"] == {"suggested": True, "reasons": ["sustained_load"]}


def test_sustained_load_needs_every_one_of_the_last_four_weeks():
    rows = [row(day, lift("Back Squat", 5, 100)) for day in ["2026-10-26", "2026-11-02", "2026-11-16", "2026-11-23"]]

    assert metrics(rows, structure=SQUAT_MONDAYS)["rest"] == {"suggested": False, "reasons": []}


def test_attendance_rules_are_skipped_without_planned_days():
    rows = [row(day, lift("Back Squat", 5, 100)) for day in BASELINE_MONDAYS + ["2026-11-23"]]

    assert metrics(rows, structure=[])["rest"]["reasons"] == []


@pytest.mark.parametrize("this_week, fires", [(95, True), (96, False)])
def test_strength_drop_fires_at_five_percent_on_two_lifts(this_week, fires):
    structure = [{"day": "Monday", "focus": "Full", "exercises": [
        {"name": "Back Squat", "sets": 1, "reps": 1}, {"name": "Bench Press", "sets": 1, "reps": 1},
    ]}]
    rows = [
        row("2026-11-16", lift("Back Squat", 1, 100), lift("Bench Press", 1, 100)),
        row("2026-11-23", lift("Back Squat", 1, this_week), lift("Bench Press", 1, this_week)),
    ]

    assert ("strength_drop" in metrics(rows, structure=structure)["rest"]["reasons"]) is fires


@pytest.mark.parametrize("stalled, fires", [(3, True), (2, False)])
def test_plateau_fires_when_sixty_percent_of_lifts_stall(stalled, fires):
    names = ["A", "B", "C", "D", "E"]
    late = [lift(name, 1, 100 if index < stalled else 105) for index, name in enumerate(names)]
    rows = [
        row("2026-10-26", *[lift(name, 1, 100) for name in names]),
        row("2026-11-09", *[lift(name, 1, 100) for name in names]),
        row("2026-11-23", *late),
    ]

    assert ("plateau" in metrics(rows, structure=[])["rest"]["reasons"]) is fires
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: the 7 new test cases FAIL with `KeyError: 'rest'`

- [ ] **Step 3: Write the implementation**

Add these constants under `MAX_TRENDS`:

```python
SUSTAINED_LOAD_WEEKS = 4
STRENGTH_DROP_RATIO = 0.05
STRENGTH_DROP_MIN_EXERCISES = 2
STRENGTH_DROP_MIN_ATTENDANCE = 0.75
PLATEAU_RECENT_WEEKS = 3
PLATEAU_MIN_EXERCISES = 3
PLATEAU_MIN_SHARE = 0.6
```

Add above `build_metrics`:

```python
def _sustained_load(attendance_summary, volume_summary) -> bool:
    recent = attendance_summary["baseline"][-(SUSTAINED_LOAD_WEEKS - 1):] + [attendance_summary]
    full_weeks = len(recent) == SUSTAINED_LOAD_WEEKS and all(
        week["planned"] > 0 and week["completed"] >= week["planned"] for week in recent
    )
    return (
        full_weeks
        and volume_summary["baseline_average"] > 0
        and volume_summary["this_week"] >= volume_summary["baseline_average"]
    )


def _strength_drop(attendance_summary, progress_entries) -> bool:
    if attendance_summary["planned"] == 0:
        return False
    if attendance_summary["completed"] / attendance_summary["planned"] < STRENGTH_DROP_MIN_ATTENDANCE:
        return False
    dropped = [
        entry for entry in progress_entries
        if entry["measure"] == "e1rm"
        and entry["baseline_best"]
        and entry["best"] <= entry["baseline_best"] * (1 - STRENGTH_DROP_RATIO)
    ]
    return len(dropped) >= STRENGTH_DROP_MIN_EXERCISES


def _plateau(trends, weeks) -> bool:
    index_of = {start.isoformat(): index for index, (start, _) in enumerate(weeks)}
    first_recent = len(weeks) - PLATEAU_RECENT_WEEKS
    eligible = stalled = 0
    for trend in trends:
        early = [p["value"] for p in trend["points"] if index_of[p["date"]] < first_recent]
        recent = [p["value"] for p in trend["points"] if index_of[p["date"]] >= first_recent]
        if not early or not recent:
            continue
        eligible += 1
        stalled += max(recent) <= max(early)
    return eligible >= PLATEAU_MIN_EXERCISES and stalled / eligible >= PLATEAU_MIN_SHARE


def rest_signal(attendance_summary, volume_summary, progress_entries, trends, weeks) -> dict[str, Any]:
    checks = [
        ("sustained_load", _sustained_load(attendance_summary, volume_summary)),
        ("strength_drop", _strength_drop(attendance_summary, progress_entries)),
        ("plateau", _plateau(trends, weeks)),
    ]
    reasons = [name for name, fired in checks if fired]
    return {"suggested": bool(reasons), "reasons": reasons}
```

In `build_metrics`, compute the shared parts once and add `rest`. Replace the body after `units = preferred_units(sessions)` with:

```python
    attendance_summary = attendance(sessions, plan, weeks)
    volume_summary = volume(logs, overall_unit(sessions), this_week)
    progress_entries = progress(logs, names, units, this_week)
    trends = exercise_trends(sessions, logs, names, units, weeks)

    return {
        "week_start": weeks[-1][0].isoformat(),
        "week_end": weeks[-1][1].isoformat(),
        "has_sessions": any(week_of(session.day, weeks) == this_week for session in sessions),
        "attendance": attendance_summary,
        "exercise_completion": exercise_completion(sessions, plan, weeks),
        "progress": progress_entries,
        "volume": volume_summary,
        "new_prs": new_prs(logs, names, units, this_week, prior_bests_kg(lift_history, week_start)),
        "streak": streak,
        "exercise_trends": trends,
        "rest": rest_signal(attendance_summary, volume_summary, progress_entries, trends, weeks),
    }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_metrics.py -v`
Expected: 17 passed

- [ ] **Step 5: Commit**

```bash
git add backend/utils/weeklyReport/metrics.py backend/tests/test_weekly_report_metrics.py
git commit -m "Added the weekly report rest signal"
```

---

### Task 5: Report table, insights and the report builder

**Files:**
- Create: `backend/supabase/migrations/20261201120000_add_weekly_reports.sql`, `backend/models/reports.py`, `backend/Database/reports.py`, `backend/utils/weeklyReport/insights.py`, `backend/utils/weeklyReport/builder.py`
- Modify: `backend/supabase/schemas/programs.sql`
- Test: `backend/tests/test_weekly_report_builder.py`

**Interfaces:**
- Consumes: `build_metrics` and `BASELINE_WEEKS` (Tasks 2–4). Also the existing `find_user_by_id(user_id) -> dict | None`, `get_owned_program(program_id, user_id) -> dict | None` (it returns None for deleted programs or programs owned by someone else), and `get_lift_history(user_id, since) -> {"success", "data"|"error"}`.
- Produces:
  - `models/reports.py`: `WeeklyInsights`, `WeeklyReport` and `ReportSource`
  - `Database/reports.py`:
    - `list_users_with_active_program(offset: int, limit: int) -> list[str]`
    - `get_report_sessions(user_id: str, since: date, until: date) -> list[dict]`
    - `report_exists(user_id: str, week_start: date) -> bool`
    - `insert_report(report: WeeklyReport) -> None` (does nothing if the row exists)
    - `upsert_report(report: WeeklyReport) -> None` (overwrites)
    - `get_latest_report(user_id: str) -> dict | None`
  - `insights.py`:
    - `OPENAI_MODEL`
    - `generate_insights(metrics: dict, program_name: str) -> InsightsResult`
    - `InsightsInvalid(input_tokens, output_tokens)`
    - `fallback_insights(metrics: dict) -> WeeklyInsights`
    - `_structured_llm()`, which tests patch
  - `builder.py`: `build_report(user_id: str, week_end: date, *, allow_fallback: bool) -> WeeklyReport | None`. It returns None when the user has no active program, and raises `openai.APIError` only when `allow_fallback` is False.

- [ ] **Step 1: Write the migration and declarative schema**

```sql
-- backend/supabase/migrations/20261201120000_add_weekly_reports.sql
CREATE TABLE IF NOT EXISTS "public"."weekly_reports" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "user_id" uuid NOT NULL,
    "program_id" uuid,
    "week_start" date NOT NULL,
    "week_end" date NOT NULL,
    "metrics" jsonb NOT NULL,
    "insights" jsonb,
    "source" text NOT NULL,
    "model" text,
    "input_tokens" integer,
    "output_tokens" integer,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "weekly_reports_source_check" CHECK (("source" = ANY (ARRAY['ai'::text, 'template'::text, 'fallback'::text])))
);

ALTER TABLE "public"."weekly_reports" OWNER TO "postgres";

ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_pkey" PRIMARY KEY ("id");
ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_user_id_week_start_key" UNIQUE ("user_id", "week_start");

CREATE INDEX "idx_weekly_reports_user_week_end" ON "public"."weekly_reports" USING btree ("user_id", "week_end" DESC);

ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE CASCADE;
ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_program_id_fkey" FOREIGN KEY ("program_id") REFERENCES "public"."workout_programs"("id") ON DELETE SET NULL;

CREATE POLICY "Users can read their own weekly reports" ON "public"."weekly_reports" FOR SELECT USING (("auth"."uid"() = "user_id"));

ALTER TABLE "public"."weekly_reports" ENABLE ROW LEVEL SECURITY;

GRANT ALL ON TABLE "public"."weekly_reports" TO "anon";
GRANT ALL ON TABLE "public"."weekly_reports" TO "authenticated";
GRANT ALL ON TABLE "public"."weekly_reports" TO "service_role";
```

Add the same statements to `backend/supabase/schemas/programs.sql`, each in its matching block:
- the `CREATE TABLE` after the `workout_streaks` table
- the primary key and unique constraints after the `workout_streaks_pkey` constraint
- `ALTER TABLE … OWNER` with the other owner lines
- the index with the other indexes
- the two foreign keys with the other foreign keys
- the policy with the other policies
- `ENABLE ROW LEVEL SECURITY` with the others
- the three grants at the end

- [ ] **Step 2: Write the failing builder tests**

```python
# backend/tests/test_weekly_report_builder.py
from datetime import date
from types import SimpleNamespace

import httpx
import openai
import pytest

from backend.Database import reports as reports_db
from backend.models.reports import WeeklyInsights
from backend.utils.weeklyReport import builder, insights

WEEK_END = date(2026, 11, 26)
USER = {"id": "user-1", "active_program": "prog-1", "current_streak": 4}
PROGRAM = {
    "id": "prog-1",
    "user_id": "user-1",
    "program_name": "Push Pull Legs",
    "deleted_at": None,
    "program_structure": [{"day": "Monday", "focus": "Push", "exercises": [{"name": "Bench Press", "sets": 1, "reps": 5}]}],
}
INSIGHTS = WeeklyInsights(
    headline="A solid week on the bench",
    wins=["Bench Press is up on your recent best"],
    focus_areas=["Keep every planned Monday"],
    rest_note="",
    next_week_tip="Add 2.5 kg to your bench if the last set felt easy",
)


def row(day, name, reps, weight, unit="kg"):
    return {"completed_at": day, "exercise_set_logs": [{"name": name, "reps": reps, "weight": weight, "weight_unit": unit}]}


def ok(parsed=INSIGHTS):
    return {"raw": SimpleNamespace(usage_metadata={"input_tokens": 1200, "output_tokens": 300}), "parsed": parsed, "parsing_error": None}


def invalid():
    return {"raw": SimpleNamespace(usage_metadata={"input_tokens": 1200, "output_tokens": 300}), "parsed": None, "parsing_error": ValueError("too long")}


def api_down():
    return openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))


class FakeLLM:
    def __init__(self):
        self.outcomes, self.calls, self.default = [], [], ok()

    def invoke(self, messages):
        self.calls.append(messages)
        outcome = self.outcomes.pop(0) if self.outcomes else self.default
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def data(monkeypatch):
    state = SimpleNamespace(sessions=[row("2026-11-23", "Bench Press", 5, "100.00")], program=PROGRAM)
    monkeypatch.setattr(builder, "find_user_by_id", lambda user_id: USER)
    monkeypatch.setattr(builder, "get_owned_program", lambda program_id, user_id: state.program)
    monkeypatch.setattr(reports_db, "get_report_sessions", lambda user_id, since, until: state.sessions)
    monkeypatch.setattr(builder, "get_lift_history", lambda user_id, since: {"success": True, "data": []})
    return state


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(insights, "_structured_llm", lambda: fake)
    return fake


def test_week_with_nothing_logged_is_a_template_report_without_a_model_call(data, llm):
    data.sessions = []

    report = builder.build_report("user-1", WEEK_END, allow_fallback=False)

    assert (report.source, report.insights, report.model) == ("template", None, None)
    assert report.week_start == date(2026, 11, 20)
    assert llm.calls == []


def test_logged_week_gets_ai_insights_and_records_tokens(data, llm):
    report = builder.build_report("user-1", WEEK_END, allow_fallback=False)

    assert report.source == "ai"
    assert report.insights == INSIGHTS
    assert (report.model, report.input_tokens, report.output_tokens) == ("gpt-5-nano", 1200, 300)
    assert report.program_id == "prog-1"
    assert len(llm.calls) == 1
    assert "over 20 years of experience" in llm.calls[0][0][1]


def test_invalid_output_is_retried_once_then_falls_back(data, llm):
    llm.outcomes = [invalid(), invalid()]

    report = builder.build_report("user-1", WEEK_END, allow_fallback=False)

    assert report.source == "fallback"
    assert isinstance(report.insights, WeeklyInsights)
    assert (report.input_tokens, report.output_tokens) == (2400, 600)
    assert len(llm.calls) == 2


def test_api_error_raises_unless_fallback_is_allowed(data, llm):
    llm.default = api_down()

    with pytest.raises(openai.APIError):
        builder.build_report("user-1", WEEK_END, allow_fallback=False)

    report = builder.build_report("user-1", WEEK_END, allow_fallback=True)
    assert report.source == "fallback"
    assert report.insights.wins


def test_rest_note_is_dropped_when_rest_was_not_suggested(data, llm):
    llm.default = ok(INSIGHTS.model_copy(update={"rest_note": "Take a lighter week"}))

    report = builder.build_report("user-1", WEEK_END, allow_fallback=False)

    assert report.insights.rest_note == ""


def test_no_active_program_builds_no_report(data, llm):
    data.program = None

    assert builder.build_report("user-1", WEEK_END, allow_fallback=False) is None
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_builder.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.Database.reports'`

- [ ] **Step 4: Write the models**

```python
# backend/models/reports.py
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

ReportSource = Literal["ai", "template", "fallback"]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class WeeklyInsights(BaseModel):
    headline: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    wins: Annotated[list[Line], Field(min_length=1, max_length=3)]
    focus_areas: Annotated[list[Line], Field(min_length=1, max_length=3)]
    rest_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
    next_week_tip: Line


class WeeklyReport(BaseModel):
    id: str | None = None
    user_id: str
    program_id: str | None
    week_start: date
    week_end: date
    source: ReportSource
    metrics: dict[str, Any]
    insights: WeeklyInsights | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    created_at: datetime | None = None
```

- [ ] **Step 5: Write the database access**

```python
# backend/Database/reports.py
from datetime import date
from typing import Any

from ..models.reports import WeeklyReport
from .supabase import supabase

LATEST_COLUMNS = "id, week_start, week_end, created_at, source, metrics, insights"
SESSION_COLUMNS = "completed_at, exercise_set_logs(name, reps, weight, weight_unit)"
REPORT_CONFLICT = "user_id,week_start"


def list_users_with_active_program(offset: int, limit: int) -> list[str]:
    response = (
        supabase.table("users")
        .select("id")
        .not_.is_("active_program", "null")
        .order("id")
        .range(offset, offset + limit - 1)
        .execute()
    )
    return [row["id"] for row in response.data or []]


def get_report_sessions(user_id: str, since: date, until: date) -> list[dict[str, Any]]:
    response = (
        supabase.table("completed_workouts")
        .select(SESSION_COLUMNS)
        .eq("user_id", user_id)
        .gte("completed_at", since.isoformat())
        .lte("completed_at", until.isoformat())
        .order("completed_at")
        .execute()
    )
    return response.data or []


def report_exists(user_id: str, week_start: date) -> bool:
    response = (
        supabase.table("weekly_reports")
        .select("id")
        .eq("user_id", user_id)
        .eq("week_start", week_start.isoformat())
        .limit(1)
        .execute()
    )
    return bool(response.data)


def _row(report: WeeklyReport) -> dict[str, Any]:
    return report.model_dump(mode="json", exclude={"id", "created_at"})


def insert_report(report: WeeklyReport) -> None:
    supabase.table("weekly_reports").upsert(_row(report), on_conflict=REPORT_CONFLICT, ignore_duplicates=True).execute()


def upsert_report(report: WeeklyReport) -> None:
    supabase.table("weekly_reports").upsert(_row(report), on_conflict=REPORT_CONFLICT).execute()


def get_latest_report(user_id: str) -> dict[str, Any] | None:
    response = (
        supabase.table("weekly_reports")
        .select(LATEST_COLUMNS)
        .eq("user_id", user_id)
        .order("week_end", desc=True)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None
```

- [ ] **Step 6: Write the insights module**

```python
# backend/utils/weeklyReport/insights.py
import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import openai
from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from pydantic import ValidationError

from ...config import get_settings
from ...models.reports import WeeklyInsights

logger = logging.getLogger(__name__)

OPENAI_MODEL = "gpt-5-nano"
MAX_ATTEMPTS = 2
MAX_COMPLETION_TOKENS = 800
PROMPT_LIST_CAP = 8

SYSTEM_PROMPT = """You are a professional trainer with over 20 years of experience in weightlifting, bodybuilding, nutrition and calisthenics, writing a weekly check-in for one of your clients. Write as their coach: direct, specific and encouraging.

Rules:
- Use only the numbers in the week summary. Never invent figures, exercises or sessions.
- headline: one line under 80 characters that sums up the week.
- wins: 1 to 3 things they did well or improved, each under 140 characters.
- focus_areas: 1 to 3 things to work on next week, such as missed sessions, skipped exercises or lifts that dropped, each under 140 characters.
- next_week_tip: one practical tip under 140 characters. It may cover training, recovery or general nutrition. Never give medical advice.
- rest_note: if rest.suggested is true, explain in under 200 characters why a lighter week would help, based on rest.reasons. Otherwise return an empty string.
- "e1rm" is an estimated one-rep max. Status "new" means there's no history to compare yet. Weights are in the units given."""

REST_NOTES = {
    "sustained_load": "You've hit every session for four weeks at high volume. A lighter week, around half your usual sets, will help you recover and keep progressing.",
    "strength_drop": "Several lifts dipped even though you trained consistently, a common sign of fatigue. A lighter week now sets up your next push.",
    "plateau": "Most of your main lifts have stalled for three weeks. A lighter week often helps you break through.",
}


@dataclass
class InsightsResult:
    insights: WeeklyInsights
    input_tokens: int
    output_tokens: int


class InsightsInvalid(Exception):
    def __init__(self, input_tokens: int, output_tokens: int):
        super().__init__("Weekly report insights failed validation")
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


## Built on first use so tests can swap it out without an API key
@lru_cache
def _structured_llm():
    llm = ChatOpenAI(
        api_key=get_settings().OPENAI_API_KEY,
        model=OPENAI_MODEL,
        reasoning_effort="minimal",
        max_completion_tokens=MAX_COMPLETION_TOKENS,
    )
    # Not strict: strict mode rejects some of WeeklyInsights' length limits, so Pydantic checks them and a miss is retried
    return llm.with_structured_output(WeeklyInsights, method="json_schema", strict=False, include_raw=True)


def prompt_summary(metrics: dict[str, Any], program_name: str) -> dict[str, Any]:
    completion = metrics["exercise_completion"]
    by_change = sorted(metrics["progress"], key=lambda entry: abs(entry["change"] or 0), reverse=True)
    return {
        "program": program_name,
        "week": {"start": metrics["week_start"], "end": metrics["week_end"]},
        "attendance": {
            **{key: metrics["attendance"][key] for key in ("planned", "completed", "extra_sessions")},
            "missed_days": metrics["attendance"]["missed_days"][:PROMPT_LIST_CAP],
            "previous_weeks": [
                {"planned": week["planned"], "completed": week["completed"]} for week in metrics["attendance"]["baseline"]
            ],
        },
        "skipped": completion["skipped"][:PROMPT_LIST_CAP],
        "short_sets": completion["short_sets"][:PROMPT_LIST_CAP],
        "often_skipped": completion["often_skipped"][:PROMPT_LIST_CAP],
        "progress": by_change[:PROMPT_LIST_CAP],
        "volume": metrics["volume"],
        "new_prs": metrics["new_prs"][:PROMPT_LIST_CAP],
        "streak": metrics["streak"],
        "rest": metrics["rest"],
    }


def generate_insights(metrics: dict[str, Any], program_name: str) -> InsightsResult:
    summary = json.dumps(prompt_summary(metrics, program_name), separators=(",", ":"))
    messages = [("system", SYSTEM_PROMPT), ("human", f"Week summary (JSON):\n{summary}")]
    input_tokens = output_tokens = 0

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = _structured_llm().invoke(messages)
        except (ValidationError, OutputParserException, openai.LengthFinishReasonError) as error:
            logger.warning("Weekly report insights failed validation (attempt %d): %s", attempt, error)
            continue
        usage = getattr(result["raw"], "usage_metadata", None) or {}
        input_tokens += usage.get("input_tokens", 0)
        output_tokens += usage.get("output_tokens", 0)
        if result["parsed"] is not None and result["parsing_error"] is None:
            return InsightsResult(result["parsed"], input_tokens, output_tokens)
        logger.warning("Weekly report insights failed validation (attempt %d): %s", attempt, result["parsing_error"])

    raise InsightsInvalid(input_tokens, output_tokens)


def _sessions(count: int) -> str:
    return f"{count} session" if count == 1 else f"{count} sessions"


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def fallback_insights(metrics: dict[str, Any]) -> WeeklyInsights:
    attendance = metrics["attendance"]
    logged = attendance["completed"] + attendance["extra_sessions"]
    rest = metrics["rest"]

    headline = (
        f"{attendance['completed']} of {attendance['planned']} planned sessions done"
        if attendance["planned"]
        else f"{_sessions(logged)} logged this week"
    )

    wins = [f"New record on {record['exercise']}" for record in metrics["new_prs"]]
    wins += [f"{entry['exercise']} is up on your recent best" for entry in metrics["progress"] if entry["status"] == "improved"]
    if not wins:
        wins = [f"You showed up for {_sessions(logged)} this week"]

    focus = []
    if attendance["missed_days"]:
        focus.append(f"You missed {_sessions(len(attendance['missed_days']))} you'd planned. Aim to hit every one next week.")
    focus += [f"{name} keeps getting skipped. Try to fit it in." for name in metrics["exercise_completion"]["often_skipped"]]
    focus += [f"{entry['exercise']} dipped below your recent best." for entry in metrics["progress"] if entry["status"] == "dropped"]
    if not focus:
        focus = ["Keep the same schedule and add a little weight where sets felt easy."]

    if rest["suggested"]:
        tip = "Plan a lighter week: keep your schedule but cut each exercise to about half its usual sets."
    elif attendance["missed_days"]:
        tip = "Pick a fixed time for each planned day so sessions don't slip."
    else:
        tip = "Add a small amount of weight or one rep to your main lifts."

    return WeeklyInsights(
        headline=_clip(headline, 80),
        wins=[_clip(win, 140) for win in wins[:3]],
        focus_areas=[_clip(item, 140) for item in focus[:3]],
        rest_note=REST_NOTES[rest["reasons"][0]] if rest["suggested"] else "",
        next_week_tip=tip,
    )
```

- [ ] **Step 7: Write the builder**

```python
# backend/utils/weeklyReport/builder.py
import logging
from datetime import date, timedelta

import openai

from ...Database import reports as reports_db
from ...Database.programs import get_owned_program
from ...Database.users import find_user_by_id
from ...Database.workouts import get_lift_history
from ...models.reports import WeeklyReport
from .insights import OPENAI_MODEL, InsightsInvalid, fallback_insights, generate_insights
from .metrics import BASELINE_WEEKS, build_metrics

logger = logging.getLogger(__name__)

PR_LOOKBACK_DAYS = 365


class ReportDataError(Exception):
    pass


def build_report(user_id: str, week_end: date, *, allow_fallback: bool) -> WeeklyReport | None:
    user = find_user_by_id(user_id)
    program = get_owned_program(user.get("active_program"), user_id) if user else None
    if program is None:
        return None

    week_start = week_end - timedelta(days=6)
    lift_history = get_lift_history(user_id, week_start - timedelta(days=PR_LOOKBACK_DAYS))
    if not lift_history["success"]:
        raise ReportDataError(lift_history["error"])

    metrics = build_metrics(
        session_rows=reports_db.get_report_sessions(user_id, week_start - timedelta(days=7 * BASELINE_WEEKS), week_end),
        structure=program.get("program_structure") or [],
        week_start=week_start,
        lift_history=lift_history["data"],
        streak=user.get("current_streak") or 0,
    )
    report = WeeklyReport(
        user_id=user_id,
        program_id=program["id"],
        week_start=week_start,
        week_end=week_end,
        source="template",
        metrics=metrics,
    )
    if not metrics["has_sessions"]:
        return report

    try:
        result = generate_insights(metrics, program["program_name"])
    except InsightsInvalid as error:
        logger.warning("Weekly report insights for user %s failed twice; using the fallback", user_id)
        return report.model_copy(update={
            "source": "fallback",
            "insights": fallback_insights(metrics),
            "model": OPENAI_MODEL,
            "input_tokens": error.input_tokens,
            "output_tokens": error.output_tokens,
        })
    except openai.APIError:
        if not allow_fallback:
            raise
        logger.exception("OpenAI failed on the last attempt for user %s; using the fallback", user_id)
        return report.model_copy(update={"source": "fallback", "insights": fallback_insights(metrics)})

    insights = result.insights
    if not metrics["rest"]["suggested"]:
        insights = insights.model_copy(update={"rest_note": ""})
    return report.model_copy(update={
        "source": "ai",
        "insights": insights,
        "model": OPENAI_MODEL,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
    })
```

- [ ] **Step 8: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_builder.py -v`
Expected: 6 passed

- [ ] **Step 9: Check that `ChatOpenAI` accepts the cost settings**

Run: `python -c "from langchain_openai import ChatOpenAI; m = ChatOpenAI(api_key='sk-test', model='gpt-5-nano', reasoning_effort='minimal', max_completion_tokens=800); p = m._default_params; print(p.get('reasoning_effort'), p.get('max_completion_tokens') or p.get('max_tokens'))"`
Expected: `minimal 800`. If it prints `None` for the token limit, use `max_tokens=MAX_COMPLETION_TOKENS` in `_structured_llm` and run this again.

- [ ] **Step 10: Run the whole backend suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 11: Commit**

```bash
git add backend/supabase backend/models/reports.py backend/Database/reports.py backend/utils/weeklyReport/insights.py backend/utils/weeklyReport/builder.py backend/tests/test_weekly_report_builder.py
git commit -m "Added the weekly reports table and the report builder"
```

---

### Task 6: Report queue, fan-out and worker thread

**Files:**
- Create: `backend/utils/reportQueue.py`, `backend/utils/weeklyReport/jobs.py`, `backend/scripts/send_report_fanout.py`
- Modify: `backend/config.py`, `backend/worker.py`, `backend/tests/conftest.py`, `docker-compose.yml`, `infra/elasticmq/elasticmq.conf`
- Test: `backend/tests/test_weekly_report_jobs.py`

**Interfaces:**
- Consumes: `build_report` (Task 5), `reports_db.list_users_with_active_program`, `report_exists` and `insert_report` (Task 5), `week_for_fire_time` (Task 1), and `programQueue._client` and `QueueError`.
- Produces:
  - `reportQueue.ReportMessage(body: dict, receive_count: int, receipt_handle: str)`
  - `reportQueue.send_fan_out(scheduled_time: str)`, `send_user_reports(user_ids: list[str], week_start: date)`, `receive() -> ReportMessage | None` and `ack(message)`
  - `reportQueue.RECEIVE_WAIT_SECONDS`
  - `jobs.process_next_report() -> None`, `jobs.MAX_ATTEMPTS = 3` and `jobs.FAN_OUT_PAGE_SIZE = 1000`
  - `Settings.WEEKLY_REPORTS_QUEUE_URL: str`

- [ ] **Step 1: Add the settings and test env**

In `backend/config.py`, add to `Settings` after `PROGRAM_QUEUE_URL: str`:

```python
    WEEKLY_REPORTS_QUEUE_URL: str
    REPORTS_MANUAL_TRIGGER: bool = False
```

In `backend/tests/conftest.py`, add to `TEST_ENV` after `PROGRAM_QUEUE_URL`:

```python
    "WEEKLY_REPORTS_QUEUE_URL": "https://sqs.us-east-1.amazonaws.com/123456789012/weekly-reports",
    "REPORTS_MANUAL_TRIGGER": "true",
```

In `docker-compose.yml`, add to the `x-backend-environment` list after `PROGRAM_QUEUE_URL`:

```yaml
  - WEEKLY_REPORTS_QUEUE_URL=http://elasticmq:9324/000000000000/weekly-reports
  - REPORTS_MANUAL_TRIGGER=true
```

In `infra/elasticmq/elasticmq.conf`, add inside `queues { … }` after `program-generation-dlq {}`:

```
  weekly-reports {
    defaultVisibilityTimeout = 120 seconds
    delay = 0 seconds
    receiveMessageWait = 20 seconds
    deadLettersQueue {
      name = "weekly-reports-dlq"
      maxReceiveCount = 3
    }
  }
  weekly-reports-dlq {}
```

Also add `WEEKLY_REPORTS_QUEUE_URL=http://localhost:9324/000000000000/weekly-reports` to your local `backend/.env`. It's gitignored, so it isn't committed.

- [ ] **Step 2: Write the failing integration tests**

```python
# backend/tests/test_weekly_report_jobs.py
import json
from datetime import date
from types import SimpleNamespace

import boto3
import httpx
import openai
import pytest
from moto import mock_aws

from backend.Database import reports as reports_db
from backend.models.reports import WeeklyInsights
from backend.utils import programQueue, reportQueue
from backend.utils.weeklyReport import builder, insights, jobs

FIRE_TIME = "2026-11-27T12:00:00Z"
WEEK_START = date(2026, 11, 20)
INSIGHTS = WeeklyInsights(
    headline="A solid week on the bench",
    wins=["Bench Press is up on your recent best"],
    focus_areas=["Keep every planned Monday"],
    rest_note="",
    next_week_tip="Add 2.5 kg to your bench if the last set felt easy",
)
PLAN = [{"day": "Monday", "focus": "Push", "exercises": [{"name": "Bench Press", "sets": 1, "reps": 5}]}]
SESSIONS = {"user-active": [{"completed_at": "2026-11-23", "exercise_set_logs": [
    {"name": "Bench Press", "reps": 5, "weight": "100.00", "weight_unit": "kg"},
]}]}


def ok():
    return {"raw": SimpleNamespace(usage_metadata={"input_tokens": 1200, "output_tokens": 300}), "parsed": INSIGHTS, "parsing_error": None}


class FakeLLM:
    def __init__(self):
        self.calls, self.default = [], ok()

    def invoke(self, messages):
        self.calls.append(messages)
        if isinstance(self.default, Exception):
            raise self.default
        return self.default


@pytest.fixture
def queue(monkeypatch):
    with mock_aws():
        sqs = boto3.client("sqs", region_name="us-east-1")
        dlq_url = sqs.create_queue(QueueName="weekly-reports-dlq")["QueueUrl"]
        dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        # 0 s visibility so an unacked message is redelivered on the very next receive
        queue_url = sqs.create_queue(QueueName="weekly-reports", Attributes={
            "VisibilityTimeout": "0",
            "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": str(jobs.MAX_ATTEMPTS)}),
        })["QueueUrl"]
        programQueue._client.cache_clear()
        monkeypatch.setattr(reportQueue, "RECEIVE_WAIT_SECONDS", 0)
        yield SimpleNamespace(sqs=sqs, url=queue_url, dlq_url=dlq_url)
    programQueue._client.cache_clear()


@pytest.fixture
def store(monkeypatch):
    state = SimpleNamespace(rows={}, users=["user-active", "user-idle", "user-deleted"])
    monkeypatch.setattr(jobs, "FAN_OUT_PAGE_SIZE", 2)
    monkeypatch.setattr(reports_db, "list_users_with_active_program", lambda offset, limit: state.users[offset:offset + limit])
    monkeypatch.setattr(reports_db, "report_exists", lambda user_id, week_start: (user_id, week_start) in state.rows)
    monkeypatch.setattr(reports_db, "insert_report", lambda report: state.rows.setdefault((report.user_id, report.week_start), report))
    monkeypatch.setattr(reports_db, "get_report_sessions", lambda user_id, since, until: SESSIONS.get(user_id, []))
    monkeypatch.setattr(builder, "find_user_by_id", lambda user_id: {"id": user_id, "active_program": f"prog-{user_id}", "current_streak": 0})
    monkeypatch.setattr(builder, "get_owned_program", lambda program_id, user_id: None if user_id == "user-deleted" else {
        "id": program_id, "user_id": user_id, "program_name": "Push", "program_structure": PLAN, "deleted_at": None,
    })
    monkeypatch.setattr(builder, "get_lift_history", lambda user_id, since: {"success": True, "data": []})
    return state


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(insights, "_structured_llm", lambda: fake)
    return fake


def waiting(queue, url=None):
    attributes = queue.sqs.get_queue_attributes(
        QueueUrl=url or queue.url,
        AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"],
    )["Attributes"]
    return int(attributes["ApproximateNumberOfMessages"]) + int(attributes["ApproximateNumberOfMessagesNotVisible"])


def drain(queue, limit=50):
    for _ in range(limit):
        if waiting(queue) == 0:
            return
        jobs.process_next_report()
    raise AssertionError("queue never drained")


def test_fan_out_builds_one_report_per_user_with_an_active_program(queue, store, llm):
    reportQueue.send_fan_out(FIRE_TIME)

    drain(queue)

    assert {key: report.source for key, report in store.rows.items()} == {
        ("user-active", WEEK_START): "ai",
        ("user-idle", WEEK_START): "template",
    }
    assert len(llm.calls) == 1


def test_duplicate_fan_out_still_leaves_one_report_and_one_model_call_per_user(queue, store, llm):
    reportQueue.send_fan_out(FIRE_TIME)
    reportQueue.send_fan_out(FIRE_TIME)

    drain(queue)

    assert len(store.rows) == 2
    assert len(llm.calls) == 1


def test_openai_down_on_every_attempt_saves_a_fallback_on_the_last_one(queue, store, llm):
    store.users = ["user-active"]
    llm.default = openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
    reportQueue.send_fan_out(FIRE_TIME)

    drain(queue)

    assert store.rows[("user-active", WEEK_START)].source == "fallback"
    assert len(llm.calls) == jobs.MAX_ATTEMPTS
    assert waiting(queue, queue.dlq_url) == 0
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m pytest tests/test_weekly_report_jobs.py -v`
Expected: FAIL with `ImportError: cannot import name 'reportQueue'`

- [ ] **Step 4: Write the queue module**

```python
# backend/utils/reportQueue.py
import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from ..config import get_settings
from .programQueue import QueueError, _client

RECEIVE_WAIT_SECONDS = 20
SEND_BATCH_SIZE = 10


@dataclass
class ReportMessage:
    body: dict[str, Any]
    receive_count: int
    receipt_handle: str


def _queue_url() -> str:
    return get_settings().WEEKLY_REPORTS_QUEUE_URL


def _send(bodies: list[dict[str, Any]]) -> None:
    try:
        for start in range(0, len(bodies), SEND_BATCH_SIZE):
            batch = bodies[start:start + SEND_BATCH_SIZE]
            response = _client().send_message_batch(
                QueueUrl=_queue_url(),
                Entries=[{"Id": str(index), "MessageBody": json.dumps(body)} for index, body in enumerate(batch)],
            )
            if response.get("Failed"):
                raise QueueError(f"{len(response['Failed'])} report messages weren't sent")
    except (BotoCoreError, ClientError) as error:
        raise QueueError("Couldn't send report messages to the queue") from error


def send_fan_out(scheduled_time: str) -> None:
    _send([{"type": "fan_out", "scheduled_time": scheduled_time}])


def send_user_reports(user_ids: list[str], week_start: date) -> None:
    _send([{"type": "user_report", "user_id": user_id, "week_start": week_start.isoformat()} for user_id in user_ids])


def receive() -> ReportMessage | None:
    response = _client().receive_message(
        QueueUrl=_queue_url(),
        MaxNumberOfMessages=1,
        WaitTimeSeconds=RECEIVE_WAIT_SECONDS,
        MessageSystemAttributeNames=["ApproximateReceiveCount"],
    )
    messages = response.get("Messages", [])
    if not messages:
        return None

    message = messages[0]
    return ReportMessage(
        body=json.loads(message["Body"]),
        receive_count=int(message["Attributes"]["ApproximateReceiveCount"]),
        receipt_handle=message["ReceiptHandle"],
    )


def ack(message: ReportMessage) -> None:
    _client().delete_message(QueueUrl=_queue_url(), ReceiptHandle=message.receipt_handle)
```

- [ ] **Step 5: Write the job handlers**

```python
# backend/utils/weeklyReport/jobs.py
import logging
from datetime import date, timedelta

from ...Database import reports as reports_db
from .. import reportQueue
from ..reportQueue import ReportMessage
from .builder import build_report
from .weeks import week_for_fire_time

logger = logging.getLogger(__name__)

## Matches max_receive_count in infra/terraform; on this delivery SQS won't redeliver, it dead-letters
MAX_ATTEMPTS = 3
FAN_OUT_PAGE_SIZE = 1000


def process_next_report() -> None:
    message = reportQueue.receive()
    if message is None:
        return

    kind = message.body.get("type")
    if kind == "fan_out":
        _fan_out(message)
    elif kind == "user_report":
        _user_report(message)
    else:
        logger.error("Dropping a weekly report message of unknown type %r", kind)
        reportQueue.ack(message)


def _fan_out(message: ReportMessage) -> None:
    week_start, _ = week_for_fire_time(message.body["scheduled_time"])
    offset = 0
    while True:
        user_ids = reports_db.list_users_with_active_program(offset, FAN_OUT_PAGE_SIZE)
        reportQueue.send_user_reports(user_ids, week_start)
        if len(user_ids) < FAN_OUT_PAGE_SIZE:
            break
        offset += FAN_OUT_PAGE_SIZE
    reportQueue.ack(message)


def _user_report(message: ReportMessage) -> None:
    user_id = message.body["user_id"]
    week_start = date.fromisoformat(message.body["week_start"])

    # At-least-once delivery: a duplicate is acked before any work or model call
    if reports_db.report_exists(user_id, week_start):
        reportQueue.ack(message)
        return

    try:
        report = build_report(user_id, week_start + timedelta(days=6), allow_fallback=message.receive_count >= MAX_ATTEMPTS)
        if report is not None:
            reports_db.insert_report(report)
    except Exception:
        # Left unacked: SQS redelivers it, then dead-letters it after the last attempt
        logger.exception("Weekly report for user %s, week %s failed (attempt %d)", user_id, week_start, message.receive_count)
        return
    reportQueue.ack(message)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/test_weekly_report_jobs.py -v`
Expected: 3 passed

- [ ] **Step 7: Run the report loop in the worker**

Replace `main()` in `backend/worker.py`, add `import threading` to its imports, and add `from .utils.weeklyReport.jobs import process_next_report` after the existing `from .utils.programGenerator import generate_program`:

```python
def run_loop(name: str, step) -> None:
    while not stop_requested:
        try:
            step()
        except Exception:
            # A Redis or SQS outage shouldn't kill the worker; the unacked message comes back later
            logger.exception("%s iteration failed", name)
            time.sleep(ERROR_BACKOFF_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    # Its own thread, so a fan-out of many users never delays a program someone is waiting on
    reports = threading.Thread(target=run_loop, args=("Weekly report", process_next_report), daemon=True)
    reports.start()

    logger.info("Program generation and weekly report worker started")
    run_loop("Program generation", process_next)
    reports.join()
    logger.info("Worker stopped")
```

- [ ] **Step 8: Write the fan-out script**

```python
# backend/scripts/send_report_fanout.py
import argparse
from datetime import datetime, timezone

from ..utils import reportQueue


def main() -> None:
    parser = argparse.ArgumentParser(description="Queue a weekly report fan-out, as the Friday schedule does.")
    parser.add_argument(
        "--scheduled-time",
        default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        help="ISO time the schedule fired at; the report covers the Friday-to-Thursday week before it",
    )
    args = parser.parse_args()
    reportQueue.send_fan_out(args.scheduled_time)
    print(f"Queued a weekly report fan-out for {args.scheduled_time}")


if __name__ == "__main__":
    main()
```

Run it locally with `docker compose exec ironwise-worker python -m app.scripts.send_report_fanout`.

- [ ] **Step 9: Run the whole backend suite**

Run: `python -m pytest -q`
Expected: all tests pass, including `test_program_generation_jobs.py`, whose `worker.process_next` is unchanged.

- [ ] **Step 10: Commit**

```bash
git add backend/config.py backend/tests/conftest.py backend/utils/reportQueue.py backend/utils/weeklyReport/jobs.py backend/worker.py backend/scripts/send_report_fanout.py backend/tests/test_weekly_report_jobs.py docker-compose.yml infra/elasticmq/elasticmq.conf
git commit -m "Built weekly reports from a queued fan-out in the worker"
```

---

### Task 7: Report API routes

**Files:**
- Create: `backend/routes/reports.py`
- Modify: `backend/routes/__init__.py`, `backend/main.py`
- Test: `backend/tests/test_report_routes.py`

**Interfaces:**
- Consumes: `get_latest_report` and `upsert_report` (Task 5), `build_report` (Task 5), `week_ending_before` (Task 1), `Settings.REPORTS_MANUAL_TRIGGER` (Task 6), and `limiter` and `user_key`.
- Produces:
  - `GET /api/v1/reports/latest` returns `{"report": {id, week_start, week_end, created_at, source, metrics, insights} | null}`.
  - `POST /api/v1/reports/generate` takes `{"week_end"?: "YYYY-MM-DD", "persist"?: bool}` and returns the `WeeklyReport` JSON without `user_id`. It returns 404 when the flag is off or there's no active program, 502 on an OpenAI error, and 429 over the rate limit.
  - `routes.reports.manual_trigger_enabled() -> bool`, which tests patch.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_report_routes.py
from datetime import date

import httpx
import jwt
import openai
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.models.reports import WeeklyReport
from backend.routes import reports as reports_routes

LATEST_URL = "/api/v1/reports/latest"
GENERATE_URL = "/api/v1/reports/generate"
STORED = {"id": "report-2", "week_start": "2026-11-20", "week_end": "2026-11-26", "created_at": "2026-11-27T12:00:05+00:00",
          "source": "template", "metrics": {"has_sessions": False}, "insights": None}


def auth_header(user_id):
    token = jwt.encode({"sub": user_id}, "test-jwt-secret-key-that-is-long-enough", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def built_report(user_id, week_end):
    return WeeklyReport(user_id=user_id, program_id="prog-1", week_start=date(2026, 11, 20), week_end=week_end,
                        source="ai", metrics={"has_sessions": True}, model="gpt-5-nano", input_tokens=1200, output_tokens=300)


@pytest.fixture
def client(monkeypatch):
    test_client = TestClient(app)
    test_client.saved, test_client.built = [], []

    def fake_build(user_id, week_end, *, allow_fallback):
        test_client.built.append((user_id, week_end, allow_fallback))
        return built_report(user_id, week_end)

    monkeypatch.setattr(reports_routes, "get_latest_report", lambda user_id: STORED if user_id == "user-2" else None)
    monkeypatch.setattr(reports_routes, "build_report", fake_build)
    monkeypatch.setattr(reports_routes, "upsert_report", test_client.saved.append)
    return test_client


def test_latest_is_null_without_a_report_and_never_another_users(client):
    assert client.get(LATEST_URL, headers=auth_header("user-1")).json() == {"report": None}
    assert client.get(LATEST_URL, headers=auth_header("user-2")).json() == {"report": STORED}


def test_generate_is_not_found_when_the_flag_is_off(client, monkeypatch):
    monkeypatch.setattr(reports_routes, "manual_trigger_enabled", lambda: False)

    response = client.post(GENERATE_URL, json={}, headers=auth_header("user-1"))

    assert response.status_code == 404
    assert client.built == []


def test_dry_run_returns_the_report_without_saving(client):
    response = client.post(GENERATE_URL, json={"week_end": "2026-11-26"}, headers=auth_header("user-1"))

    assert response.status_code == 200
    body = response.json()
    assert (body["source"], body["input_tokens"], body["output_tokens"]) == ("ai", 1200, 300)
    assert "user_id" not in body
    assert client.built == [("user-1", date(2026, 11, 26), False)]
    assert client.saved == []


def test_persist_overwrites_that_weeks_row(client):
    client.post(GENERATE_URL, json={"week_end": "2026-11-26", "persist": True}, headers=auth_header("user-1"))

    assert [report.user_id for report in client.saved] == ["user-1"]


def test_generate_without_an_active_program_or_with_openai_down(client, monkeypatch):
    monkeypatch.setattr(reports_routes, "build_report", lambda user_id, week_end, *, allow_fallback: None)
    assert client.post(GENERATE_URL, json={}, headers=auth_header("user-1")).status_code == 404

    def openai_down(user_id, week_end, *, allow_fallback):
        raise openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))

    monkeypatch.setattr(reports_routes, "build_report", openai_down)
    assert client.post(GENERATE_URL, json={}, headers=auth_header("user-1")).status_code == 502
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_report_routes.py -v`
Expected: FAIL with `ImportError: cannot import name 'reports' from 'backend.routes'`

- [ ] **Step 3: Write the routes**

```python
# backend/routes/reports.py
import logging
from datetime import date, datetime, timezone

import openai
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..config import get_settings
from ..Database.reports import get_latest_report, upsert_report
from ..middleware.authenticateToken import get_current_user
from ..utils.limiter import limiter, user_key
from ..utils.weeklyReport.builder import build_report
from ..utils.weeklyReport.weeks import week_ending_before

logger = logging.getLogger(__name__)


class GenerateReportRequest(BaseModel):
    week_end: date | None = None
    persist: bool = False


reports_router = APIRouter(
    prefix="/reports",
    tags=["reports"]
)


@reports_router.get("/latest", status_code=200)
async def latest_report(user_id: str = Depends(get_current_user)):
    return {"report": get_latest_report(user_id)}


def manual_trigger_enabled() -> bool:
    return get_settings().REPORTS_MANUAL_TRIGGER


def require_manual_trigger():
    if not manual_trigger_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


## Testing aid: runs the worker's pipeline on the caller's own data, so it must stay off in production
@reports_router.post(
    "/generate",
    status_code=200,
    dependencies=[Depends(require_manual_trigger)],
    include_in_schema=get_settings().REPORTS_MANUAL_TRIGGER,
)
@limiter.limit("5/minute", key_func=user_key)
def generate_report(request: Request, body: GenerateReportRequest, user_id: str = Depends(get_current_user)):
    week_end = body.week_end or week_ending_before(datetime.now(timezone.utc).date())[1]
    try:
        report = build_report(user_id, week_end, allow_fallback=False)
    except openai.APIError:
        logger.exception("Manual weekly report for user %s failed at OpenAI", user_id)
        raise HTTPException(status_code=502, detail="The AI service failed, try again")
    if report is None:
        raise HTTPException(status_code=404, detail="No active program")
    if body.persist:
        upsert_report(report)
    return report.model_dump(mode="json", exclude={"user_id"})
```

In `backend/routes/__init__.py`, add after the `users_router` import:

```python
from .reports import reports_router
```

In `backend/main.py`, change the routes import to `from .routes import auth_router, programs_router, workouts_router, users_router, reports_router` and add after `api_v1_router.include_router(workouts_router)`:

```python
api_v1_router.include_router(reports_router)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_report_routes.py -v`
Expected: 5 passed

- [ ] **Step 5: Run the whole backend suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add backend/routes/reports.py backend/routes/__init__.py backend/main.py backend/tests/test_report_routes.py
git commit -m "Added the weekly report endpoints"
```

---

### Task 8: Terraform for the queue, IAM and schedule

**Files:**
- Create: `infra/terraform/scheduler.tf`
- Modify: `infra/terraform/sqs.tf`, `infra/terraform/iam.tf`, `infra/terraform/outputs.tf`

**Interfaces:**
- Produces: the queues `weekly-reports` and `weekly-reports-dlq`; worker IAM with receive, delete, change-visibility and send on `weekly-reports`; and the role `ironwise-weekly-reports-scheduler` used by the schedule `weekly-reports-fan-out`. The outputs are `weekly_reports_queue_url` and `weekly_reports_dlq_url`.

- [ ] **Step 1: Add the queues** (append to `infra/terraform/sqs.tf`)

```hcl
resource "aws_sqs_queue" "weekly_reports_dlq" {
  name                      = "weekly-reports-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "weekly_reports" {
  name                       = "weekly-reports"
  visibility_timeout_seconds = var.visibility_timeout_seconds
  receive_wait_time_seconds  = 20
  message_retention_seconds  = 86400

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.weekly_reports_dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}
```

- [ ] **Step 2: Give the worker the report queue** (in `infra/terraform/iam.tf`)

Replace `data "aws_iam_policy_document" "worker_consume"` with:

```hcl
data "aws_iam_policy_document" "worker_consume" {
  statement {
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:ChangeMessageVisibility",
    ]
    resources = [aws_sqs_queue.program_generation.arn, aws_sqs_queue.weekly_reports.arn]
  }

  # The fan-out queues one message per user back onto the same queue
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.weekly_reports.arn]
  }
}
```

- [ ] **Step 3: Add the schedule and its role**

```hcl
# infra/terraform/scheduler.tf
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "weekly_reports_scheduler" {
  name               = "ironwise-weekly-reports-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "scheduler_send" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.weekly_reports.arn]
  }
}

resource "aws_iam_role_policy" "weekly_reports_scheduler_send" {
  name   = "weekly-reports-send"
  role   = aws_iam_role.weekly_reports_scheduler.id
  policy = data.aws_iam_policy_document.scheduler_send.json
}

# Fridays 12:00 UTC: Thursday has ended in every time zone, so the Friday-to-Thursday week is complete
resource "aws_scheduler_schedule" "weekly_reports" {
  name                         = "weekly-reports-fan-out"
  schedule_expression          = "cron(0 12 ? * FRI *)"
  schedule_expression_timezone = "UTC"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sqs_queue.weekly_reports.arn
    role_arn = aws_iam_role.weekly_reports_scheduler.arn
    input = jsonencode({
      type           = "fan_out"
      scheduled_time = "<aws.scheduler.scheduled-time>"
    })
  }
}
```

- [ ] **Step 4: Add the outputs** (append to `infra/terraform/outputs.tf`)

```hcl
output "weekly_reports_queue_url" {
  value = aws_sqs_queue.weekly_reports.url
}

output "weekly_reports_dlq_url" {
  value = aws_sqs_queue.weekly_reports_dlq.url
}
```

- [ ] **Step 5: Validate**

Run: `cd infra/terraform && terraform fmt -check && terraform validate`
Expected: no `fmt` output and `Success! The configuration is valid.` Don't run `terraform apply`; that's part of rollout.

- [ ] **Step 6: Commit**

```bash
git add infra/terraform/sqs.tf infra/terraform/iam.tf infra/terraform/scheduler.tf infra/terraform/outputs.tf
git commit -m "Added the weekly report queue and Friday schedule to Terraform"
```

---

### Task 9: Frontend types, API endpoint and report dates

**Files:**
- Create: `frontend/src/types/weeklyReport.ts`, `frontend/src/components/weeklyReport/reportDates.ts`
- Modify: `frontend/src/services/protectedRoutesAPI.ts`
- Test: `frontend/src/components/weeklyReport/reportDates.test.ts`

**Interfaces:**
- Consumes: `localDateString` from `@/hooks/useWorkoutSession`, `parseLogDate` from `@/components/training/workoutHistory`, and `BestSet` and `ExerciseTrend` from `@/components/home/progress`.
- Produces:
  - The types `WeeklyReport`, `ReportMetrics`, `WeeklyInsights`, `ExerciseProgress` and `LatestReportResponse`
  - `useGetLatestReportQuery()`
  - `reportFreshness(weekEnd: string, today: Date): 'new' | 'old'`
  - `formatWeekRange(weekStart: string, weekEnd: string): string`
  - `formatDay(value: string): string`

- [ ] **Step 1: Write the failing tests**

```ts
// frontend/src/components/weeklyReport/reportDates.test.ts
import { describe, expect, it } from 'vitest'
import { formatWeekRange, reportFreshness } from './reportDates'

// Week of Fri 20 Nov to Thu 26 Nov 2026
const WEEK_END = '2026-11-26'

describe('reportFreshness', () => {
  it('is new from the Friday it lands until Sunday night', () => {
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 27, 0, 0))).toBe('new')
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 29, 23, 59))).toBe('new')
  })

  it('is old from Monday until the next report lands', () => {
    expect(reportFreshness(WEEK_END, new Date(2026, 10, 30, 0, 0))).toBe('old')
    expect(reportFreshness(WEEK_END, new Date(2026, 11, 3, 23, 59))).toBe('old')
  })
})

describe('formatWeekRange', () => {
  it('shows both ends of the week', () => {
    expect(formatWeekRange('2026-11-20', WEEK_END)).toBe('Nov 20 – Nov 26')
  })
})
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pnpm vitest run src/components/weeklyReport/reportDates.test.ts`
Expected: FAIL with `Failed to resolve import "./reportDates"`

- [ ] **Step 3: Write the types**

```ts
// frontend/src/types/weeklyReport.ts
import type { BestSet, ExerciseTrend } from '@/components/home/progress'
import type { WeightUnit } from './workoutSession'

export type ReportSource = 'ai' | 'template' | 'fallback'
export type ProgressStatus = 'improved' | 'held' | 'dropped' | 'new'
export type RestReason = 'sustained_load' | 'strength_drop' | 'plateau'

export interface WeekAttendance {
  week_start: string
  planned: number
  completed: number
  extra_sessions: number
}

export interface MissedDay {
  date: string
  day: string | null
  focus: string | null
}

export interface ExerciseProgress {
  exercise: string
  measure: 'e1rm' | 'reps'
  unit: WeightUnit | null
  status: ProgressStatus
  best: number
  baseline_best: number | null
  change: number | null
  volume: number | null
  baseline_volume: number | null
}

export interface NewRecord {
  exercise: string
  set: BestSet
  e1rm: number
  previous: number
  unit: WeightUnit
}

export interface ReportMetrics {
  week_start: string
  week_end: string
  has_sessions: boolean
  attendance: {
    planned: number
    completed: number
    extra_sessions: number
    missed_days: MissedDay[]
    baseline: WeekAttendance[]
  }
  exercise_completion: {
    skipped: { date: string; exercise: string }[]
    short_sets: { date: string; exercise: string; planned: number; logged: number }[]
    often_skipped: string[]
  }
  progress: ExerciseProgress[]
  volume: { unit: WeightUnit; this_week: number; baseline_average: number }
  new_prs: NewRecord[]
  streak: number
  exercise_trends: ExerciseTrend[]
  rest: { suggested: boolean; reasons: RestReason[] }
}

export interface WeeklyInsights {
  headline: string
  wins: string[]
  focus_areas: string[]
  rest_note: string
  next_week_tip: string
}

export interface WeeklyReport {
  id: string
  week_start: string
  week_end: string
  created_at: string
  source: ReportSource
  metrics: ReportMetrics
  insights: WeeklyInsights | null
}

export interface LatestReportResponse {
  report: WeeklyReport | null
}
```

- [ ] **Step 4: Write the date helpers**

```ts
// frontend/src/components/weeklyReport/reportDates.ts
import { localDateString } from '@/hooks/useWorkoutSession'
import { parseLogDate } from '@/components/training/workoutHistory'

export type ReportFreshness = 'new' | 'old'

// week_end is a Thursday; the report turns old on the Monday after
const DAYS_UNTIL_OLD = 4

export const reportFreshness = (
  weekEnd: string,
  today: Date
): ReportFreshness => {
  const turnsOld = parseLogDate(weekEnd)
  if (!turnsOld) return 'old'
  turnsOld.setDate(turnsOld.getDate() + DAYS_UNTIL_OLD)
  return localDateString(today) < localDateString(turnsOld) ? 'new' : 'old'
}

export const formatDay = (value: string): string =>
  parseLogDate(value)?.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric'
  }) ?? value

export const formatWeekRange = (weekStart: string, weekEnd: string): string =>
  `${formatDay(weekStart)} – ${formatDay(weekEnd)}`
```

- [ ] **Step 5: Add the API endpoint**

In `frontend/src/services/protectedRoutesAPI.ts`:
- Add `import { LatestReportResponse } from '@/types/weeklyReport'` after the `@/types/workoutSession` import.
- Add `'WeeklyReport'` to `tagTypes` after `'WorkoutHistory'`.
- Add this endpoint after `getLiftHistory`:

```ts
    getLatestReport: builder.query<LatestReportResponse, void>({
      query: () => '/reports/latest',
      providesTags: ['WeeklyReport']
    }),
```

- Add `useGetLatestReportQuery,` to the exported hooks after `useGetLiftHistoryQuery,`.

- [ ] **Step 6: Run the tests and type-check**

Run: `pnpm vitest run src/components/weeklyReport/reportDates.test.ts && pnpm typecheck`
Expected: 3 passed and no type errors.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/types/weeklyReport.ts frontend/src/components/weeklyReport/reportDates.ts frontend/src/components/weeklyReport/reportDates.test.ts frontend/src/services/protectedRoutesAPI.ts
git commit -m "Added the weekly report types, endpoint and date helpers"
```

---

### Task 10: Weekly report page with the exercise progress chart

**Files:**
- Create: `frontend/src/components/weeklyReport/reportView.ts`, `frontend/src/components/weeklyReport/WeeklyReportPage.tsx`, `frontend/src/routes/weeklyReport.tsx`
- Modify: `frontend/src/components/home/ExerciseTrendChart.tsx`, `frontend/src/routeTree.gen.ts` (generated)
- Test: `frontend/src/components/weeklyReport/WeeklyReportPage.test.tsx`

**Interfaces:**
- Consumes: `useGetLatestReportQuery` and `formatWeekRange`/`formatDay` (Task 9), `ExerciseTrendChart`, `formatWeight`, the `Select` parts from `@/components/ui/select`, and `panelClass`, `panelHeaderClass`, `panelTitleClass`, `primaryButtonClass` and `skeletonClass`.
- Produces:
  - `WeeklyReportPage` (named export)
  - the route `/weeklyReport`
  - an `ExerciseTrendChart` prop `periodLabel?: string`, defaulting to `'sessions in the past year'`
  - `reportView.ts`: `STATUS_LABELS`, `progressFor(progress, exercise)`, `changeLabel(entry)` and `defaultTrendExercise(metrics)`

- [ ] **Step 1: Write the failing tests**

```tsx
// frontend/src/components/weeklyReport/WeeklyReportPage.test.tsx
// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import type { ExerciseTrend } from '@/components/home/progress'
import type { WeeklyReport } from '@/types/weeklyReport'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { WeeklyReportPage } from './WeeklyReportPage'

vi.mock('@/services/protectedRoutesAPI', () => ({
  useGetLatestReportQuery: vi.fn()
}))
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => vi.fn() }))
vi.mock('@/components/home/ExerciseTrendChart', () => ({
  ExerciseTrendChart: ({ trend }: { trend: ExerciseTrend }) => (
    <div data-testid="trend-chart">{trend.exercise}</div>
  )
}))
// Radix Select needs pointer APIs happy-dom lacks; a native select exercises the same wiring
vi.mock('@/components/ui/select', () => ({
  Select: ({
    value,
    onValueChange,
    children
  }: {
    value: string
    onValueChange: (value: string) => void
    children: ReactNode
  }) => (
    <select
      aria-label="Exercise"
      value={value}
      onChange={(event) => onValueChange(event.target.value)}
    >
      {children}
    </select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children: ReactNode }) => <>{children}</>,
  SelectItem: ({ value, children }: { value: string; children: ReactNode }) => (
    <option value={value}>{children}</option>
  )
}))

const WEEKS = ['2026-10-23', '2026-10-30', '2026-11-06', '2026-11-13', '2026-11-20']

const trend = (exercise: string, values: number[]): ExerciseTrend => ({
  exercise,
  unit: 'kg',
  points: values.map((value, index) => ({
    date: WEEKS[WEEKS.length - values.length + index],
    value,
    set: { weight: value, unit: 'kg', reps: 1, e1rm: value }
  }))
})

const aiReport: WeeklyReport = {
  id: 'report-1',
  week_start: '2026-11-20',
  week_end: '2026-11-26',
  created_at: '2026-11-27T12:00:05+00:00',
  source: 'ai',
  insights: {
    headline: 'Bench is climbing',
    wins: ['Bench Press up 5 kg'],
    focus_areas: ['Hit Wednesday legs'],
    rest_note: '',
    next_week_tip: 'Add 2.5 kg to bench'
  },
  metrics: {
    week_start: '2026-11-20',
    week_end: '2026-11-26',
    has_sessions: true,
    attendance: {
      planned: 3,
      completed: 2,
      extra_sessions: 0,
      missed_days: [{ date: '2026-11-25', day: 'Wednesday', focus: 'Legs' }],
      baseline: []
    },
    exercise_completion: { skipped: [], short_sets: [], often_skipped: [] },
    progress: [
      { exercise: 'Back Squat', measure: 'e1rm', unit: 'kg', status: 'held', best: 140, baseline_best: 140, change: 0, volume: 1400, baseline_volume: 1300 },
      { exercise: 'Bench Press', measure: 'e1rm', unit: 'kg', status: 'improved', best: 105, baseline_best: 100, change: 5, volume: 900, baseline_volume: 800 },
      { exercise: 'Deadlift', measure: 'e1rm', unit: 'kg', status: 'new', best: 180, baseline_best: null, change: null, volume: 900, baseline_volume: 0 }
    ],
    volume: { unit: 'kg', this_week: 3200, baseline_average: 2100 },
    new_prs: [],
    streak: 6,
    exercise_trends: [
      trend('Back Squat', [130, 135, 140, 140, 140]),
      trend('Bench Press', [95, 98, 100, 100, 105]),
      trend('Deadlift', [180])
    ],
    rest: { suggested: false, reasons: [] }
  }
}

const templateReport: WeeklyReport = {
  ...aiReport,
  source: 'template',
  insights: null,
  metrics: {
    ...aiReport.metrics,
    has_sessions: false,
    attendance: {
      ...aiReport.metrics.attendance,
      completed: 0,
      missed_days: [
        { date: '2026-11-20', day: 'Friday', focus: 'Pull' },
        { date: '2026-11-23', day: 'Monday', focus: 'Push' }
      ]
    },
    progress: [],
    exercise_trends: []
  }
}

const showReport = (report: WeeklyReport) =>
  vi.mocked(useGetLatestReportQuery).mockReturnValue({
    data: { report },
    isLoading: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn()
  } as unknown as ReturnType<typeof useGetLatestReportQuery>)

describe('WeeklyReportPage', () => {
  afterEach(cleanup)

  it('shows the stat tiles, insights and the chart for the biggest mover, and switches exercise', async () => {
    showReport(aiReport)
    render(<WeeklyReportPage />)

    expect(screen.getByRole('heading', { level: 1, name: 'Bench is climbing' })).toBeTruthy()
    expect(screen.getByText('2/3')).toBeTruthy()
    expect(screen.getByText('Bench Press up 5 kg')).toBeTruthy()
    expect((await screen.findByTestId('trend-chart')).textContent).toBe('Bench Press')
    expect(screen.getByText(/\+5 kg est\. 1RM/)).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Exercise'), { target: { value: 'Back Squat' } })

    expect((await screen.findByTestId('trend-chart')).textContent).toBe('Back Squat')
  })

  it('shows the badge and best set instead of a chart for a single-week exercise', async () => {
    showReport(aiReport)
    render(<WeeklyReportPage />)

    fireEvent.change(await screen.findByLabelText('Exercise'), { target: { value: 'Deadlift' } })

    expect(screen.queryByTestId('trend-chart')).toBeNull()
    expect(screen.getByText('New this week')).toBeTruthy()
    expect(screen.getByText(/Best set 180 kg × 1/)).toBeTruthy()
  })

  it('shows missed days and no chart for a week with nothing logged', () => {
    showReport(templateReport)
    render(<WeeklyReportPage />)

    expect(screen.getByRole('heading', { level: 1, name: 'No sessions logged this week' })).toBeTruthy()
    expect(screen.getByText(/Friday · Pull/)).toBeTruthy()
    expect(screen.getByText(/Monday · Push/)).toBeTruthy()
    expect(screen.queryByLabelText('Exercise')).toBeNull()
  })
})
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pnpm vitest run src/components/weeklyReport/WeeklyReportPage.test.tsx`
Expected: FAIL with `Failed to resolve import "./WeeklyReportPage"`

- [ ] **Step 3: Add `periodLabel` to `ExerciseTrendChart`**

In `frontend/src/components/home/ExerciseTrendChart.tsx`, change the component signature to:

```tsx
export const ExerciseTrendChart = ({
  trend,
  periodLabel = 'sessions in the past year'
}: {
  trend: ExerciseTrend
  periodLabel?: string
}) => {
```

In the plot's `aria-label`, replace this line:

```tsx
        } sessions in the past year, from ${formatWeight(
```

with:

```tsx
        } ${periodLabel}, from ${formatWeight(
```

`ProgressPanel` passes no `periodLabel`, so its label is unchanged.

- [ ] **Step 4: Write the view helpers**

```ts
// frontend/src/components/weeklyReport/reportView.ts
import { formatWeight } from '@/components/home/progress'
import { ExerciseProgress, ProgressStatus, ReportMetrics } from '@/types/weeklyReport'

export const STATUS_LABELS: Record<ProgressStatus, string> = {
  improved: 'Improved',
  held: 'Held steady',
  dropped: 'Dropped',
  new: 'New this week'
}

const sameExercise = (a: string, b: string) =>
  a.trim().toLowerCase() === b.trim().toLowerCase()

export const progressFor = (
  progress: ExerciseProgress[],
  exercise: string
): ExerciseProgress | undefined =>
  progress.find((entry) => sameExercise(entry.exercise, exercise))

export const changeLabel = (entry: ExerciseProgress): string | null => {
  if (entry.change === null) return null
  const sign = entry.change > 0 ? '+' : entry.change < 0 ? '−' : '±'
  const amount = formatWeight(Math.abs(entry.change))
  return entry.measure === 'e1rm'
    ? `${sign}${amount} ${entry.unit} est. 1RM`
    : `${sign}${amount} reps`
}

export const defaultTrendExercise = (metrics: ReportMetrics): string | null => {
  const charted = metrics.progress.filter(
    (entry) =>
      entry.change !== null &&
      metrics.exercise_trends.some((trend) => sameExercise(trend.exercise, entry.exercise))
  )
  const biggest = charted.reduce<ExerciseProgress | null>(
    (best, entry) =>
      !best || Math.abs(entry.change ?? 0) > Math.abs(best.change ?? 0) ? entry : best,
    null
  )
  const match = biggest
    ? metrics.exercise_trends.find((trend) => sameExercise(trend.exercise, biggest.exercise))
    : undefined
  return match?.exercise ?? metrics.exercise_trends[0]?.exercise ?? null
}
```

- [ ] **Step 5: Write the page**

```tsx
// frontend/src/components/weeklyReport/WeeklyReportPage.tsx
import { lazy, Suspense, useId, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import clsx from 'clsx'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@/components/ui/select'
import { formatWeight } from '@/components/home/progress'
import {
  panelClass,
  panelHeaderClass,
  panelTitleClass,
  primaryButtonClass,
  skeletonClass
} from '@/components/profile/profileStyles'
import { MissedDay, ReportMetrics, WeeklyInsights, WeeklyReport } from '@/types/weeklyReport'
import { formatDay, formatWeekRange } from './reportDates'
import { changeLabel, defaultTrendExercise, progressFor, STATUS_LABELS } from './reportView'

const ExerciseTrendChart = lazy(() =>
  import('@/components/home/ExerciseTrendChart').then((module) => ({
    default: module.ExerciseTrendChart
  }))
)

const NO_SESSIONS_HEADLINE = 'No sessions logged this week'

const StatTile = ({ label, value, detail }: { label: string; value: string; detail?: string }) => (
  <div className={clsx(panelClass, 'px-4 py-4')}>
    <p className="text-xs font-medium uppercase tracking-wide text-neutral-400">{label}</p>
    <p className="mt-1 text-2xl font-semibold tabular-nums text-neutral-50">{value}</p>
    {detail && <p className="mt-0.5 text-sm text-neutral-400">{detail}</p>}
  </div>
)

const StatTiles = ({ metrics }: { metrics: ReportMetrics }) => {
  const { attendance, volume } = metrics
  const sessions = attendance.planned
    ? `${attendance.completed}/${attendance.planned}`
    : String(attendance.completed + attendance.extra_sessions)
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <StatTile
        label="Sessions"
        value={sessions}
        detail={attendance.planned ? 'planned sessions done' : 'sessions logged'}
      />
      {metrics.has_sessions && (
        <>
          <StatTile
            label="Volume"
            value={`${formatWeight(volume.this_week)} ${volume.unit}`}
            detail={`vs ${formatWeight(volume.baseline_average)} ${volume.unit} average`}
          />
          <StatTile label="New PRs" value={String(metrics.new_prs.length)} />
          <StatTile label="Streak" value={String(metrics.streak)} />
        </>
      )}
    </div>
  )
}

const ListPanel = ({ title, items }: { title: string; items: string[] }) => (
  <section className={panelClass}>
    <div className={panelHeaderClass}>
      <h2 className={panelTitleClass}>{title}</h2>
    </div>
    <ul className="space-y-2 px-4 py-4 text-sm leading-relaxed text-neutral-200 sm:px-6">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  </section>
)

const InsightsPanels = ({ insights }: { insights: WeeklyInsights }) => (
  <div className="grid gap-4 sm:grid-cols-2 sm:gap-6">
    <ListPanel title="What went well" items={insights.wins} />
    <ListPanel title="Focus next week" items={[...insights.focus_areas, insights.next_week_tip]} />
  </div>
)

const RestNote = ({ note }: { note: string }) => (
  <section
    aria-label="Recovery"
    className={clsx(panelClass, 'border-app-colors-300/60 px-4 py-4 sm:px-6')}
  >
    <p className="text-sm font-semibold text-app-colors-300">Time for a lighter week</p>
    <p className="mt-1 text-sm leading-relaxed text-neutral-200">{note}</p>
  </section>
)

const MissedDays = ({ days }: { days: MissedDay[] }) => (
  <ListPanel
    title="Missed sessions"
    items={days.map((day) =>
      [formatDay(day.date), [day.day, day.focus].filter(Boolean).join(' · ')].join(', ')
    )}
  />
)

const ExerciseProgressPanel = ({ metrics }: { metrics: ReportMetrics }) => {
  const selectId = useId()
  const [selected, setSelected] = useState<string | null>(null)
  const trends = metrics.exercise_trends
  const exercise = selected ?? defaultTrendExercise(metrics)
  const trend = trends.find((item) => item.exercise === exercise) ?? trends[0]
  if (!trend) return null

  const entry = progressFor(metrics.progress, trend.exercise)
  const change = entry ? changeLabel(entry) : null
  const only = trend.points.length === 1 ? trend.points[0] : null

  return (
    <section className={panelClass}>
      <div className={panelHeaderClass}>
        <label htmlFor={selectId} className={panelTitleClass}>
          Exercise progress
        </label>
        <Select value={trend.exercise} onValueChange={setSelected}>
          <SelectTrigger
            id={selectId}
            className="h-10 w-auto max-w-56 gap-2 border-neutral-700 bg-neutral-900 pl-3 pr-2.5 text-neutral-100 shadow-none"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="end">
            {trends.map((item) => (
              <SelectItem key={item.exercise} value={item.exercise}>
                {item.exercise}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="px-4 py-5 sm:px-6">
        <p className="mb-4 flex flex-wrap items-baseline gap-x-2 text-sm">
          <span
            className={clsx(
              'font-medium',
              entry?.status === 'improved' ? 'text-app-colors-300' : 'text-neutral-200'
            )}
          >
            {entry ? STATUS_LABELS[entry.status] : 'Not logged this week'}
          </span>
          {change && <span className="tabular-nums text-neutral-400">{change}</span>}
        </p>
        {only ? (
          <p className="text-sm text-neutral-300">
            Best set {formatWeight(only.set.weight)} {only.set.unit} × {only.set.reps}
          </p>
        ) : (
          <Suspense
            fallback={
              <div aria-busy="true" aria-label="Loading chart" className={clsx(skeletonClass, 'h-44 w-full')} />
            }
          >
            <ExerciseTrendChart trend={trend} periodLabel="weeks" />
          </Suspense>
        )}
      </div>
    </section>
  )
}

const ReportView = ({ report }: { report: WeeklyReport }) => {
  const { metrics, insights } = report
  const missed = metrics.attendance.missed_days
  const oftenSkipped = metrics.exercise_completion.often_skipped

  return (
    <div className="grid gap-4 sm:gap-6">
      <header>
        <p className="text-sm text-neutral-400">{formatWeekRange(report.week_start, report.week_end)}</p>
        <h1 className="mt-1 font-display text-3xl font-bold leading-tight text-neutral-50 sm:text-4xl">
          {insights?.headline ?? NO_SESSIONS_HEADLINE}
        </h1>
      </header>
      <StatTiles metrics={metrics} />
      {metrics.has_sessions ? (
        <>
          {insights && <InsightsPanels insights={insights} />}
          {insights?.rest_note && <RestNote note={insights.rest_note} />}
          {missed.length > 0 && <MissedDays days={missed} />}
          <ExerciseProgressPanel metrics={metrics} />
          {oftenSkipped.length > 0 && <ListPanel title="Often skipped" items={oftenSkipped} />}
        </>
      ) : (
        <>
          <section className={clsx(panelClass, 'px-4 py-5 sm:px-6')}>
            <p className="text-sm leading-relaxed text-neutral-300">
              You didn&rsquo;t log a session this week. Pick one planned day and start there; a short session still
              counts.
            </p>
          </section>
          {missed.length > 0 && <MissedDays days={missed} />}
        </>
      )}
    </div>
  )
}

export const WeeklyReportPage = () => {
  const navigate = useNavigate()
  const { data, isLoading, isError, isFetching, refetch } = useGetLatestReportQuery()
  const report = data?.report ?? null

  return (
    <main className="mx-auto w-full max-w-4xl px-4 pb-32 pt-8 sm:px-8 min-[800px]:pb-16 min-[800px]:pt-28">
      {isLoading ? (
        <div aria-busy="true" className="grid gap-4">
          <div className={clsx(skeletonClass, 'h-9 w-72')} />
          <div className={clsx(skeletonClass, 'h-24 w-full')} />
          <div className={clsx(skeletonClass, 'h-56 w-full')} />
        </div>
      ) : isError ? (
        <section role="alert" className={clsx(panelClass, 'px-4 py-8 sm:px-6')}>
          <p className="font-medium text-neutral-50">We couldn&rsquo;t load your weekly report</p>
          <p className="mt-1 text-sm text-neutral-400">Check your connection, then try again.</p>
          <Button
            variant="ghost"
            onClick={() => refetch()}
            disabled={isFetching}
            className="mt-4 h-10 border border-neutral-700 px-4 text-neutral-100"
          >
            {isFetching ? 'Retrying...' : 'Try again'}
          </Button>
        </section>
      ) : !report ? (
        <section className={clsx(panelClass, 'px-4 py-8 sm:px-6')}>
          <p className="font-medium text-neutral-50">No weekly report yet</p>
          <p className="mt-1 text-sm text-neutral-400">Your first report arrives on Friday.</p>
          <Button onClick={() => navigate({ to: '/home' })} className={clsx(primaryButtonClass, 'mt-4')}>
            Back to Home
          </Button>
        </section>
      ) : (
        <ReportView report={report} />
      )}
    </main>
  )
}
```

The missed-day text is `"Nov 25, Wednesday · Legs"`, which the tests match with `/Wednesday · Legs/`-style patterns.

- [ ] **Step 6: Add the route**

```tsx
// frontend/src/routes/weeklyReport.tsx
import { createFileRoute, redirect } from '@tanstack/react-router'
import { WeeklyReportPage } from '@/components/weeklyReport/WeeklyReportPage'

export const Route = createFileRoute('/weeklyReport')({
  component: WeeklyReportPage,
  beforeLoad: async () => {
    const tokenInStore = await cookieStore.get('auth_token')
    if (!tokenInStore?.value) {
      throw redirect({ to: '/' })
    }
  }
})
```

Run: `pnpm generate-routes`
Expected: `src/routeTree.gen.ts` now includes `/weeklyReport`.

- [ ] **Step 7: Run the tests, type-check and lint**

Run: `pnpm vitest run src/components/weeklyReport src/components/home && pnpm typecheck && pnpm lint`
Expected: all tests pass (the existing `ProgressPanel` and home tests too), with no type or lint errors. Run `pnpm prettier --write` on the new files if lint reports formatting.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/weeklyReport frontend/src/components/home/ExerciseTrendChart.tsx frontend/src/routes/weeklyReport.tsx frontend/src/routeTree.gen.ts
git commit -m "Added the weekly report page with the exercise progress chart"
```

---

### Task 11: Home page report card

**Files:**
- Create: `frontend/src/components/home/WeeklyReportCard.tsx`
- Modify: `frontend/src/routes/home.tsx`
- Test: `frontend/src/components/home/WeeklyReportCard.test.tsx`

**Interfaces:**
- Consumes: `useGetLatestReportQuery`, `reportFreshness` and `formatWeekRange` (Task 9), and the `/weeklyReport` route (Task 10).
- Produces: `WeeklyReportCard`, a named export with no props. Home renders it only once the profile has loaded and shows an active program.

- [ ] **Step 1: Write the failing tests**

```tsx
// frontend/src/components/home/WeeklyReportCard.test.tsx
// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { WeeklyReport } from '@/types/weeklyReport'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { WeeklyReportCard } from './WeeklyReportCard'

const navigate = vi.fn()

vi.mock('@tanstack/react-router', () => ({ useNavigate: () => navigate }))
vi.mock('@/services/protectedRoutesAPI', () => ({
  useGetLatestReportQuery: vi.fn()
}))

const report = {
  id: 'report-1',
  week_start: '2026-11-20',
  week_end: '2026-11-26',
  created_at: '2026-11-27T12:00:05+00:00',
  source: 'ai',
  insights: { headline: 'Bench is climbing', wins: ['x'], focus_areas: ['y'], rest_note: '', next_week_tip: 'z' },
  metrics: {}
} as unknown as WeeklyReport

const respond = (value: WeeklyReport | null) =>
  vi.mocked(useGetLatestReportQuery).mockReturnValue({
    data: { report: value },
    isLoading: false
  } as unknown as ReturnType<typeof useGetLatestReportQuery>)

describe('WeeklyReportCard', () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ['Date'] }))

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    navigate.mockClear()
  })

  it('announces a new report from Friday and opens it', () => {
    vi.setSystemTime(new Date(2026, 10, 28, 9))
    respond(report)
    render(<WeeklyReportCard />)

    expect(screen.getByRole('heading', { name: 'Your weekly report is ready' })).toBeTruthy()
    expect(screen.getByText('Bench is climbing')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Open report' }))
    expect(navigate).toHaveBeenCalledWith({ to: '/weeklyReport' })
  })

  it("offers last week's report from Monday", () => {
    vi.setSystemTime(new Date(2026, 10, 30, 9))
    respond(report)
    render(<WeeklyReportCard />)

    expect(screen.getByRole('heading', { name: "Last week's report" })).toBeTruthy()
    expect(screen.getByText('Nov 20 – Nov 26')).toBeTruthy()
  })

  it('says when the first report arrives before there is one', () => {
    vi.setSystemTime(new Date(2026, 10, 30, 9))
    respond(null)
    render(<WeeklyReportCard />)

    expect(screen.getByText('Your first weekly report arrives Friday')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open report' })).toBeNull()
  })
})
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `pnpm vitest run src/components/home/WeeklyReportCard.test.tsx`
Expected: FAIL with `Failed to resolve import "./WeeklyReportCard"`

- [ ] **Step 3: Write the card**

```tsx
// frontend/src/components/home/WeeklyReportCard.tsx
import { useId } from 'react'
import { useNavigate } from '@tanstack/react-router'
import clsx from 'clsx'
import { useGetLatestReportQuery } from '@/services/protectedRoutesAPI'
import { Button } from '@/components/ui/button'
import { panelClass, primaryButtonClass, skeletonClass } from '@/components/profile/profileStyles'
import { formatWeekRange, reportFreshness } from '@/components/weeklyReport/reportDates'

const NO_SESSIONS_HEADLINE = 'No sessions logged this week'

export const WeeklyReportCard = () => {
  const titleId = useId()
  const navigate = useNavigate()
  const { data, isLoading } = useGetLatestReportQuery()

  if (isLoading) {
    return (
      <section aria-busy="true" className={clsx(panelClass, 'px-4 py-5 sm:px-6')}>
        <div className={clsx(skeletonClass, 'h-5 w-48')} />
        <div className={clsx(skeletonClass, 'mt-2 h-4 w-64')} />
      </section>
    )
  }

  const report = data?.report ?? null
  if (!report) {
    return (
      <section className={clsx(panelClass, 'px-4 py-5 sm:px-6')}>
        <p className="font-medium text-neutral-50">Your first weekly report arrives Friday</p>
        <p className="mt-1 text-sm text-neutral-400">
          Log your sessions this week and we&rsquo;ll review them for you.
        </p>
      </section>
    )
  }

  const isNew = reportFreshness(report.week_end, new Date()) === 'new'

  return (
    <section
      aria-labelledby={titleId}
      className={clsx(
        panelClass,
        'flex flex-col gap-4 px-4 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6',
        isNew && 'border-app-colors-300/60'
      )}
    >
      <div className="min-w-0">
        <p
          className={clsx(
            'text-xs font-semibold uppercase tracking-wide',
            isNew ? 'text-app-colors-300' : 'text-neutral-500'
          )}
        >
          {isNew ? 'New' : formatWeekRange(report.week_start, report.week_end)}
        </p>
        <h2 id={titleId} className="mt-1 font-semibold text-neutral-50">
          {isNew ? 'Your weekly report is ready' : "Last week's report"}
        </h2>
        <p className="mt-1 truncate text-sm text-neutral-400">
          {report.insights?.headline ?? NO_SESSIONS_HEADLINE}
        </p>
      </div>
      <Button
        onClick={() => navigate({ to: '/weeklyReport' })}
        variant={isNew ? 'default' : 'ghost'}
        className={clsx(
          'shrink-0',
          isNew ? primaryButtonClass : 'h-10 border border-neutral-700 px-4 text-neutral-100 hover:bg-neutral-800/70'
        )}
      >
        Open report
      </Button>
    </section>
  )
}
```

- [ ] **Step 4: Render it on Home**

In `frontend/src/routes/home.tsx`, add `import { WeeklyReportCard } from '@/components/home/WeeklyReportCard'` after the `WeekStrip` import. Then, inside `<div className="grid grid-cols-1 gap-4 sm:gap-6">` and before `<WeekStrip`, add:

```tsx
          {!isLoading && activeProgram && <WeeklyReportCard />}
```

- [ ] **Step 5: Run the tests, type-check and lint**

Run: `pnpm vitest run src/components/home && pnpm typecheck && pnpm lint`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/home/WeeklyReportCard.tsx frontend/src/components/home/WeeklyReportCard.test.tsx frontend/src/routes/home.tsx
git commit -m "Added the weekly report card to Home"
```

---

### Task 12: Documentation and the manual check

**Files:**
- Create: `docs/adr/0006-weekly-reports-through-eventbridge-and-sqs.md`
- Modify: `README.md`, `CHANGELOG.md`, `docs/aws-infrastructure.md`

**Interfaces:**
- Consumes: everything above. This task changes no code.

- [ ] **Step 1: Write ADR-0006**

```markdown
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

- Production needs `WEEKLY_REPORTS_QUEUE_URL` on both the API and the worker, because they share the config.
- The worker's IAM user can now also send to `weekly-reports`, for the fan-out.
- A session logged later with a date in an already-reported week isn't added to that report.
- Queue settings are declared in both `infra/terraform/sqs.tf` and `infra/elasticmq/elasticmq.conf`, and must be kept in step by hand.
- `POST /api/v1/reports/generate` exists for testing and only works when `REPORTS_MANUAL_TRIGGER=true`. Leave it unset in production.
```

- [ ] **Step 2: Update the README**

In `README.md`, under `## Features`, add this section after `### Progress tracking`:

```markdown
### Weekly reports

- Every Friday, a report on your past week: sessions done against your plan, missed days, skipped exercises, lifts that improved or dropped, new records and volume against your 4-week average.
- Coaching notes from an AI trainer persona, built from those numbers. The model never supplies a figure.
- A lighter-week suggestion when four full weeks pile up, several lifts dip, or most lifts stall.
- A home card when the report is ready, and a report page with a per-exercise strength chart.
```

In `## Tech stack`, change the Infrastructure line to start with `Docker Compose (with ElasticMQ as local SQS), Terraform (AWS), Amazon EventBridge Scheduler (weekly reports), Amazon S3 (exercise illustrations),`.

- [ ] **Step 3: Update the CHANGELOG**

In `CHANGELOG.md`, add this at the top, under the intro line and above `## 2026-11-16`. Use the date you merge if it isn't 2026-12-01.

```markdown
## 2026-12-01

**Added**: Weekly reports

- **What**: Every Friday, each user with an active program gets a report on the past Friday-to-Thursday week: sessions done against the plan, missed days, skipped exercises, lifts that improved or dropped, new records, volume against the previous four weeks, and coaching notes written as an experienced trainer, including a lighter-week suggestion when the numbers call for one. Home shows a card when the report is ready, and the card opens the full report.
- **What changed**:
  - A new `weekly_reports` table (migration `20261201120000_add_weekly_reports.sql`).
  - `GET /api/v1/reports/latest`.
  - A test-only `POST /api/v1/reports/generate`, enabled by the new `REPORTS_MANUAL_TRIGGER` setting.
  - A `weekly-reports` SQS queue with its dead-letter queue, and an EventBridge Scheduler schedule in `infra/terraform/scheduler.tf`.
  - The worker now runs a second loop for report jobs (`utils/weeklyReport/`).
  - A new required `WEEKLY_REPORTS_QUEUE_URL` setting for the API and the worker.
  - On the frontend, a new `/weeklyReport` route, `WeeklyReportCard` on Home, and an optional `periodLabel` prop on `ExerciseTrendChart`.
- **What it affects**:
  - Home shows the report card above the week strip for users with an active program.
  - The worker now also needs the new queue setting and IAM permissions, or it won't start.
  - The Your Progress chart on Home is unchanged.
  - Each AI report costs one `gpt-5-nano` call. A week with nothing logged makes no call.
```

- [ ] **Step 4: Update the infrastructure notes**

Add this to the end of `docs/aws-infrastructure.md`:

```markdown
## Weekly reports

`scheduler.tf` defines the `weekly-reports-fan-out` schedule (Fridays 12:00 UTC). It assumes `ironwise-weekly-reports-scheduler` to send a fan-out message to the `weekly-reports` queue, and the worker consumes and sends on that queue. After `terraform apply`, set `WEEKLY_REPORTS_QUEUE_URL` (from `terraform output weekly_reports_queue_url`) on Render for both the API and the worker. Leave `REPORTS_MANUAL_TRIGGER` unset in production. Locally, queue a fan-out with `docker compose exec ironwise-worker python -m app.scripts.send_report_fanout`.
```

- [ ] **Step 5: Do the manual check from start to finish**

1. Run `docker compose up --build`, and log in on `http://localhost:5173` with a seeded account that has an active program and sessions logged in the last week.
2. Run `curl -X POST http://localhost:8000/api/v1/reports/generate -H "Authorization: Bearer <access token>" -H "Content-Type: application/json" -d '{"persist": true}'`. Expected: 200, with `source` set to `ai` and the token counts filled in.
3. Reload Home. Expected: the report card, which opens `/weeklyReport` with the tiles, the insights and the chart.
4. Run `docker compose exec ironwise-worker python -m app.scripts.send_report_fanout`. Expected: the worker logs show the fan-out and per-user jobs, with no errors.

- [ ] **Step 6: Commit**

```bash
git add README.md CHANGELOG.md docs/adr/0006-weekly-reports-through-eventbridge-and-sqs.md docs/aws-infrastructure.md
git commit -m "Documented weekly reports"
```

---

## Rollout (outside the branch)

1. Before merging, run `cd infra/terraform && terraform apply`, then set `WEEKLY_REPORTS_QUEUE_URL` from `terraform output weekly_reports_queue_url` on Render for both the API and the worker, since the setting is required and the services won't start without it. Leave `REPORTS_MANUAL_TRIGGER` unset.
2. Merge. The migration applies through GitHub Actions on `main`, and the API and the worker deploy.
3. Check that both services started.
4. After the first Friday run:
   - The number of `weekly_reports` rows for that week matches the number of users with an active program.
   - `weekly-reports-dlq` is empty.
   - `select sum(input_tokens), sum(output_tokens) from weekly_reports where week_start = '<week>'` gives the real cost.
