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
