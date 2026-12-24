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


def too_long_headline():
    wire = insights._InsightsWire(**{**INSIGHTS.model_dump(), "headline": "x" * 81})
    return ok(wire)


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
    assert (report.model, report.input_tokens, report.output_tokens) == ("gpt-5.4-nano", 1200, 300)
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


def test_parsed_output_over_a_length_limit_is_retried(data, llm):
    llm.outcomes = [too_long_headline(), ok()]

    report = builder.build_report("user-1", WEEK_END, allow_fallback=False)

    assert report.source == "ai"
    assert report.insights == INSIGHTS
    assert len(llm.calls) == 2
    assert (report.input_tokens, report.output_tokens) == (2400, 600)


def test_wire_schema_is_strict_and_carries_no_length_limits():
    from openai.lib._parsing._completions import type_to_response_format_param

    param = type_to_response_format_param(insights._InsightsWire)

    assert param["json_schema"]["strict"] is True
    schema_text = str(param)
    assert not any(keyword in schema_text for keyword in ("minLength", "maxLength", "minItems", "maxItems"))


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
