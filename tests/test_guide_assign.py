from upmu.bunjang import RosterRow
from upmu.guide.assign import apply_verdicts, assign
from upmu.guide.tasks import build_groups

A, B = "교무기획부", "연구기획부-정보"


def _groups():
    return build_groups([RosterRow("김○○", A, "", ""), RosterRow("이○○", B, "", "")], [])


def doc(n, folder):
    return {"id": f"2025-{n}", "folder": folder, "title": "○○ 안내"}


def test_each_doc_goes_to_its_persons_only_task():
    vs = assign([doc(1, A), doc(2, B)], _groups())
    assert [(v.group, v.task, v.src) for v in vs] == [(0, "t0_0", "person"), (1, "t1_0", "person")]


def test_unknown_or_empty_folder_is_excluded():
    vs = assign([doc(1, "행정실"), doc(2, "")], _groups())
    assert [(v.group, v.task, v.src) for v in vs] == [(None, None, "excluded")] * 2


def test_apply_verdicts_fills_script_fields():
    data = {"docs": [doc(1, A), doc(2, "행정실")]}
    apply_verdicts(data, assign(data["docs"], _groups()))
    assert [(d["excluded"], d["group"], d["task_id"], d["task_src"]) for d in data["docs"]] == [
        (False, 0, "t0_0", "person"), (True, None, None, "excluded")]
