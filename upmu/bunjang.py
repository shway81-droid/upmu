"""업무분장표(hwpx·xlsx)를 읽어 담당자 목록 초안을 만든다."""
import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from upmu import config

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
SS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

Table = list[list[str]]


class UnsupportedFile(Exception):
    """hwp(구형)·pdf 등 읽지 않는 형식."""


def _num_key(name: str) -> int:
    m = re.search(r"(\d+)\.xml$", name)
    return int(m.group(1)) if m else 0


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# ── hwpx ────────────────────────────────────────────────────────────────

def _hwpx_cell_text(tc: ET.Element) -> str:
    parts = []
    for p in tc.iter(HP + "p"):
        line = "".join(t.text or "" for t in p.findall(f"{HP}run/{HP}t"))
        if line.strip():
            parts.append(line)
    return _clean(" ".join(parts))


def _hwpx_table(tbl: ET.Element) -> Table:
    cells = []
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            addr = tc.find(HP + "cellAddr")
            span = tc.find(HP + "cellSpan")
            r, c = int(addr.get("rowAddr")), int(addr.get("colAddr"))
            rs = int(span.get("rowSpan", 1)) if span is not None else 1
            cs = int(span.get("colSpan", 1)) if span is not None else 1
            cells.append((r, c, rs, cs, _hwpx_cell_text(tc)))
    if not cells:
        return []
    rows = max(int(tbl.get("rowCnt") or 0), max(r + rs for r, _, rs, _, _ in cells))
    cols = max(int(tbl.get("colCnt") or 0), max(c + cs for _, c, _, cs, _ in cells))
    grid = [["" for _ in range(cols)] for _ in range(rows)]
    for r, c, rs, cs, text in cells:
        for rr in range(r, r + rs):
            for cc in range(c, c + cs):
                grid[rr][cc] = text
    return grid


def _outer_tables(el: ET.Element):
    for ch in el:
        if ch.tag == HP + "tbl":
            yield ch
        else:
            yield from _outer_tables(ch)


def _read_hwpx(path: Path) -> list[Table]:
    tables = []
    with zipfile.ZipFile(path) as z:
        names = sorted(
            (n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)), key=_num_key
        )
        for n in names:
            root = ET.fromstring(z.read(n))
            tables.extend(_hwpx_table(t) for t in _outer_tables(root))
    return [t for t in tables if t]


# ── xlsx ────────────────────────────────────────────────────────────────

def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


def _split_ref(ref: str) -> tuple[int, int]:
    m = re.match(r"([A-Z]+)(\d+)$", ref)
    return int(m.group(2)) - 1, _col_index(m.group(1))


def _read_xlsx(path: Path) -> list[Table]:
    tables = []
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(SS + "si"):
                shared.append(_clean("".join(t.text or "" for t in si.iter(SS + "t"))))
        sheets = sorted(
            (n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=_num_key
        )
        for n in sheets:
            root = ET.fromstring(z.read(n))
            values: dict[tuple[int, int], str] = {}
            for c in root.iter(SS + "c"):
                r, col = _split_ref(c.get("r"))
                kind = c.get("t")
                if kind == "s":
                    v = c.find(SS + "v")
                    text = shared[int(v.text)] if v is not None else ""
                elif kind == "inlineStr":
                    text = _clean("".join(t.text or "" for t in c.iter(SS + "t")))
                else:
                    v = c.find(SS + "v")
                    text = _clean(v.text or "") if v is not None else ""
                values[(r, col)] = text
            merges = []
            for m in root.iter(SS + "mergeCell"):
                a, b = m.get("ref").split(":")
                merges.append((_split_ref(a), _split_ref(b)))
            if not values:
                continue
            rows = max([r for r, _ in values] + [b[0] for _, b in merges]) + 1
            cols = max([c for _, c in values] + [b[1] for _, b in merges]) + 1
            grid = [["" for _ in range(cols)] for _ in range(rows)]
            for (r, c), text in values.items():
                grid[r][c] = text
            for (r1, c1), (r2, c2) in merges:
                text = grid[r1][c1]
                for rr in range(r1, r2 + 1):
                    for cc in range(c1, c2 + 1):
                        grid[rr][cc] = text
            tables.append(grid)
    return tables


def read_tables(path: Path) -> list[Table]:
    """표마다 병합 칸을 채운 격자를 돌려준다."""
    suffix = Path(path).suffix.lower()
    if suffix == ".hwpx":
        return _read_hwpx(Path(path))
    if suffix == ".xlsx":
        return _read_xlsx(Path(path))
    raise UnsupportedFile(f"{suffix} 파일은 읽지 않습니다. hwpx나 xlsx로 다시 저장해 주십시오.")


# ── 표 → 업무 목록 ──────────────────────────────────────────────────────

@dataclass
class Duty:
    dept: str
    team: str
    person: str
    task: str


@dataclass
class ColumnMap:
    header_row: int
    dept: list[int] = field(default_factory=list)
    team: list[int] = field(default_factory=list)
    person: list[int] = field(default_factory=list)
    task: list[int] = field(default_factory=list)


def _nospace(text: str) -> str:
    return re.sub(r"\s+", "", text)


def find_columns(table: Table) -> ColumnMap | None:
    """앞 3행에서 머리글 행을 찾는다. 담당자 열과 업무 열이 둘 다 있어야 한다."""
    for ri, row in enumerate(table[:3]):
        m = ColumnMap(header_row=ri)
        for ci, cell in enumerate(row):
            key = _nospace(cell)
            for fieldname, words in config.HEADER_WORDS.items():
                if key in words:
                    getattr(m, fieldname).append(ci)
                    break
        if m.person and m.task:
            return m
    return None


def _join_cols(row: list[str], cols: list[int]) -> str:
    out: list[str] = []
    for c in cols:
        v = row[c].strip() if c < len(row) else ""
        if v and (not out or out[-1] != v):
            out.append(v)
    return " ".join(out)


def _split_people(cell: str) -> list[str]:
    """한 칸의 담당자들. 쉼표·빗금·가운뎃점, 그리고 띄어쓰기·줄바꿈으로 나뉜 이름(2글자 이상씩)을 사람마다 나눈다.
    '이 ○ ○'처럼 한 글자씩 띄운 이름은 붙이고, '부장' 같은 직함은 뺀다."""
    people = []
    for part in re.split(r"[,/·\n]+", cell):
        tokens = [t for t in part.split() if t not in config.TITLE_WORDS]
        if len(tokens) > 1 and all(len(t) >= 2 for t in tokens):
            people += tokens
        elif tokens:
            people.append("".join(tokens))
    return people


def extract_duties(tables: list[Table]) -> list[Duty]:
    person_words = set(config.HEADER_WORDS["person"])
    duties = []
    for t in tables:
        m = find_columns(t)
        if m is None:
            continue
        for row in t[m.header_row + 1:]:
            people_cell = _join_cols(row, m.person)
            if not people_cell or _nospace(people_cell) in person_words:
                continue
            dept = _nospace(_join_cols(row, m.dept))
            team = _join_cols(row, m.team)
            task = _join_cols(row, m.task)
            for person in _split_people(people_cell):
                duties.append(Duty(dept, team, person, task))
    return duties


# ── 업무 목록 → 담당자.csv ───────────────────────────────────────────────

@dataclass
class RosterRow:
    person: str
    folder: str
    dept: str
    task: str
    note: str = ""
    check: str = ""
    exclude: str = ""


CSV_HEADER = ["담당자", "폴더명", "원래부서", "원래업무", "비고", "확인필요", "제외"]
_CSV_FIELDS = ["person", "folder", "dept", "task", "note", "check", "exclude"]


def _safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "", text).strip()


def _task_phrase(task: str) -> str:
    text = task.strip().lstrip("∘-·• ").strip()
    first = re.split(r"[∘\-·,(/]", text)[0]
    return _nospace(first)[:10]


def _label(d: Duty) -> str:
    return _nospace(d.team) or _task_phrase(d.task)


def _add_check(row: RosterRow, text: str) -> None:
    row.check = f"{row.check}, {text}" if row.check else text


def build_roster(duties: list[Duty]) -> list[RosterRow]:
    by_person: dict[str, list[Duty]] = {}
    for d in duties:
        by_person.setdefault(d.person, []).append(d)

    rows: list[RosterRow] = []
    seen_dept: set[str] = set()
    for person, ds in by_person.items():
        first = ds[0]
        row = RosterRow(person=person, folder="", dept=first.dept, task=first.task)
        if first.dept not in seen_dept:
            row.folder = first.dept
            seen_dept.add(first.dept)
        else:
            label = _label(first)
            row.folder = f"{first.dept}-{label}" if label else first.dept
            if not _nospace(first.team):
                _add_check(row, "계 없음")
        others = []
        for d in ds[1:]:
            lab = _label(d)
            if d.dept != first.dept:
                lab = f"{d.dept} {lab}".strip()
            if lab and lab not in others:
                others.append(lab)
        row.note = "; ".join(others)
        row.folder = _safe_name(row.folder)
        if any(w in first.dept or w in first.team for w in config.ADMIN_WORDS):
            row.exclude = "Y"
        rows.append(row)

    counts: dict[str, int] = {}
    for row in rows:
        n = counts.get(row.folder, 0) + 1
        counts[row.folder] = n
        if n > 1:
            row.folder = f"{row.folder}-{n}"
            _add_check(row, "폴더명 중복")
    return rows


def write_roster(rows: list[RosterRow], path: Path) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for r in rows:
            w.writerow([getattr(r, k) for k in _CSV_FIELDS])


def read_roster(path: Path) -> list[RosterRow]:
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader, [])]
    index = {CSV_HEADER.index(h): i for i, h in enumerate(header) if h in CSV_HEADER}
    rows = []
    for line in reader:
        values = {}
        for ci, fname in enumerate(_CSV_FIELDS):
            i = index.get(ci)
            values[fname] = line[i].strip() if i is not None and i < len(line) else ""
        if not values["person"]:
            continue
        rows.append(RosterRow(**values))
    return rows


def is_admin(row: RosterRow) -> bool:
    """행정실 등 받지 않는 사람(작업 문서: 행정실 업무는 제외)."""
    return any(w in row.dept or w in row.folder for w in config.ADMIN_WORDS)


def chosen(rows: list[RosterRow]) -> list[RosterRow]:
    """받을 사람(제외 칸이 Y가 아닌 줄)."""
    return [r for r in rows if r.exclude.strip().upper() != "Y"]


def validate_roster(rows: list[RosterRow]) -> list[str]:
    """'이대로 진행' 전에 고쳐야 할 점. 빈 목록이면 진행해도 된다."""
    people = chosen(rows)
    if not people:
        return ["받을 사람을 한 명 이상 체크해 주십시오."]
    problems = []
    empty = sum(1 for r in people if not r.folder.strip())
    if empty:
        problems.append(f"폴더명이 빈 사람이 {empty}명 있습니다.")
    seen: dict[str, int] = {}
    for r in people:
        name = r.folder.strip()
        if name:
            seen[name] = seen.get(name, 0) + 1
    for name, n in seen.items():
        if n > 1:
            problems.append(f"폴더명이 겹칩니다: {name}")
    for r in people:
        if r.folder.strip() and _safe_name(r.folder) != r.folder.strip():
            problems.append(f"폴더명에 쓸 수 없는 글자(\\ / : * ? \" < > |)가 있습니다: {r.folder.strip()}")
    return problems


def write_duties(duties: list[Duty], path: Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(
        json.dumps([asdict(d) for d in duties], ensure_ascii=False, indent=1), encoding="utf-8"
    )


def _bunjang_candidates(folder: Path) -> list[Path]:
    """이름에 '분장'이 든 hwpx·xlsx. 없으면 폴더의 hwpx·xlsx 전부."""
    files = sorted(
        p for p in Path(folder).iterdir()
        if p.is_file() and p.suffix.lower() in (".hwpx", ".xlsx") and not p.name.startswith("~$")
    )
    return [p for p in files if "분장" in p.name] or files


def find_bunjang_file(folder: Path) -> Path | None:
    return (_bunjang_candidates(folder) or [None])[0]


# ── 학년도 ──────────────────────────────────────────────────────────────

_YEAR_WORD = re.compile(r"(20\d\d)\s*(?:학년도|년도)")
_YEAR_BARE = re.compile(r"(?<![\d./-])(20\d\d)(?![\d./년월-])")   # 2026.02.20 같은 날짜는 빼고
_YEAR_TEXT = re.compile(r"(20\d\d)\s*학년도")


def years_in_name(name: str) -> list[int]:
    """파일 이름의 학년도. '2026학년도'·'2025년도'가 없으면 날짜가 아닌 낱 연도('2026 업무분장')를 본다."""
    stem = Path(name).stem
    found = _YEAR_WORD.findall(stem) or _YEAR_BARE.findall(stem)
    return sorted({int(y) for y in found})


def _texts(path: Path) -> list[str]:
    """분장표 안의 글자: hwpx는 문단마다, xlsx는 칸마다 + 시트 이름."""
    if path.suffix.lower() == ".hwpx":
        out = []
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if re.match(r"Contents/section\d+\.xml$", n):
                    for p in ET.fromstring(z.read(n)).iter(HP + "p"):
                        out.append("".join(t.text or "" for t in p.findall(f"{HP}run/{HP}t")))
        return out
    out = [cell for table in _read_xlsx(path) for row in table for cell in row]
    with zipfile.ZipFile(path) as z:
        if "xl/workbook.xml" in z.namelist():
            out += [s.get("name", "") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(SS + "sheet")]
    return out


def school_years_in(folder: Path) -> list[int]:
    """폴더의 업무분장표에 적힌 학년도들. 파일 이름에 있으면 이름을, 없으면 안의 '20xx학년도'를 쓴다."""
    years: set[int] = set()
    for path in _bunjang_candidates(folder):
        named = years_in_name(path.name)
        if named:
            years.update(named)
            continue
        try:
            years.update(int(y) for text in _texts(path) for y in _YEAR_TEXT.findall(text))
        except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError):
            continue
    return sorted(years)


@dataclass
class RosterStatus:
    kind: Literal["existing", "created", "blank"]
    rows: int
    path: Path
    reason: str = ""


def prepare_roster(work_dir: Path) -> RosterStatus:
    work_dir = Path(work_dir)
    path = work_dir / config.ROSTER_FILE
    if path.exists():
        return RosterStatus("existing", len(read_roster(path)), path)

    def blank(reason: str) -> RosterStatus:
        write_roster([], path)
        return RosterStatus("blank", 0, path, reason)

    src = find_bunjang_file(work_dir)
    if src is None:
        old = [p for p in work_dir.iterdir() if p.is_file() and p.suffix.lower() in (".hwp", ".pdf")]
        if old:
            return blank("업무분장표가 hwp(구형)·pdf입니다. 한글에서 hwpx로 다시 저장해 폴더에 넣어 주십시오.")
        return blank("폴더에서 업무분장표(hwpx·xlsx)를 찾지 못했습니다.")
    try:
        tables = read_tables(src)
    except (UnsupportedFile, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError):
        return blank(f"{src.name}을(를) 읽지 못했습니다. hwpx나 xlsx로 다시 저장해 주십시오.")
    duties = extract_duties(tables)
    if not duties:
        return blank(f"{src.name}에서 담당자·업무 열이 있는 표를 찾지 못했습니다.")
    rows = build_roster(duties)
    write_roster(rows, path)
    write_duties(duties, work_dir / config.WORK_DIR / config.DUTIES_FILE)
    return RosterStatus("created", len(rows), path)
