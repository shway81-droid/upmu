"""_작업/docs.json 읽기·쓰기와 결재일 없는 공문 다루기."""
import json
import os
import re
from pathlib import Path

DOCS_FILE = "docs.json"
UNDATED = "날짜 미상"   # extract.py가 결재일 없는 공문에 붙이는 월 이름


def load_docs(work: Path) -> dict:
    return json.loads((Path(work) / DOCS_FILE).read_text(encoding="utf-8"))


def save_docs(work: Path, data: dict) -> None:
    path = Path(work) / DOCS_FILE
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _month_of_folder(name: str, school_year: int) -> tuple[str, int] | None:
    """1단계 월 폴더 이름('3월', '2027년 1월') → (월 이름, ym)."""
    m = re.fullmatch(r"(\d{1,2})월", name)
    if m:
        mon = int(m.group(1))
        year = school_year if mon >= 3 else school_year + 1
        return (f"{mon}월" if year == school_year else f"{year}년 {mon}월"), year * 100 + mon
    m = re.fullmatch(r"(\d{4})년 (\d{1,2})월", name)
    if m:
        year, mon = int(m.group(1)), int(m.group(2))
        return (f"{mon}월" if year == school_year else f"{year}년 {mon}월"), year * 100 + mon
    return None


def fill_undated(data: dict, school_year: int) -> int:
    """결재일을 못 읽은 공문을 들어 있는 월 폴더의 달에 둔다. 결재일 칸은 비워 둔다. 채운 건수를 돌려준다."""
    sy = data["meta"].get("school_year") or school_year
    filled = 0
    for d in data["docs"]:
        if d.get("date"):
            continue
        parts = d["rel"].split("/")
        hit = _month_of_folder(parts[1], sy) if len(parts) > 2 else None
        if hit:
            d["month"], d["ym"] = hit
            filled += 1
    seen = {(d["ym"], d["month"]) for d in data["docs"]}
    data["meta"]["months"] = [m for _, m in sorted(seen)]
    return filled


def title_key(title: str) -> str:
    """연도·월·차수·숫자·괄호 안·문장부호만 다른 제목을 같게 본다(extract.norm_title과 같은 규칙)."""
    t = re.sub(r"\(.*?\)", "", title)
    t = re.sub(r"20\d\d\s*학?년?도?\.?|\d{1,2}\s*월|\d+\s*차|\d+\s*주|\d+", "", t)
    return re.sub(r"[\s\.\-·,:_「」『』]", "", t)
