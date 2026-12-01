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
