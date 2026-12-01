from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

ReportSource = Literal["ai", "template", "fallback"]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class WeeklyInsights(BaseModel):
    headline: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    wins: Annotated[list[Line], Field(min_length=1, max_length=3)]
    focus_areas: Annotated[list[Line], Field(min_length=1, max_length=3)]
    rest_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
    next_week_tip: Line


class WeeklyReport(BaseModel):
    id: str | None = None
    user_id: str
    program_id: str | None
    week_start: date
    week_end: date
    source: ReportSource
    metrics: dict[str, Any]
    insights: WeeklyInsights | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    created_at: datetime | None = None
