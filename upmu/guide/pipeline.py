"""5단계 '업무 길잡이 만들기'의 순서.

① 읽기(extract.py 사본) ② 담당자 탭 ③ 공문을 담당자 칸에 넣기 ④ 1년 흐름 ⑤ 생성(build_html.py 사본) ⑥ 검사(verify.py 사본)
업무별로 나누지 않는다. 탭은 담당자, 탭 안은 월별(사용자 결정 2026-12-10).
창(app.py)과 떼어 두어 창 없이 시험한다.
"""
import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol

from upmu import config
from upmu.bunjang import RosterRow
from upmu.guide.assign import Verdict, apply_verdicts, assign
from upmu.guide.docsfile import DOCS_FILE, fill_undated, load_docs, save_docs
from upmu.guide.flow import make_notes
from upmu.guide.pdftext import read_pdf_cells
from upmu.guide.runscript import no_console_window, run_script, script_path
from upmu.guide.tasks import Group, build_groups, load_duties, write_tasks_json

DATE_CHECK = "결재일 형식"   # verify.py의 검사 이름. 결재일 없는 공문이 있으면 알림으로 돌린다


class GuideStopped(BaseException):
    """멈춤. extract.py가 PDF마다 except Exception으로 감싸므로 BaseException이어야 빠져나온다."""


class GuideUi(Protocol):
    def status(self, text: str) -> None: ...


@dataclass
class Prepared:
    data: dict
    groups: list[Group]
    verdicts: list[Verdict]
    notext: int
    undated: int


@dataclass
class GuideResult:
    html: Path | None
    docs: int
    people: int
    notext: int
    undated: int
    failed: list[str]
    stopped: bool
    message: str
    empty: list[str] = field(default_factory=list)   # 받기로 했는데 공문이 하나도 없는 담당자 폴더


def _count_bodies(root: Path) -> int:
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith(("_", "."))]
        n += sum(1 for f in fn if "(본문))" in f and f.lower().endswith(".pdf"))
    return n


def _check(stop: threading.Event) -> None:
    if stop.is_set():
        raise GuideStopped()


def prepare(work_dir: Path, rows: list[RosterRow], school_year: int, ui: GuideUi, stop: threading.Event,
            read_pdf: Callable | None = None, reuse: bool = False) -> Prepared | None:
    """①~③. 본문이 0건이면 None."""
    work_dir = Path(work_dir)
    work = work_dir / config.WORK_DIR
    log = work / config.GUIDE_LOG_FILE
    notext = 0
    if not (reuse and (work / DOCS_FILE).exists()):
        (work / DOCS_FILE).unlink(missing_ok=True)   # 공문이 0건이면 extract.py는 docs.json을 새로 쓰지 않는다
        total, done = _count_bodies(work_dir), 0
        reader = read_pdf or read_pdf_cells

        def counted(path):
            nonlocal done, notext
            _check(stop)
            done += 1
            ui.status(config.GUIDE_TEXT["reading"].format(n=done, total=total))
            try:
                text, pages = reader(path)
            except Exception:
                notext += 1
                raise
            if len(text.strip()) < 50:
                notext += 1
            return text, pages

        run_script(script_path("extract"), ["--root", str(work_dir)], log,
                   patch=lambda m: setattr(m, "read_pdf", counted), block_fitz=True)
    _check(stop)
    if not (work / DOCS_FILE).exists():
        return None
    data = load_docs(work)
    if not data["docs"]:
        return None
    ui.status(config.GUIDE_TEXT["sorting"])
    fill_undated(data, school_year)
    undated = sum(1 for d in data["docs"] if not d["date"])
    groups = build_groups(rows, load_duties(work_dir))
    verdicts = assign(data["docs"], groups)
    return Prepared(data, groups, verdicts, notext, undated)


def _result(**kw) -> GuideResult:
    base = dict(html=None, docs=0, people=0, notext=0, undated=0, failed=[], stopped=False, message="")
    base.update(kw)
    return GuideResult(**base)


def build_guide(work_dir: Path, rows: list[RosterRow], school_year: int, ui: GuideUi, stop: threading.Event,
                read_pdf: Callable | None = None) -> GuideResult:
    work_dir = Path(work_dir)
    work = work_dir / config.WORK_DIR
    log = work / config.GUIDE_LOG_FILE
    work.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} 길잡이 만들기\n")
    stopped = _result(stopped=True, message=config.GUIDE_TEXT["stopped"])
    try:
        prep = prepare(work_dir, rows, school_year, ui, stop, read_pdf=read_pdf)
    except GuideStopped:
        return stopped
    if prep is None:
        return _result(message=config.GUIDE_TEXT["no_docs"])
    data, groups, verdicts = prep.data, prep.groups, prep.verdicts
    docs = data["docs"]
    if stop.is_set():
        return stopped

    ui.status(config.GUIDE_TEXT["building"])
    apply_verdicts(data, verdicts)
    task_ids = [t.id for g in groups for t in g.tasks]
    school = data["meta"].get("school", "")
    notes = make_notes(docs, task_ids, school)
    save_docs(work, data)
    write_tasks_json(groups, work / "tasks.json")
    (work / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        run_script(script_path("build_html"), ["--root", str(work_dir)], log)
    except PermissionError:
        return _result(message=config.GUIDE_TEXT["html_locked"])
    short = school.replace("등학교", "")
    html = work_dir / f"{short}_업무파악.html"

    out = run_script(script_path("verify"), ["--root", str(work_dir)], log,
                     patch=no_console_window).output
    failed = []
    for line in out.splitlines():
        if line.startswith("FAIL"):
            msg = line[4:].strip()
            if msg.startswith(DATE_CHECK) and prep.undated:
                continue
            failed.append(msg)

    shown = [d for d in docs if not d["excluded"]]
    used = {d["group"] for d in shown}
    empty = [g.label for gi, g in enumerate(groups) if gi not in used]
    return _result(html=html, docs=len(shown), people=len(used), empty=empty,
                   notext=prep.notext, undated=prep.undated, failed=failed)


def has_downloads(work_dir: Path) -> bool:
    """이미 받은 공문이 있는가(_작업/진행.json에 끝난 묶음)."""
    path = Path(work_dir) / config.WORK_DIR / config.PROGRESS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return any(b.get("status") == "done" for b in data.get("batches", []))


def guide_summary(result: GuideResult) -> str:
    if result.html is None:
        return result.message
    lines = [f"업무 길잡이를 만들었습니다: {result.html.name}",
             f"담당자 {result.people}명, 문서 {result.docs}건을 담당자별·월별로 담았습니다."]
    if result.notext:
        lines.append(f"글자를 읽지 못한 PDF {result.notext}건은 제목만 보입니다.")
    if result.undated:
        lines.append(f"결재일을 읽지 못한 공문 {result.undated}건은 들어 있던 달에 보입니다.")
    if result.empty:
        lines.append(f"공문이 없는 담당자 폴더: {', '.join(result.empty)}. 담당자.csv의 폴더명이 "
                     "받은 폴더 이름과 같은지 확인해 주십시오.")
    if result.failed:
        lines.append(f"검사에서 걸린 것: {result.failed[0]} (자세한 내용: {config.WORK_DIR}\\{config.GUIDE_LOG_FILE})")
    lines += ["※ " + n for n in config.GUIDE_TEXT["notices"]]
    return "\n".join(lines)
