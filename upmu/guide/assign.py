"""공문을 담당자 탭에 넣는다. 사람마다 업무 칸은 하나뿐이다(업무별로 나누지 않음, 사용자 결정 2026-12-10).

받기로 한 폴더(담당자.csv)에 든 공문은 그 사람의 칸으로, 그 밖의 폴더에 든 공문은 화면에서 뺀다.
"""
from dataclasses import dataclass

from upmu.guide.tasks import Group


@dataclass
class Verdict:
    doc_id: str
    folder: str
    group: int | None
    task: str | None
    src: str   # person | excluded


def assign(docs: list[dict], groups: list[Group]) -> list[Verdict]:
    index = {g.label: i for i, g in enumerate(groups)}
    out = []
    for d in docs:
        gi = index.get(d["folder"]) if d["folder"] else None
        if gi is None:
            out.append(Verdict(d["id"], d["folder"], None, None, "excluded"))
        else:
            out.append(Verdict(d["id"], d["folder"], gi, groups[gi].tasks[0].id, "person"))
    return out


def apply_verdicts(data: dict, verdicts: list[Verdict]) -> None:
    """build_html.py·verify.py가 읽는 칸을 채운다. task_src는 이 프로그램만 쓴다."""
    by_id = {v.doc_id: v for v in verdicts}
    for d in data["docs"]:
        v = by_id[d["id"]]
        d["excluded"] = v.group is None
        d["group"] = v.group
        d["task_id"] = None if v.group is None else (v.task or f"g{v.group}_etc")
        d["task_src"] = v.src
