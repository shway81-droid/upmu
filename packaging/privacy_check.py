"""공개 전 개인정보 검사.

이 PC의 실제 작업 폴더에서 담당자·기안자 이름과 학교명을 **실행할 때 읽어** 찾는다.
찾는 낱말은 파일로 남기지 않고 화면에도 찍지 않는다(건수와 걸린 위치 `경로:줄`만).

실행: PYTHONUTF8=1 .venv/Scripts/python packaging/privacy_check.py [--roots 폴더]... [--history] 경로...
  --roots   이름을 읽을 작업 폴더(여러 번 줄 수 있음). 없으면 바탕 화면의 `업무파악*` 폴더 전부.
  --history 폴더 경로마다 git 기록 전체(`git log -p --all`)도 검사.
  경로      검사할 폴더나 파일. 폴더는 `.git`을 뺀 모든 파일(바이너리 안 글자 포함)과 파일 이름을 본다.
검사 낱말이 0개이거나 걸린 곳이 있으면 종료 코드 1. 출력 경로에서 낱말이 든 폴더·파일 이름은 [가림-…]으로 바꾼다.
"""
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROSTER_FILE = "담당자.csv"
WORK_DIR = "_작업"
_SPACE = re.compile(r"\s+")


def school_variants(school: str) -> set[str]:
    s = _SPACE.sub("", school)
    if s.endswith("초등학교"):
        stem = s[:-4]
        return {s, stem + "초", stem}
    if s.endswith("초"):
        stem = s[:-1]
        return {stem + "초등학교", s, stem}
    if s.endswith("등학교"):            # 고등학교
        stem = s[:-4]
        return {s, stem + s[-4], stem}
    if s.endswith("학교"):              # 중학교 등
        stem = s[:-3]
        return {s, s[:-2], stem}
    return {s}


def _roster_people(path: Path) -> list[str]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")  # 엑셀로 고쳐 저장한 담당자.csv (프로그램의 read_roster와 같은 대체)
    rows = list(csv.reader(text.splitlines()))
    if not rows or "담당자" not in rows[0]:
        return []
    i = rows[0].index("담당자")
    return [r[i] for r in rows[1:] if len(r) > i]


def _duty_people(path: Path) -> list[str]:
    return [d.get("person", "") for d in json.loads(path.read_text(encoding="utf-8"))]


def _docs_terms(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = [d.get("drafter", "") for d in data.get("docs", [])]
    school = data.get("meta", {}).get("school", "")
    if school:
        out += sorted(school_variants(school))
    return out


def collect_terms(roots: list[Path]) -> set[str]:
    raw = []
    for root in roots:
        root = Path(root)
        for path, reader in ((root / ROSTER_FILE, _roster_people),
                             (root / WORK_DIR / "분장표.json", _duty_people),
                             (root / WORK_DIR / "docs.json", _docs_terms)):
            try:
                raw += reader(path)
            except (OSError, ValueError, UnicodeDecodeError, AttributeError, TypeError):
                continue  # 없거나 깨진 파일은 그 파일만 건너뛴다
    return {t for t in (_SPACE.sub("", x or "") for x in raw) if len(t) >= 2}


def _pattern(terms: set[str]) -> re.Pattern:
    return re.compile("|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)))


def scan_text(text: str, terms: set[str]) -> list[int]:
    if not terms:
        return []
    pat = _pattern(terms)
    return [n for n, line in enumerate(text.splitlines(), 1) if pat.search(_SPACE.sub("", line))]


def mask_path(rel: str, terms: set[str]) -> str:
    """출력용 경로: 검사 낱말이 든 경로 조각(폴더·파일 이름)을 가린다. 낱말이 화면에 나오지 않게 한다."""
    parts = rel.replace("\\", "/").split("/")
    return "/".join(f"[가림-{hashlib.sha1(p.encode('utf-8')).hexdigest()[:8]}]" if scan_text(p, terms) else p
                    for p in parts)


def _scan_file(path: Path, rel: str, terms: set[str]) -> list[tuple[str, int]]:
    shown = mask_path(rel, terms)
    hits = [(shown, 0)] if shown != rel else []
    try:
        text = path.read_bytes().decode("utf-8", errors="ignore")
    except OSError:
        return hits
    return hits + [(shown, n) for n in scan_text(text, terms)]


def scan_tree(root: Path, terms: set[str]) -> list[tuple[str, int]]:
    root = Path(root)
    hits = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/") or not path.is_file():
            continue
        hits += _scan_file(path, rel, terms)
    return hits


def scan_history(repo: Path, terms: set[str]) -> list[tuple[str, int]]:
    r = subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(repo), "log", "-p", "--all",
                        "--format=commit %H%n%an <%ae>%n%B"], capture_output=True)
    if r.returncode != 0:
        return [("history(git 실패)", 0)]
    text = r.stdout.decode("utf-8", errors="ignore")
    return [("history", n) for n in scan_text(text, terms)]


def default_roots() -> list[Path]:
    desktop = Path.home() / "Desktop"
    return sorted(p for p in desktop.glob("업무파악*") if p.is_dir())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="공개 전 개인정보 검사")
    ap.add_argument("--roots", action="append", type=Path, help="이름을 읽을 작업 폴더")
    ap.add_argument("--history", action="store_true", help="git 기록도 검사")
    ap.add_argument("paths", nargs="*", type=Path)
    args = ap.parse_args(argv)
    terms = collect_terms(args.roots if args.roots else default_roots())
    hits = []
    for p in args.paths:
        name = mask_path(p.name, terms)
        if p.is_dir():
            hits += [(f"{name}/{rel}", n) for rel, n in scan_tree(p, terms)]
            if args.history and (p / ".git").exists():
                hits += [(f"{name}/{rel}", n) for rel, n in scan_history(p, terms)]
        elif p.is_file():
            hits += _scan_file(p, p.name, terms)
        else:
            hits.append((f"{name} (없음)", 0))
    print(f"검사 낱말 {len(terms)}개")
    print(f"걸린 곳 {len(hits)}곳")
    for rel, n in hits[:200]:
        print(f"  {rel}:{n}")
    return 1 if not terms or hits else 0


if __name__ == "__main__":
    sys.exit(main())
