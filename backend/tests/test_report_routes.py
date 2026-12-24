from datetime import date

import httpx
import jwt
import openai
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.models.reports import WeeklyReport
from backend.routes import reports as reports_routes

LATEST_URL = "/api/v1/reports/latest"
GENERATE_URL = "/api/v1/reports/generate"
STORED = {"id": "report-2", "week_start": "2026-11-20", "week_end": "2026-11-26", "created_at": "2026-11-27T12:00:05+00:00",
          "source": "template", "metrics": {"has_sessions": False}, "insights": None}


def auth_header(user_id):
    token = jwt.encode({"sub": user_id}, "test-jwt-secret-key-that-is-long-enough", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def built_report(user_id, week_end):
    return WeeklyReport(user_id=user_id, program_id="prog-1", week_start=date(2026, 11, 20), week_end=week_end,
                        source="ai", metrics={"has_sessions": True}, model="gpt-5.4-nano", input_tokens=1200, output_tokens=300)


@pytest.fixture
def client(monkeypatch):
    test_client = TestClient(app)
    test_client.saved, test_client.built = [], []

    def fake_build(user_id, week_end, *, allow_fallback):
        test_client.built.append((user_id, week_end, allow_fallback))
        return built_report(user_id, week_end)

    monkeypatch.setattr(reports_routes, "get_latest_report", lambda user_id: STORED if user_id == "user-2" else None)
    monkeypatch.setattr(reports_routes, "build_report", fake_build)
    monkeypatch.setattr(reports_routes, "upsert_report", test_client.saved.append)
    return test_client


def test_latest_is_null_without_a_report_and_never_another_users(client):
    assert client.get(LATEST_URL, headers=auth_header("user-1")).json() == {"report": None}
    assert client.get(LATEST_URL, headers=auth_header("user-2")).json() == {"report": STORED}


def test_generate_is_not_found_when_the_flag_is_off(client, monkeypatch):
    monkeypatch.setattr(reports_routes, "manual_trigger_enabled", lambda: False)

    response = client.post(GENERATE_URL, json={}, headers=auth_header("user-1"))

    assert response.status_code == 404
    assert client.built == []


def test_dry_run_returns_the_report_without_saving(client):
    response = client.post(GENERATE_URL, json={"week_end": "2026-11-26"}, headers=auth_header("user-1"))

    assert response.status_code == 200
    body = response.json()
    assert (body["source"], body["input_tokens"], body["output_tokens"]) == ("ai", 1200, 300)
    assert "user_id" not in body
    assert client.built == [("user-1", date(2026, 11, 26), False)]
    assert client.saved == []


def test_persist_overwrites_that_weeks_row(client):
    client.post(GENERATE_URL, json={"week_end": "2026-11-26", "persist": True}, headers=auth_header("user-1"))

    assert [report.user_id for report in client.saved] == ["user-1"]


def test_generate_without_an_active_program_or_with_openai_down(client, monkeypatch):
    monkeypatch.setattr(reports_routes, "build_report", lambda user_id, week_end, *, allow_fallback: None)
    assert client.post(GENERATE_URL, json={}, headers=auth_header("user-1")).status_code == 404

    def openai_down(user_id, week_end, *, allow_fallback):
        raise openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))

    monkeypatch.setattr(reports_routes, "build_report", openai_down)
    assert client.post(GENERATE_URL, json={}, headers=auth_header("user-1")).status_code == 502
