"""문서등록대장 조작: 조회 → 페이지 이동 → 전체선택 → PC저장 누르기.

조회와 페이지 이동은 frame을 새로 읽는다(실측). 그래서 누르기 전에 표시를 남기고,
표시가 사라진 새 화면이 다 읽힐 때까지 기다린다.
"""
import json
import math
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable

from upmu import config
from upmu.browser import FrameGone, FrameHandle

_COUNTS = re.compile(r"총\s*([\d,]+)\s*건\s*/\s*조회\s*([\d,]+)\s*건")


@dataclass
class SelectInfo:
    rows: int
    checked: int
    non_electronic: int


class LedgerAlert(Exception):
    """에듀파인 화면이 알림창을 띄웠다(조회 조건 오류 등)."""


def parse_counts(text: str) -> tuple[int, int] | None:
    m = _COUNTS.search(text or "")
    if not m:
        return None
    return int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))


def is_no_selection_alert(text: str) -> bool:
    """PC저장 때 체크가 모두 풀렸다는 알림만 참. '선택'이 들어간 다른 알림(건수 제한 등)은 거짓."""
    want = "".join(config.SAVE_TEXT["no_selection"].split())
    return want in "".join(text.split())


def pages_for(total: int, size: int = config.PAGE_SIZE) -> int:
    return math.ceil(total / size) if total > 0 else 0


_MARK = "__upmuMark"


class Ledger:
    def __init__(self, get_frame: Callable[[], FrameHandle], reload_timeout: float = 60):
        self._get_frame = get_frame
        self._fr: FrameHandle | None = None
        self._reload_timeout = reload_timeout

    # ── frame 다루기 ──────────────────────────────────────────────────

    def _frame(self) -> FrameHandle:
        if self._fr is None:
            self._fr = self._get_frame()
        return self._fr

    def _drop(self) -> None:
        if self._fr is not None:
            self._fr.close()
        self._fr = None

    def _run(self, fn):
        try:
            return fn(self._frame())
        except FrameGone:
            self._drop()
            raise

    def _new_alerts(self, fr: FrameHandle, before: int) -> list[str]:
        return [msg for kind, msg in fr.dialogs[before:] if kind == "alert"]

    def _act_and_reload(self, act: Callable[[FrameHandle], None]) -> FrameHandle:
        """표시를 남기고 act를 한 뒤, 표시 없는 새 화면이 다 읽힐 때까지 기다린다."""
        fr = self._frame()
        fr.evaluate(f"window.{_MARK} = 1")
        before = len(fr.dialogs)
        try:
            act(fr)
        except FrameGone:
            pass  # 누르는 사이 frame이 바뀌면 연결이 끊길 수 있다
        else:
            alerts = self._new_alerts(fr, before)
            if alerts:
                raise LedgerAlert(alerts[0])
        self._drop()
        deadline = time.monotonic() + self._reload_timeout
        while time.monotonic() < deadline:
            try:
                fr = self._get_frame()
            except FrameGone:
                time.sleep(0.3)
                continue
            try:
                state = fr.evaluate(f"[window.{_MARK} === 1, document.readyState]")
                if not state[0] and state[1] == "complete" and parse_counts(fr.text()) is not None:
                    self._fr = fr
                    return fr
            except FrameGone:
                pass
            fr.close()
            time.sleep(0.3)
        raise FrameGone("조회 뒤 문서등록대장 화면이 다시 열리지 않았습니다.")

    # ── 조회 ──────────────────────────────────────────────────────────

    def query(self, person: str, start: date, end: date) -> int:
        L = config.LEDGER
        values = {
            "drafter": person, "drafter_id": "",
            "date_from_detail": start.strftime("%Y%m%d"), "date_to_detail": end.strftime("%Y%m%d"),
        }
        sets = "".join(
            f"s({json.dumps(L[k])}, {json.dumps(v)});" for k, v in values.items()
        )
        script = f"""(() => {{
            {L["detail_open_js"]};
            const s = (sel, v) => {{ const e = document.querySelector(sel); if (!e) throw new Error('없음 ' + sel);
                e.value = v; e.dispatchEvent(new Event('change', {{bubbles: true}})); }};
            {sets}
            document.querySelector({json.dumps(L["drafter_exact"])}).checked = true;
            document.querySelector({json.dumps(L["sanction_type"])}).checked = true;
            document.querySelector({json.dumps(L["page_unit"])}).value = {json.dumps(str(config.PAGE_SIZE))};
            return 1; }})()"""

        def act(fr: FrameHandle) -> None:
            fr.evaluate(script)
            fr.click(L["search_button"])

        fr = self._act_and_reload(act)
        counts = parse_counts(fr.text())
        if counts is None:
            raise FrameGone("건수 글자를 찾지 못했습니다.")
        return counts[0]

    def current_page(self) -> int:
        v = self._run(lambda fr: fr.evaluate(
            f"(document.querySelector({json.dumps(config.LEDGER['page_current'])}) || {{innerText: '1'}}).innerText"))
        return int((v or "1").strip() or 1)  # 한 쪽뿐이면 표시가 없을 수 있다

    def go_page(self, page: int) -> None:
        if self.current_page() == page:
            return
        self._act_and_reload(lambda fr: fr.evaluate(f"{config.LEDGER['page_js']}({int(page)}); 1"))
        if self.current_page() != page:
            raise FrameGone(f"{page}쪽으로 넘어가지 못했습니다.")

    # ── 선택과 저장 ────────────────────────────────────────────────────

    _COUNT_JS = """(() => {
        const rows = [...document.querySelectorAll(%(row)s)];
        const checked = rows.filter(x => x.checked);
        const ne = checked.filter(x => { const tr = x.closest('tr'); return tr && tr.querySelector(%(ne)s); });
        return [rows.length, checked.length, ne.length]; })()"""

    def _count(self, fr: FrameHandle) -> SelectInfo:
        L = config.LEDGER
        rows, checked, ne = fr.evaluate(self._COUNT_JS % {"row": json.dumps(L["row_check"]),
                                                          "ne": json.dumps(L["non_electronic"])})
        return SelectInfo(rows, checked, ne)

    def select_all(self) -> SelectInfo:
        L = config.LEDGER

        def act(fr: FrameHandle) -> SelectInfo:
            fr.evaluate(f"""(() => {{ document.querySelectorAll({json.dumps(L["row_check"])}).forEach(x => x.checked = false);
                const a = document.querySelector({json.dumps(L["check_all"])}); if (a) a.checked = false; return 1; }})()""")
            fr.click(L["check_all"])
            return self._count(fr)

        return self._run(act)

    def click_pc_save(self) -> SelectInfo:
        """PC저장을 누르고, 화면이 열람제한 문서 체크를 푼 뒤 남은 체크를 다시 센다(체크 0이면 저장 창이 안 뜬다).
        실측: 풀리는 문서가 비전자 문서인 경우가 있어 비전자 수도 다시 센다."""
        def act(fr: FrameHandle) -> SelectInfo:
            before = len(fr.dialogs)
            fr.mouse_click(config.LEDGER["pc_save"])  # 외부 앱 열기는 '사람의 클릭'이어야 한다(실측)
            alerts = self._new_alerts(fr, before)
            if any(is_no_selection_alert(a) for a in alerts):
                return SelectInfo(0, 0, 0)
            if alerts:
                raise LedgerAlert(alerts[0])
            return self._count(fr)

        return self._run(act)
