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
