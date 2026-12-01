from datetime import date

from backend.utils.weeklyReport.weeks import report_weeks, week_ending_before, week_for_fire_time, week_of


def test_friday_noon_fire_time_covers_the_previous_friday_to_thursday():
    assert week_for_fire_time("2026-11-27T12:00:00Z") == (date(2026, 11, 20), date(2026, 11, 26))


def test_fire_time_with_an_offset_is_read_in_utc():
    assert week_for_fire_time("2026-11-27T07:00:00-05:00") == (date(2026, 11, 20), date(2026, 11, 26))


def test_week_spanning_the_change_of_year():
    assert week_for_fire_time("2026-01-02T12:00:00Z") == (date(2025, 12, 26), date(2026, 1, 1))


def test_on_a_thursday_the_week_ends_on_the_thursday_before():
    assert week_ending_before(date(2026, 11, 26)) == (date(2026, 11, 13), date(2026, 11, 19))


def test_report_weeks_are_four_baseline_weeks_then_the_report_week():
    weeks = report_weeks(date(2026, 11, 20))

    assert weeks[0] == (date(2026, 10, 23), date(2026, 10, 29))
    assert weeks[-1] == (date(2026, 11, 20), date(2026, 11, 26))
    assert len(weeks) == 5
    assert week_of(date(2026, 11, 19), weeks) == 3
    assert week_of(date(2026, 11, 27), weeks) is None
