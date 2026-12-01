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
