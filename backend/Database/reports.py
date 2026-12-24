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
