from datetime import date

import pytest

from backend.utils.weeklyReport.metrics import build_metrics

WEEK_START = date(2026, 11, 20)

PLAN = [
    {"day": "Monday", "focus": "Push", "exercises": [
        {"name": "Bench Press", "sets": 3, "reps": 8},
        {"name": "Overhead Press", "sets": 3, "reps": 8},
    ]},
    {"day": "Wednesday", "focus": "Legs", "exercises": [{"name": "Back Squat", "sets": 3, "reps": 5}]},
    {"day": "Friday", "focus": "Pull", "exercises": [{"name": "Pull-up", "sets": 3, "reps": 8}]},
]


def lift(name, reps, weight=None, unit="kg"):
    return (name, reps, weight, unit)


def row(day, *sets):
    return {"completed_at": day, "exercise_set_logs": [
        {"name": name, "reps": reps, "weight": weight, "weight_unit": unit} for name, reps, weight, unit in sets
    ]}


def metrics(rows, structure=PLAN, history=None, streak=0):
    return build_metrics(session_rows=rows, structure=structure, week_start=WEEK_START, lift_history=history or [], streak=streak)


## Attendance

def test_attendance_counts_missed_planned_days_and_extra_sessions():
    result = metrics([
        row("2026-11-20", lift("Pull-up", 8)),
        row("2026-11-22", lift("Bench Press", 5, 80)),
        row("2026-11-23", lift("Bench Press", 8, 80), lift("Overhead Press", 8, 40)),
    ])

    attendance = result["attendance"]
    assert (attendance["planned"], attendance["completed"], attendance["extra_sessions"]) == (3, 2, 1)
    assert attendance["missed_days"] == [{"date": "2026-11-25", "day": "Wednesday", "focus": "Legs"}]
    assert [week["week_start"] for week in attendance["baseline"]] == ["2026-10-23", "2026-10-30", "2026-11-06", "2026-11-13"]
    assert result["has_sessions"] is True


def test_plan_day_that_does_not_parse_is_ignored():
    structure = PLAN + [{"day": "Leg day", "focus": "Legs", "exercises": [{"name": "Lunge", "sets": 3, "reps": 8}]}]

    assert metrics([], structure=structure)["attendance"]["planned"] == 3


def test_a_session_with_no_sets_still_counts_as_attended():
    result = metrics([row("2026-11-25")])

    assert result["attendance"]["completed"] == 1
    assert result["has_sessions"] is True


def test_nothing_logged_this_week_has_no_sessions():
    result = metrics([row("2026-11-16", lift("Bench Press", 5, 80))])

    assert result["has_sessions"] is False
    assert result["attendance"]["completed"] == 0


## Exercise completion

def test_skipped_and_short_sets_this_week_and_often_skipped_across_weeks():
    result = metrics([
        row("2026-10-26", lift("Bench Press", 8, 80)),
        row("2026-11-02", lift("Bench Press", 8, 80)),
        row("2026-11-23", lift("  bench press", 8, 80), lift("  bench press", 8, 80)),
    ])

    completion = result["exercise_completion"]
    assert completion["skipped"] == [{"date": "2026-11-23", "exercise": "Overhead Press"}]
    assert completion["short_sets"] == [{"date": "2026-11-23", "exercise": "Bench Press", "planned": 3, "logged": 2}]
    assert completion["often_skipped"] == ["Overhead Press"]


def test_unparseable_planned_sets_never_count_as_short():
    structure = [{"day": "Monday", "focus": "Push", "exercises": [{"name": "Bench Press", "sets": "3-4", "reps": 8}]}]

    result = metrics([row("2026-11-23", lift("Bench Press", 8, 80))], structure=structure)

    assert result["exercise_completion"]["short_sets"] == []


## Progress, volume, records and trends

def test_progress_compares_against_baseline_with_mixed_units():
    result = metrics(
        [
            row("2026-11-16", lift("Bench Press", 5, "100.00", "kg")),
            row("2026-11-23", lift("Bench Press", 5, "260.00", "lb"), lift("Bench Press", 5, "250.00", "lb")),
        ],
        history=[{"date": "2026-06-01", "exercises": [
            {"name": "Bench Press", "sets": [{"reps": 5, "weight": 100.0, "weight_unit": "kg"}]},
        ]}],
    )

    bench = next(entry for entry in result["progress"] if entry["exercise"] == "Bench Press")
    assert bench["measure"] == "e1rm"
    assert bench["status"] == "improved"
    assert bench["unit"] == "lb"
    assert bench["best"] == pytest.approx(303.3, abs=0.1)
    assert bench["baseline_best"] == pytest.approx(257.2, abs=0.1)
    assert bench["change"] == pytest.approx(46.1, abs=0.1)
    assert result["volume"]["unit"] == "lb"
    assert result["volume"]["this_week"] == pytest.approx(2550.0, abs=0.1)
    assert result["volume"]["baseline_average"] == pytest.approx(275.6, abs=0.1)
    assert [record["exercise"] for record in result["new_prs"]] == ["Bench Press"]


def test_exercise_without_baseline_is_new_and_never_a_record():
    result = metrics([row("2026-11-23", lift("Deadlift", 5, 140))])

    deadlift = result["progress"][0]
    assert (deadlift["status"], deadlift["baseline_best"], deadlift["change"]) == ("new", None, None)
    assert result["new_prs"] == []


def test_bodyweight_sets_compare_reps_and_add_no_volume():
    result = metrics([
        row("2026-11-13", lift("Pull-up", 8)),
        row("2026-11-20", lift("Pull-up", 8), lift("Pull-up", 10)),
    ])

    pull_up = result["progress"][0]
    assert pull_up["measure"] == "reps"
    assert (pull_up["best"], pull_up["baseline_best"], pull_up["change"], pull_up["status"]) == (10, 8, 2, "improved")
    assert pull_up["volume"] is None
    assert result["volume"]["this_week"] == 0
    assert result["exercise_trends"] == []


def test_exercise_trends_are_capped_at_eight_and_a_single_week_has_one_point():
    result = metrics([row("2026-11-23", *[lift(f"Lift {n}", 5, 50 + n) for n in range(10)])])

    trends = result["exercise_trends"]
    assert [trend["exercise"] for trend in trends] == [f"Lift {n}" for n in range(8)]
    assert trends[0]["points"] == [{
        "date": "2026-11-20",
        "value": pytest.approx(58.3, abs=0.1),
        "set": {"weight": 50.0, "unit": "kg", "reps": 5, "e1rm": pytest.approx(58.3, abs=0.1)},
    }]
