from datetime import date

from upmu.state import (
    BatchRecord, Progress, YearMonth, default_school_year, month_bounds, month_folder, school_months,
)


def test_default_school_year():
    assert default_school_year(date(2026, 12, 9)) == 2026
    assert default_school_year(date(2027, 2, 10)) == 2026
    assert default_school_year(date(2027, 3, 1)) == 2027


def test_school_months_stop_at_today():
    ms = school_months(2026, date(2026, 12, 9))
    assert ms[0] == YearMonth(2026, 3)
    assert ms[-1] == YearMonth(2026, 12)
    assert len(ms) == 10


def test_school_months_full_past_year():
    ms = school_months(2025, date(2026, 12, 9))
    assert len(ms) == 12
    assert ms[-1] == YearMonth(2026, 2)


def test_year_month_key():
    assert YearMonth(2026, 3).key == "2026-03"


def test_month_bounds_leap_february():
    assert month_bounds(YearMonth(2028, 2)) == (date(2028, 2, 1), date(2028, 2, 29))
    assert month_bounds(YearMonth(2026, 12)) == (date(2026, 12, 1), date(2026, 12, 31))


def test_month_folder_names():
    assert month_folder(YearMonth(2026, 3), 2026) == "3월"
    assert month_folder(YearMonth(2026, 12), 2026) == "12월"
    assert month_folder(YearMonth(2027, 1), 2026) == "2027년 1월"


def _rec(page=1, status="done"):
    return BatchRecord(person="김○○", ym="2026-03", page=page, listed=60, checked=50,
                       non_electronic=1, body_saved=49, files_saved=80, status=status)


def test_progress_survives_reload(tmp_path):
    path = tmp_path / "진행.json"
    p = Progress(path)
    p.record(_rec(page=1))
    q = Progress(path)
    assert q.batch_done("김○○", "2026-03", 1)
    assert not q.batch_done("김○○", "2026-03", 2)
    assert not q.month_done("김○○", "2026-03")
    q.finish_month("김○○", "2026-03")
    assert Progress(path).month_done("김○○", "2026-03")
    assert Progress(path).records()[0].body_saved == 49


def test_progress_record_replaces_same_batch(tmp_path):
    p = Progress(tmp_path / "진행.json")
    p.record(_rec(page=1, status="skipped"))
    p.record(_rec(page=1, status="done"))
    assert [r.status for r in p.records()] == ["done"]
