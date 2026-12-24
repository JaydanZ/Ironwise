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
