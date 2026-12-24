from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from ..streak import get_weekday
from .weeks import BASELINE_WEEKS, report_weeks, week_of

DEFAULT_UNIT = "lb"
OFTEN_SKIPPED_MIN_WEEKS = 3
LB_PER_KG = 2.20462
HELD_BAND = 0.025
RECORD_EPSILON_KG = 0.05
MAX_TRENDS = 8
SUSTAINED_LOAD_WEEKS = 4
STRENGTH_DROP_RATIO = 0.05
STRENGTH_DROP_MIN_EXERCISES = 2
STRENGTH_DROP_MIN_ATTENDANCE = 0.75
PLATEAU_RECENT_WEEKS = 3
PLATEAU_MIN_EXERCISES = 3
PLATEAU_MIN_SHARE = 0.6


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
