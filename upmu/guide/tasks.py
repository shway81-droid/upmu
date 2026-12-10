"""담당자.csv(받을 사람)와 분장표 → 탭(사람마다 업무 칸 하나), _작업/tasks.json."""
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from upmu import config
from upmu.bunjang import Duty, RosterRow, UnsupportedFile, chosen, extract_duties, find_bunjang_file, read_tables


@dataclass
class TaskDef:
    id: str
    name: str
    desc: str   # 그 사람이 맡은 계 이름들(화면의 "업무분장:" 줄)


@dataclass
class Group:
    label: str
    person: str
    tasks: list[TaskDef]


def load_duties(work_dir: Path) -> list[Duty]:
    """1단계가 남긴 _작업/분장표.json. 없으면 분장표 파일을 다시 읽는다. 못 읽으면 빈 목록."""
    work_dir = Path(work_dir)
    saved = work_dir / config.WORK_DIR / config.DUTIES_FILE
    try:
        if saved.exists():
            return [Duty(**d) for d in json.loads(saved.read_text(encoding="utf-8"))]
        src = find_bunjang_file(work_dir)
        return extract_duties(read_tables(src)) if src else []
    except (OSError, UnsupportedFile, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, TypeError):
        return []


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _first_phrase(task: str) -> str:
    text = task.strip().lstrip("∘-·• ").strip()
    return _clean(re.split(r"[∘,(/]|\s-\s", text)[0])


def build_groups(rows: list[RosterRow], duties: list[Duty]) -> list[Group]:
    """받을 사람마다 탭 하나, 업무 칸 하나(이름은 config.GUIDE_CHIP_NAME). 칸 설명은 분장표의 계 이름을 차례대로."""
    groups = []
    for gi, row in enumerate(chosen(rows)):
        label = row.folder.strip()
        names: list[str] = []
        for d in duties:
            if d.person != row.person:
                continue
            name = _clean(d.team) or _first_phrase(d.task)
            if name and name not in names:
                names.append(name)
        groups.append(Group(label, row.person, [TaskDef(f"t{gi}_0", config.GUIDE_CHIP_NAME, " / ".join(names))]))
    return groups


def write_tasks_json(groups: list[Group], path: Path) -> None:
    data = {"groups": [
        {"label": g.label, "folders": [g.label], "drafters": [],
         "tasks": [{"id": t.id, "name": t.name, "desc": t.desc, "pattern": "(?!)", "order": i}
                   for i, t in enumerate(g.tasks)]}
        for g in groups]}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
