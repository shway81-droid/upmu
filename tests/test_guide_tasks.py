import json

from upmu.bunjang import Duty, RosterRow, write_duties
from upmu.guide.tasks import build_groups, load_duties, write_tasks_json
from tests.fakes import make_hwpx


def _row(person, folder, exclude=""):
    return RosterRow(person=person, folder=folder, dept="", task="", exclude=exclude)


DUTIES = [
    Duty("교무기획부", "학교폭력", "김○○", "∘학교폭력 예방 교육∘전담기구 운영"),
    Duty("교무기획부", "방과후", "김○○", "∘방과후학교 프로그램∘강사 계약"),
    Duty("연구기획부", "정보", "이○○", "∘정보 기기 관리"),
]


def test_group_per_chosen_person_in_roster_order():
    rows = [_row("이○○", "연구기획부-정보"), _row("박○○", "행정실", "Y"), _row("김○○", "교무기획부")]
    groups = build_groups(rows, DUTIES)
    assert [(g.label, g.person) for g in groups] == [("연구기획부-정보", "이○○"), ("교무기획부", "김○○")]


def test_one_task_per_person_with_flow_chip_name():
    (g,) = build_groups([_row("김○○", "교무기획부")], DUTIES)
    assert [(t.id, t.name, t.desc) for t in g.tasks] == [("t0_0", "1년 흐름 보기", "학교폭력 / 방과후")]


def test_desc_lists_teams_once_and_falls_back_to_first_phrase():
    duties = [Duty("교무기획부", "학적", "김○○", "가"), Duty("교무기획부", "학적", "김○○", "나"),
              Duty("교무기획부", "", "김○○", "∘○○  운영∘△△")]
    (g,) = build_groups([_row("김○○", "교무기획부")], duties)
    assert g.tasks[0].desc == "학적 / ○○ 운영"


def test_person_missing_from_bunjang_has_empty_desc():
    (g,) = build_groups([_row("최○○", "교무기획부-돌봄")], DUTIES)
    assert [(t.id, t.name, t.desc) for t in g.tasks] == [("t0_0", "1년 흐름 보기", "")]


def test_load_duties_prefers_saved_json(tmp_path):
    write_duties(DUTIES[:1], tmp_path / "_작업" / "분장표.json")
    assert load_duties(tmp_path) == DUTIES[:1]


def test_load_duties_rereads_bunjang_when_no_json(tmp_path):
    cells = [(0, 0, 1, 1, "부서"), (0, 1, 1, 1, "계"), (0, 2, 1, 1, "업무내용"), (0, 3, 1, 1, "담당자"),
             (1, 0, 1, 1, "교무기획부"), (1, 1, 1, 1, "학교폭력"), (1, 2, 1, 1, "∘학교폭력 예방"),
             (1, 3, 1, 1, "김○○")]
    make_hwpx(tmp_path / "업무분장.hwpx", [cells])
    assert load_duties(tmp_path) == [Duty("교무기획부", "학교폭력", "김○○", "∘학교폭력 예방")]


def test_load_duties_empty_when_unreadable(tmp_path):
    assert load_duties(tmp_path) == []
    (tmp_path / "업무분장.hwpx").write_bytes(b"not a zip")
    assert load_duties(tmp_path) == []


def test_tasks_json_shape(tmp_path):
    groups = build_groups([_row("김○○", "교무기획부")], DUTIES)
    write_tasks_json(groups, tmp_path / "tasks.json")
    data = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    assert "school" not in data and "school_short" not in data
    (g,) = data["groups"]
    assert (g["label"], g["folders"], g["drafters"]) == ("교무기획부", ["교무기획부"], [])
    assert g["tasks"] == [{"id": "t0_0", "name": "1년 흐름 보기", "desc": "학교폭력 / 방과후",
                           "pattern": "(?!)", "order": 0}]
