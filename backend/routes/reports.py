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


# Testing aid: runs the worker's pipeline on the caller's own data, so it must stay off in production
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
