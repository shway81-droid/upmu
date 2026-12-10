"""저장 결과 글자 해석, 받은 파일 옮기기, 보고서."""
import csv
import os
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from upmu import config
from upmu.state import BatchRecord

_OK_LINE = re.compile(r"^(.*?)\s*\.{6}\s*ok\s*$", re.IGNORECASE)
_PENDING_LINE = re.compile(r"\.{6}\s*$")


@dataclass
class SaveMessage:
    paths: list[Path]
    done: bool
    cancelled: bool
    notices: list[str]


def parse_save_message(text: str) -> SaveMessage:
    """문서저장 창(#pMsg)의 글자를 읽는다."""
    paths, notices = [], []
    done = config.SAVE_TEXT["all_saved"] in text
    cancelled = config.SAVE_TEXT["cancelled"] in text
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _OK_LINE.match(line)
        if m:
            paths.append(Path(re.sub(r"\\{2,}", r"\\", m.group(1).strip())))
        elif _PENDING_LINE.search(line):
            continue
        elif config.SAVE_TEXT["all_saved"] in line or config.SAVE_TEXT["cancelled"] in line:
            continue
        else:
            notices.append(line)
    return SaveMessage(paths, done, cancelled, notices)


def _same_dir(a: Path, b: Path) -> bool:
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def saved_elsewhere(paths: list[Path], inbox: Path) -> Path | None:
    """저장 창에서 _받는중이 아닌 폴더를 골랐으면 그 폴더. 저장 창은 그 폴더를 기억해 계속 그리로 저장한다."""
    for p in paths:
        if not _same_dir(Path(p).parent, inbox):
            return Path(p).parent
    return None


def move_into(paths: list[Path], dest: Path, inbox: Path | None = None) -> list[Path]:
    """저장 창이 알려 준 파일만 dest로 가져온다. 그 폴더의 다른 파일은 건드리지 않는다.

    _받는중(inbox) 안의 파일은 옮기고, 밖(사용자의 다른 폴더)의 파일은 복사만 한다.
    저장 창이 기억한 폴더가 사용자의 예전 결과 폴더일 수 있어서, 거기서 파일을 빼 가면 안 된다.
    """
    Path(dest).mkdir(parents=True, exist_ok=True)
    moved = []
    for p in paths:
        src = _actual_file(Path(p))
        target = Path(dest) / src.name
        if inbox is not None and not _same_dir(src.parent, inbox):
            shutil.copy2(src, target)
        else:
            _replace_when_free(src, target)
        moved.append(target)
    return moved


def _squash(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()


def _actual_file(reported: Path) -> Path:
    """저장 창 결과 글자는 화면 글자(innerText)라 제목 속 연속 공백을 한 칸으로 보여 준다(실측 2026-12-09).
    그 이름의 파일이 없으면 같은 폴더에서 공백만 다른 파일을 찾는다. 딱 하나일 때만 그것으로 본다."""
    if reported.exists():
        return reported
    try:
        want = _squash(reported.name)
        same = [c for c in reported.parent.iterdir() if c.is_file() and _squash(c.name) == want]
    except OSError:
        same = []
    return same[0] if len(same) == 1 else reported


def _replace_when_free(src, target, tries: int = 60, pause: float = 0.5) -> None:
    """막 저장된 파일은 백신·색인 프로그램이 잠깐 쥐고 있을 수 있다(실측 2026-12-09). 30초까지 다시 시도한다."""
    for i in range(tries):
        try:
            os.replace(src, target)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(pause)


def count_saved(paths: list[Path]) -> tuple[int, int]:
    body = sum(1 for p in paths if "(본문)" in Path(p).name)
    return body, len(paths)


def set_aside_leftovers(inbox: Path, work_dir: Path, now: datetime) -> Path | None:
    inbox = Path(inbox)
    if not inbox.is_dir():
        return None
    files = [p for p in inbox.iterdir() if p.is_file()]
    if not files:
        return None
    out = Path(work_dir) / config.LEFTOVER_DIR / now.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    for p in files:
        shutil.move(str(p), str(out / p.name))
    return out


REPORT_HEADER = ["담당자", "월", "조회", "예상", "저장된 본문", "전체 파일", "차이", "메모"]


def write_error_log(work_dir: Path, exc: BaseException, now: datetime) -> Path:
    """예상 못한 오류의 전체 내용을 _작업/오류기록.txt 끝에 붙인다(메모장에서 읽히게 UTF-8 BOM)."""
    import traceback
    path = Path(work_dir) / config.WORK_DIR / config.ERROR_LOG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    new = not path.exists()
    with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="\r\n") as f:
        f.write(f"===== {now:%Y-%m-%d %H:%M:%S} =====\n{text}\n")
    return path


def write_report(records: list[BatchRecord], path: Path) -> None:
    groups: dict[tuple[str, str], list[BatchRecord]] = {}
    for r in records:
        groups.setdefault((r.person, r.ym), []).append(r)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(REPORT_HEADER)
        for (person, ym), rs in groups.items():
            listed = max(r.listed for r in rs)
            expected = sum(r.checked - r.non_electronic for r in rs)
            body = sum(r.body_saved for r in rs)
            files = sum(r.files_saved for r in rs)
            notes = "; ".join(r.note for r in rs if r.note)
            w.writerow([person, ym, listed, expected, body, files, expected - body, notes])
