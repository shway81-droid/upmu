"""업무분장표에서 학년도를 찾아 학년도 칸을 정한다."""
from datetime import date

import pytest

from tests.fakes import make_hwpx, make_xlsx
from upmu.bunjang import school_years_in, years_in_name
from upmu.state import year_choices

TABLE = [(0, 0, 1, 1, "부서"), (0, 1, 1, 1, "담당자"), (1, 0, 1, 1, "교무부"), (1, 1, 1, 1, "김○○")]


@pytest.mark.parametrize("name, years", [
    ("2026학년도 업무분장표.hwpx", [2026]),
    ("2026 학년도 업무분장.hwpx", [2026]),
    ("2025년도 업무분장(최종).xlsx", [2025]),
    ("2026 업무분장.hwpx", [2026]),
    ("업무분장_2026.hwpx", [2026]),
    ("업무분장표(2026.02.20.).hwpx", []),       # 작성 날짜는 학년도로 보지 않는다
    ("업무분장 2026-02-20.hwpx", []),
    ("업무분장표.hwpx", []),
])
def test_years_in_name(name, years):
    assert years_in_name(name) == years


def test_year_from_hwpx_title_paragraph(tmp_path):
    make_hwpx(tmp_path / "업무분장표.hwpx", [TABLE], title="2026학년도 ○○초등학교 업무분장")
    assert school_years_in(tmp_path) == [2026]


def test_year_from_xlsx_cell(tmp_path):
    make_xlsx(tmp_path / "업무분장.xlsx", {"A1": "2025학년도 업무분장", "A2": "부서", "B2": "담당자"}, [])
    assert school_years_in(tmp_path) == [2025]


def test_file_name_year_wins_over_text(tmp_path):
    make_hwpx(tmp_path / "2026학년도 업무분장.hwpx", [TABLE], title="2025학년도 대비 바뀐 업무 표시")
    assert school_years_in(tmp_path) == [2026]


def test_two_years_in_text_are_both_offered(tmp_path):
    make_hwpx(tmp_path / "업무분장표.hwpx", [TABLE], title="2026학년도 업무분장 (2025학년도 대비 변경)")
    assert school_years_in(tmp_path) == [2025, 2026]


def test_two_bunjang_files_of_different_years(tmp_path):
    make_hwpx(tmp_path / "2025학년도 업무분장.hwpx", [TABLE])
    make_hwpx(tmp_path / "2026학년도 업무분장.hwpx", [TABLE])
    assert school_years_in(tmp_path) == [2025, 2026]


def test_only_bunjang_named_files_when_present(tmp_path):
    make_hwpx(tmp_path / "업무분장표.hwpx", [TABLE], title="2026학년도 업무분장")
    make_xlsx(tmp_path / "2024학년도 학생명부.xlsx", {"A1": "2024학년도"}, [])
    assert school_years_in(tmp_path) == [2026]


def test_no_year_and_unreadable_and_temp_files(tmp_path):
    make_hwpx(tmp_path / "업무분장표.hwpx", [TABLE])
    (tmp_path / "~$2027학년도 업무분장.xlsx").write_bytes(b"x")
    (tmp_path / "업무분장(깨짐).xlsx").write_bytes(b"not a zip")
    assert school_years_in(tmp_path) == []


def test_no_bunjang_file(tmp_path):
    assert school_years_in(tmp_path) == []


TODAY = date(2026, 12, 10)


def test_choices_one_year_is_locked():
    assert year_choices([2025], TODAY) == ([2025], 2025, True)


def test_choices_many_years_pick_todays_school_year_if_listed():
    assert year_choices([2025, 2026], TODAY) == ([2025, 2026], 2026, False)
    assert year_choices([2023, 2024], TODAY) == ([2023, 2024], 2024, False)


def test_choices_none_falls_back_to_date():
    assert year_choices([], TODAY) == ([2025, 2026, 2027], 2026, False)
