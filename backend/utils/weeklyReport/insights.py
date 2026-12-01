import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import openai
from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError

from ...config import get_settings
from ...models.reports import WeeklyInsights

logger = logging.getLogger(__name__)

OPENAI_MODEL = "gpt-5-nano"
MAX_ATTEMPTS = 2
MAX_COMPLETION_TOKENS = 800
OPENAI_TIMEOUT_SECONDS = 60
OPENAI_MAX_RETRIES = 1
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


class _InsightsWire(BaseModel):
    headline: str
    wins: list[str]
    focus_areas: list[str]
    rest_note: str
    next_week_tip: str


class InsightsInvalid(Exception):
    def __init__(self, input_tokens: int, output_tokens: int):
        super().__init__("Weekly report insights failed validation")
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


# Built on first use so tests can swap it out without an API key
@lru_cache
def _structured_llm():
    llm = ChatOpenAI(
        api_key=get_settings().OPENAI_API_KEY,
        model=OPENAI_MODEL,
        reasoning_effort="minimal",
        max_completion_tokens=MAX_COMPLETION_TOKENS,
        timeout=OPENAI_TIMEOUT_SECONDS,
        max_retries=OPENAI_MAX_RETRIES,
    )
    # Strict mode can't carry length limits, so WeeklyInsights checks them after parsing and a miss is retried
    return llm.with_structured_output(_InsightsWire, method="json_schema", strict=True, include_raw=True)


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
        if result["parsed"] is None or result["parsing_error"] is not None:
            logger.warning("Weekly report insights failed validation (attempt %d): %s", attempt, result["parsing_error"])
            continue
        try:
            insights = WeeklyInsights.model_validate(result["parsed"].model_dump())
        except ValidationError as error:
            logger.warning("Weekly report insights failed validation (attempt %d): %s", attempt, error)
            continue
        return InsightsResult(insights, input_tokens, output_tokens)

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
