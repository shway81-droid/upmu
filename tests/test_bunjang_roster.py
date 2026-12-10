import json

from tests.fakes import make_hwpx
from upmu import config
from upmu.bunjang import (
    Duty, RosterRow, build_roster, chosen, extract_duties, find_bunjang_file, find_columns, is_admin,
    prepare_roster, read_roster, validate_roster, write_roster,
)

HEADER = ["담당자", "폴더명", "원래부서", "원래업무", "비고", "확인필요", "제외"]


def test_find_columns_with_spanning_headers():
    t = [["부서", "계", "계", "담당자", "업무 내용", "업무 내용", "업무 내용"]]
    m = find_columns(t)
    assert (m.dept, m.team, m.person, m.task) == ([0], [1, 2], [3], [4, 5, 6])


def test_find_columns_finds_header_below_title_row():
    t = [["2026학년도 업무분장", "", ""], ["부서", "담당자", "업무"], ["교무부", "김○○", "학적"]]
    assert find_columns(t).header_row == 1


def test_table_without_task_column_is_ignored():
    assert find_columns([["순", "보직 명", "성  명", "성별"], ["1", "교무부장", "김○○", "여"]]) is None


def test_two_department_tables_are_combined():
    a = [["부서", "계", "담당자", "업무내용"], ["교무부", "학적", "김○○", "∘학적"]]
    b = [["부서", "담당자", "계", "업무"], ["연구부", "이○○", "연구", "∘연수"]]
    duties = extract_duties([a, b])
    assert [(d.dept, d.person, d.team) for d in duties] == [("교무부", "김○○", "학적"), ("연구부", "이○○", "연구")]


def test_spanning_columns_joined_without_repeats():
    t = [["부서", "계", "계", "담당자", "업무내용", "업무내용"],
         ["교 무 부", "정보", "과학", "김○○", "∘가", "∘가"]]
    [d] = extract_duties([t])
    assert (d.dept, d.team, d.task) == ("교무부", "정보 과학", "∘가")


def test_person_with_many_teams_is_one_row():
    rows = build_roster([Duty("교무부", "학적", "김○○", "가"), Duty("교무부", "인사", "김○○", "나")])
    assert len(rows) == 1
    assert rows[0].folder == "교무부"
    assert "인사" in rows[0].note


def test_second_person_in_dept_gets_dept_dash_team():
    rows = build_roster([Duty("교무부", "학적", "김○○", "가"), Duty("교무부", "방과 후", "이○○", "나")])
    assert [r.folder for r in rows] == ["교무부", "교무부-방과후"]


def test_missing_team_uses_task_phrase_and_flags():
    rows = build_roster([
        Duty("교무부", "", "김○○", "∘학적 관리"),
        Duty("교무부", "", "이○○", "∘방과후학교 운영 및 강사 관리 - 강사 계약"),
    ])
    second = rows[1]
    assert second.folder.startswith("교무부-")
    suffix = second.folder.removeprefix("교무부-")
    assert 0 < len(suffix) <= 10 and suffix.startswith("방과후")
    assert "계 없음" in second.check


def test_duplicate_folder_gets_suffix_and_flag():
    rows = build_roster([
        Duty("교무부", "학적", "김○○", "가"),
        Duty("교무부", "방과후", "이○○", "나"),
        Duty("교무부", "방과후", "박○○", "다"),
    ])
    assert [r.folder for r in rows] == ["교무부", "교무부-방과후", "교무부-방과후-2"]
    assert "폴더명 중복" in rows[2].check


def test_multiple_names_in_one_cell_split():
    t = [["부서", "담당자", "업무"], ["교무부", "김○○, 이 ○○", "학적"]]
    assert [d.person for d in extract_duties([t])] == ["김○○", "이○○"]


def test_names_on_separate_lines_or_spaces_split(tmp_path):
    from upmu.bunjang import read_tables
    path = make_hwpx(tmp_path / "업무분장.hwpx", [[
        (0, 0, 1, 1, "부서"), (0, 1, 1, 1, "담당자"), (0, 2, 1, 1, "업무"),
        (1, 0, 1, 1, "교무부"), (1, 1, 1, 1, "김○○\n이○○"), (1, 2, 1, 1, "학적"),
    ]])
    assert [d.person for d in extract_duties(read_tables(path))] == ["김○○", "이○○"]
    t = [["부서", "담당자", "업무"], ["교무부", "박○○ 정○○", "학적"]]
    assert [d.person for d in extract_duties([t])] == ["박○○", "정○○"]


def test_title_after_name_and_spaced_name_stay_one_person():
    t = [["부서", "담당자", "업무"], ["교무부", "김○○ 부장", "학적"], ["연구부", "이 ○ ○", "연구"]]
    assert [d.person for d in extract_duties([t])] == ["김○○", "이○○"]


def test_admin_rows_marked_exclude():
    rows = build_roster([Duty("교무부", "학적", "김○○", "가"), Duty("행정실", "회계", "최○○", "나")])
    assert [r.exclude for r in rows] == ["", "Y"]


def test_folder_name_strips_invalid_chars():
    rows = build_roster([Duty("교무/학적:부", "", "김○○", "가")])
    assert rows[0].folder == "교무학적부"


def test_roster_csv_roundtrip_with_bom(tmp_path):
    p = tmp_path / "담당자.csv"
    rows = [RosterRow("김○○", "교무부", "교무부", "학적", "인사", "", "")]
    write_roster(rows, p)
    assert p.read_bytes()[:3] == b"\xef\xbb\xbf"
    assert p.read_text(encoding="utf-8-sig").splitlines()[0] == ",".join(HEADER)
    assert read_roster(p) == rows


def test_read_roster_accepts_cp949_from_excel(tmp_path):
    p = tmp_path / "담당자.csv"
    p.write_bytes(("담당자,폴더명,제외\r\n김○○,교무부,\r\n최○○,행정실,Y\r\n").encode("cp949"))
    rows = read_roster(p)
    assert [(r.person, r.folder, r.exclude) for r in rows] == [("김○○", "교무부", ""), ("최○○", "행정실", "Y")]


def test_read_roster_skips_blank_people(tmp_path):
    p = tmp_path / "담당자.csv"
    p.write_text("담당자,폴더명\n김○○,교무부\n,\n", encoding="utf-8-sig")
    assert len(read_roster(p)) == 1


def _row(person, folder, exclude=""):
    return RosterRow(person, folder, "", "", exclude=exclude)


def test_validate_roster_ok_and_ignores_excluded():
    rows = [_row("김○○", "교무부"), _row("최○○", "", "Y"), _row("박○○", "교무부", "Y")]
    assert validate_roster(rows) == []


def test_validate_roster_none_chosen():
    assert validate_roster([_row("김○○", "교무부", "Y")]) == ["받을 사람을 한 명 이상 체크해 주십시오."]


def test_validate_roster_empty_duplicate_and_bad_folder():
    rows = [_row("김○○", "교무부"), _row("이○○", "교무부"), _row("박○○", " "), _row("정○○", "연구/부")]
    problems = validate_roster(rows)
    assert "폴더명이 빈 사람이 1명 있습니다." in problems
    assert "폴더명이 겹칩니다: 교무부" in problems
    assert any("쓸 수 없는 글자" in p and "연구/부" in p for p in problems)


def test_is_admin_by_dept_or_folder():
    assert is_admin(RosterRow("최○○", "행정실-시설관리", "행정실", ""))
    assert is_admin(RosterRow("최○○", "조리", "", ""))
    assert not is_admin(RosterRow("김○○", "교무기획부-교무행정사", "교무기획부", ""))


def test_chosen_people():
    rows = [_row("김○○", "교무부"), _row("최○○", "행정실", "y")]
    assert [r.person for r in chosen(rows)] == ["김○○"]


def _bunjang(tmp_path):
    return make_hwpx(tmp_path / "2026 업무분장.hwpx", [[
        (0, 0, 1, 1, "부서"), (0, 1, 1, 1, "계"), (0, 2, 1, 1, "담당자"), (0, 3, 1, 1, "업무 내용"),
        (1, 0, 2, 1, "교무부"), (1, 1, 1, 1, "학적"), (1, 2, 1, 1, "김○○"), (1, 3, 1, 1, "∘학적"),
        (2, 1, 1, 1, "방과후"), (2, 2, 1, 1, "이○○"), (2, 3, 1, 1, "∘방과후"),
    ]])


def test_find_bunjang_file_prefers_named_and_skips_temp(tmp_path):
    (tmp_path / "~$업무분장.hwpx").write_bytes(b"x")
    (tmp_path / "기타.xlsx").write_bytes(b"x")
    named = _bunjang(tmp_path)
    assert find_bunjang_file(tmp_path) == named


def test_prepare_roster_keeps_existing_file(tmp_path):
    _bunjang(tmp_path)
    p = tmp_path / config.ROSTER_FILE
    p.write_text("담당자,폴더명\n김○○,내가고친이름\n", encoding="utf-8-sig")
    before = p.read_bytes()
    st = prepare_roster(tmp_path)
    assert st.kind == "existing" and st.rows == 1
    assert p.read_bytes() == before


def test_prepare_roster_created_writes_duties_json(tmp_path):
    _bunjang(tmp_path)
    st = prepare_roster(tmp_path)
    assert st.kind == "created" and st.rows == 2
    assert [r.folder for r in read_roster(st.path)] == ["교무부", "교무부-방과후"]
    duties = json.loads((tmp_path / config.WORK_DIR / config.DUTIES_FILE).read_text(encoding="utf-8"))
    assert duties[1] == {"dept": "교무부", "team": "방과후", "person": "이○○", "task": "∘방과후"}


def test_prepare_roster_blank_when_no_bunjang(tmp_path):
    st = prepare_roster(tmp_path)
    assert st.kind == "blank" and st.rows == 0 and st.reason
    assert st.path.read_text(encoding="utf-8-sig").strip() == ",".join(HEADER)


def test_prepare_roster_blank_when_no_usable_table(tmp_path):
    make_hwpx(tmp_path / "업무분장.hwpx", [[(0, 0, 1, 1, "순"), (0, 1, 1, 1, "성명")]])
    st = prepare_roster(tmp_path)
    assert st.kind == "blank" and "표" in st.reason


def test_prepare_roster_blank_for_old_hwp_says_resave(tmp_path):
    (tmp_path / "업무분장.hwp").write_bytes(b"x")
    st = prepare_roster(tmp_path)
    assert st.kind == "blank" and "hwpx" in st.reason
