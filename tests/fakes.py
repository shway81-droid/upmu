"""테스트용 가짜 자료. 이름은 모두 ○○ 표기만 쓴다."""
import itertools
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from upmu.browser import FrameGone
from upmu.edufine import SelectInfo
from upmu.files import SaveMessage
from upmu.savewin import SaveOutcome

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HS = "http://www.hancom.co.kr/hwpml/2011/section"


def _hwpx_paragraphs(text: str) -> str:
    return "".join(
        f"<hp:p><hp:run><hp:t>{escape(line)}</hp:t></hp:run></hp:p>" for line in text.split("\n")
    )


def make_hwpx(path: Path, tables: list[list[tuple[int, int, int, int, str]]], title: str = "업무분장표") -> Path:
    """표마다 칸 목록 (row, col, rowspan, colspan, text). text 안의 줄바꿈은 문단 나눔. title은 표 위 제목 문단."""
    body = [f"<hp:p><hp:run><hp:t>{escape(title)}</hp:t></hp:run></hp:p>"]
    for cells in tables:
        rows = max(r + rs for r, _, rs, _, _ in cells)
        cols = max(c + cs for _, c, _, cs, _ in cells)
        trs = []
        for r in range(rows):
            tcs = []
            for (cr, cc, rs, cs, text) in sorted(cells, key=lambda x: (x[0], x[1])):
                if cr != r:
                    continue
                tcs.append(
                    "<hp:tc>"
                    f"<hp:subList>{_hwpx_paragraphs(text)}</hp:subList>"
                    f'<hp:cellAddr colAddr="{cc}" rowAddr="{cr}"/>'
                    f'<hp:cellSpan colSpan="{cs}" rowSpan="{rs}"/>'
                    "</hp:tc>"
                )
            trs.append("<hp:tr>" + "".join(tcs) + "</hp:tr>")
        body.append(
            f'<hp:p><hp:run><hp:tbl rowCnt="{rows}" colCnt="{cols}">' + "".join(trs) + "</hp:tbl></hp:run></hp:p>"
        )
    xml = f'<?xml version="1.0" encoding="UTF-8"?><hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">' + "".join(body) + "</hs:sec>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", xml)
    return path


def make_xlsx(path: Path, cells: dict[str, str], merges: list[str], inline: frozenset | set = frozenset()) -> Path:
    """칸 주소("A1") → 글자. inline에 든 칸은 inlineStr, 나머지는 공유 문자열로 쓴다."""
    shared: list[str] = []
    rows: dict[int, list[str]] = {}
    for ref, text in cells.items():
        r = int(re.sub(r"[A-Z]+", "", ref))
        if ref in inline:
            xml = f'<c r="{ref}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
        else:
            shared.append(text)
            xml = f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>'
        rows.setdefault(r, []).append(xml)
    sheet_rows = "".join(f'<row r="{r}">' + "".join(rows[r]) + "</row>" for r in sorted(rows))
    merge_xml = ""
    if merges:
        merge_xml = f'<mergeCells count="{len(merges)}">' + "".join(f'<mergeCell ref="{m}"/>' for m in merges) + "</mergeCells>"
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    sheet = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}"><sheetData>{sheet_rows}</sheetData>{merge_xml}</worksheet>'
    sst = (
        f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{ns}" count="{len(shared)}" uniqueCount="{len(shared)}">'
        + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared)
        + "</sst>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/sharedStrings.xml", sst)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


# ── 내려받기 순서 시험용 가짜 ─────────────────────────────────────────────

class FakeLedger:
    """docs: {(담당자, "YYYY-MM"): 문서 수}. fail_on: {("query"|"select_all", 몇 번째 호출)} 에서 FrameGone."""

    def __init__(self, docs: dict, page_size: int = 50, checked: dict | None = None,
                 non_electronic: dict | None = None, fail_on: set | None = None,
                 after_save: dict | None = None):
        self.docs = docs
        self.after_save = after_save or {}  # PC저장 때 열람제한으로 체크가 풀리고 남는 수
        self.page_size = page_size
        self.checked = checked or {}
        self.non_electronic = non_electronic or {}
        self.fail_on = set(fail_on or ())
        self.calls: list[tuple] = []
        self.counts = {"query": 0, "select_all": 0}
        self.current = None
        self.page = 1
        self.last = SelectInfo(0, 0, 0)

    def _maybe_fail(self, name: str) -> None:
        self.counts[name] += 1
        if (name, self.counts[name]) in self.fail_on:
            raise FrameGone("가짜 로그아웃")

    def query(self, person: str, start: date, end: date) -> int:
        self._maybe_fail("query")
        self.current = (person, f"{start.year:04d}-{start.month:02d}")
        self.page = 1
        self.calls.append(("query", person, self.current[1]))
        return self.docs.get(self.current, 0)

    def go_page(self, page: int) -> None:
        self.page = page
        self.calls.append(("go_page", page))

    def select_all(self) -> SelectInfo:
        self._maybe_fail("select_all")
        total = self.docs.get(self.current, 0)
        rows = max(0, min(self.page_size, total - (self.page - 1) * self.page_size))
        checked = self.checked.get(self.current, rows)
        self.last = SelectInfo(rows, checked, self.non_electronic.get(self.current, 0))
        self.calls.append(("select_all", self.page))
        return self.last

    def click_pc_save(self) -> SelectInfo:
        """after_save 값: 남는 체크 수, 또는 (남는 체크 수, 그중 비전자 수)."""
        self.calls.append(("pc_save",))
        if self.current in self.after_save:
            v = self.after_save[self.current]
            left, ne = v if isinstance(v, tuple) else (v, min(self.last.non_electronic, v))
            self.last = SelectInfo(self.last.rows, left, ne)
        return self.last


_FILE_NUMBERS = itertools.count(1)


class FakeSaver:
    """호출마다 inbox에 본문 파일(체크 수 − 비전자 수 만큼)을 만든다.

    plan: {몇 번째 호출: "wrong"|"cancel"|"no_window"|"timeout"|("short", 본문 수)}
    """

    def __init__(self, ledger: FakeLedger, inbox: Path, other: Path, plan: dict | None = None):
        self.ledger, self.inbox, self.other = ledger, inbox, other
        self.plan = plan or {}
        self.calls: list[bool] = []
        self._n = _FILE_NUMBERS  # 실행을 여러 번 해도 파일 이름이 겹치지 않게 모든 가짜가 함께 쓴다

    def __call__(self, first_in_run, notify, stop):
        from upmu.savewin import SaveTimeout, SaveWindowNotOpened
        self.calls.append(first_in_run)
        action = self.plan.get(len(self.calls))
        if action == "cancel":
            return SaveOutcome(SaveMessage([], False, True, []), 0.1)
        if action == "no_window":
            raise SaveWindowNotOpened()
        if action == "timeout":
            raise SaveTimeout()
        body = self.ledger.last.checked - self.ledger.last.non_electronic
        if isinstance(action, tuple) and action[0] == "short":
            body = action[1]
        folder = self.other if action == "wrong" else self.inbox
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for _ in range(body):
            n = next(self._n)
            p = folder / f"(○○초등학교-{n} (본문)) 제목{n}.pdf"
            p.write_text("x", encoding="utf-8")
            paths.append(p)
        return SaveOutcome(SaveMessage(paths, True, False, []), 0.1)


class FakeUi:
    def __init__(self, answers: list[bool] | None = None, on_step=None):
        self.answers = list(answers or [])
        self.on_step = on_step
        self.log: list[tuple] = []

    def status(self, text):
        self.log.append(("status", text))

    def step(self, index, total, person, month_label):
        self.log.append(("step", person, month_label))
        if self.on_step:
            self.on_step(index, person, month_label)

    def notify(self, text):
        self.log.append(("notify", text))

    def wait_user(self, text):
        self.log.append(("wait_user", text))
        return self.answers.pop(0) if self.answers else True


# ── 2단계(길잡이)용 가짜 공문 폴더 ─────────────────────────────────────────

from dataclasses import dataclass, field  # noqa: E402

FAKE_SCHOOL = "○○초등학교"


@dataclass
class FakeDoc:
    folder: str
    month_dir: str
    num: int
    title: str
    date: str | None          # "2025-03-14" 또는 None(결재일 줄 없음)
    attachments: list[str] = field(default_factory=list)
    body: str = ""


def fake_pdf_text(doc: FakeDoc) -> str:
    """extract.py가 수신·제목·본문·결재일을 뽑을 수 있는 모양의 글자."""
    lines = ["수신", "내부결재", "제목", doc.title, f"1. {doc.body or '관련 내용을 안내합니다.'}",
             "붙임 1부. 끝."]
    if doc.date:
        y, m, d = (int(x) for x in doc.date.split("-"))
        lines.append(f"{y}. {m}. {d}.")
    lines.append("협조자")
    return "\n".join(lines)


def make_guide_root(root: Path, docs: list[FakeDoc]) -> Path:
    """<root>/<폴더>/<월>/(○○초등학교-<번호> (본문)) <제목>.pdf — 내용은 가짜 글자(UTF-8)."""
    for doc in docs:
        d = Path(root) / doc.folder / doc.month_dir
        d.mkdir(parents=True, exist_ok=True)
        (d / f"({FAKE_SCHOOL}-{doc.num} (본문)) {doc.title}.pdf").write_text(fake_pdf_text(doc), encoding="utf-8")
        for name in doc.attachments:
            (d / f"({FAKE_SCHOOL}-{doc.num} (첨부)) {name}").write_text("x", encoding="utf-8")
    return Path(root)


def fake_read_pdf(path) -> tuple[str, int]:
    return Path(path).read_text(encoding="utf-8"), 1