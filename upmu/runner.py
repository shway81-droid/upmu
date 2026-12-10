"""담당자 → 월 → 페이지(50건) 순서로 내려받고, 멈춘 곳부터 이어 받는다."""
import math
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Protocol

from upmu import config
from upmu.browser import FrameGone
from upmu.bunjang import RosterRow
from upmu.edufine import SelectInfo
from upmu.files import count_saved, move_into, saved_elsewhere, set_aside_leftovers, write_report
from upmu.savewin import SaveOutcome, SaveTimeout, SaveWindowNotOpened
from upmu.state import (
    BatchRecord, Progress, YearMonth, month_bounds, month_folder, school_months,
)

TEXT_RELOGIN = "에듀파인 화면이 닫혔거나 로그아웃되었습니다. 다시 로그인해 문서등록대장을 연 뒤 '계속'을 눌러 주십시오."
TEXT_CANCELLED = "저장이 취소되었습니다. 다시 시도하려면 '계속'을 눌러 주십시오."
TEXT_MOVE_FAILED = ("받은 파일을 작업 폴더로 옮기지 못해 멈췄습니다({err}). 프로그램을 다시 실행하면 끝난 달은 "
                    "건너뛰고 이 달부터 이어서 받습니다.")
TEXT_ELSEWHERE = ("저장 창이 '{path}'에 저장했습니다. 받은 파일은 작업 폴더로 복사해 두었고, 그 폴더의 파일은 "
                  "그대로 둡니다. 다음 저장 때 폴더를 고르는 창이 뜨면 작업 폴더 안의 '_받는중'을 골라 주십시오.")
TEXT_NO_WINDOW = "저장 창이 뜨지 않았습니다. 크롬에서 'WXSClient 열기' 확인 창이 떠 있으면 허용한 뒤 '계속'을 눌러 주십시오."
TEXT_TIMEOUT = "저장이 오래 끝나지 않았습니다. 저장 창을 확인하고 다시 시도하려면 '계속'을 눌러 주십시오."
TEXT_LEFTOVER = "지난번에 옮기지 못한 파일을 '{path}'로 옮겨 두었습니다."
TEXT_STALE_WINDOW = ("저장 창(파일저장)이 이미 열려 있어 앞으로 꺼내 두었습니다. 그 창을 닫은 뒤 '계속'을 눌러 주십시오. "
                     "(지난번 저장이 덜 끝났을 수 있습니다.)")
TEXT_REPORT_LOCKED = "보고서 파일이 열려 있어 새로 쓰지 못했습니다({path}). 엑셀을 닫고 다시 실행하면 새로 씁니다."


class Ui(Protocol):
    def status(self, text: str) -> None: ...
    def step(self, index: int, total: int, person: str, month_label: str) -> None: ...
    def notify(self, text: str) -> None: ...
    def wait_user(self, text: str) -> bool: ...


@dataclass
class RunSummary:
    batches: int
    skipped_months: int
    stopped: bool
    reason: str


class _Stop(Exception):
    pass


SaveFn = Callable[[bool, Callable[[str], None], threading.Event], SaveOutcome]


class Downloader:
    def __init__(self, work_dir: Path, roster: list[RosterRow], ledger, save: SaveFn, ui: Ui,
                 school_year: int, today: date):
        self.work_dir = Path(work_dir)
        self.roster = roster
        self.ledger = ledger
        self.save = save
        # 저장 창(WXSClient) 쪽 연결. 앱이 savewin의 함수를 넣는다. 시험에서는 아무 일도 하지 않는다
        self.set_folder: Callable[[Path], bool] = lambda folder: False   # 기억 폴더를 바꾼다
        self.get_folder: Callable[[], str | None] = lambda: None         # 지금 기억 폴더(끝나면 되돌림)
        self.save_busy: Callable[[], bool] = lambda: False               # 저장 창이 이미 떠 있는가
        self.show_save_window: Callable[[], object] = lambda: None       # 남은 저장 창을 앞으로 꺼낸다
        self.ui = ui
        self.school_year = school_year
        self.today = today
        self.inbox = self.work_dir / config.INBOX_DIR
        self.meta_dir = self.work_dir / config.WORK_DIR
        self.progress = Progress(self.meta_dir / config.PROGRESS_FILE)
        self._first = True
        self._batches = 0
        self._told_elsewhere = False

    # ── 바깥 순서 ──────────────────────────────────────────────────────

    def run(self, stop: threading.Event, pause: threading.Event) -> RunSummary:
        self._first = True
        self._batches = 0
        self._told_elsewhere = False
        self._ask_next = False         # 미리 정한 폴더가 먹히지 않았으면 다음 저장은 사용자에게 고르게 한다
        self._preset_used = False
        self._open_done: set = set()   # 이번 실행에서 받은, 아직 끝나지 않은 달의 묶음
        self._open = False
        original_folder = self.get_folder()
        skipped = 0
        stopped, reason = False, ""
        try:
            self.inbox.mkdir(parents=True, exist_ok=True)
            left = set_aside_leftovers(self.inbox, self.meta_dir, datetime.now())
            if left is not None:
                self.ui.notify(TEXT_LEFTOVER.format(path=left))
            people = [r for r in self.roster if r.exclude.strip().upper() != "Y"]
            months = school_months(self.school_year, self.today)
            jobs = [(r, ym) for r in people for ym in months]
            for index, (row, ym) in enumerate(jobs, 1):
                self._check(stop, pause)
                if self.progress.month_done(row.person, ym.key):
                    skipped += 1
                    continue
                self.ui.step(index, len(jobs), row.person, month_folder(ym, self.school_year))
                while True:
                    try:
                        self._month(row, ym, stop, pause)
                        break
                    except FrameGone:
                        if not self.ui.wait_user(TEXT_RELOGIN):
                            raise _Stop("다시 로그인하지 않아 멈췄습니다.")
        except _Stop as e:
            stopped, reason = True, str(e)
        finally:
            if self._preset_used and original_folder:
                self.set_folder(Path(original_folder))  # 선생님이 평소 쓰던 저장 폴더로 되돌린다
            report = self.meta_dir / config.REPORT_FILE
            try:
                write_report(self.progress.records(), report)
            except OSError:
                self.ui.notify(TEXT_REPORT_LOCKED.format(path=report))
        return RunSummary(self._batches, skipped, stopped, reason)

    @staticmethod
    def _check(stop: threading.Event, pause: threading.Event) -> None:
        if stop.is_set():
            raise _Stop("멈춤을 눌러 멈췄습니다.")
        if pause.is_set():
            raise _Stop("잠시 멈춤을 눌러 멈췄습니다. 다시 시작하면 이어서 받습니다.")

    # ── 한 사람의 한 달 ────────────────────────────────────────────────

    def _month(self, row: RosterRow, ym: YearMonth, stop, pause) -> None:
        start, end = month_bounds(ym)
        # 오늘이 그 달 안이면 아직 문서가 더 생긴다: 끝났다고 적지 않고, 다음 실행에서 그 달을 처음부터 다시 받는다
        self._open = end >= self.today
        started = any(k[:2] == (row.person, ym.key) for k in self._open_done)
        if not started and (self._open or self.progress.has_open(row.person, ym.key)):
            self.progress.drop_month(row.person, ym.key)
        total = self.ledger.query(row.person, start, end)
        if total == 0:
            self._record(row, ym, 0, 0, 0, 0, 0, 0, "empty")
            if not self._open:
                self.progress.finish_month(row.person, ym.key)
            return
        pages = math.ceil(total / config.PAGE_SIZE)
        dest = self.work_dir / row.folder / month_folder(ym, self.school_year)
        for page in range(1, pages + 1):
            if self.progress.batch_done(row.person, ym.key, page) or (row.person, ym.key, page) in self._open_done:
                continue
            self.ui.status(f"{row.person} {month_folder(ym, self.school_year)} — {page}/{pages}쪽 받는 중")
            self._batch(row, ym, page, total, dest, stop)
            if self._open:
                self._open_done.add((row.person, ym.key, page))
            if page < pages:
                self._check(stop, pause)
        if not self._open:
            self.progress.finish_month(row.person, ym.key)

    # ── 한 묶음(한 페이지, 최대 50건) ──────────────────────────────────

    def _batch(self, row: RosterRow, ym: YearMonth, page: int, total: int, dest: Path, stop) -> None:
        while True:
            self.ledger.go_page(page)
            info = self.ledger.select_all()
            if info.checked == 0:
                self._record(row, ym, page, total, 0, info.non_electronic, 0, 0, "skipped",
                             "체크할 문서가 없었습니다")
                return
            # 지난 저장 창이 남아 있으면 새 저장 결과와 섞인다: 닫아 달라고 한 뒤 시작한다
            while self.save_busy():
                self.show_save_window()  # 다른 창 뒤에 가려 있으면 찾기 어렵다
                if not self.ui.wait_user(TEXT_STALE_WINDOW):
                    raise _Stop("저장 창이 열려 있어 멈췄습니다.")
            # 저장 창이 _받는중을 골라 둔 채 뜨도록 PC저장을 누르기 전에 기억 폴더를 바꿔 둔다
            preset = self.set_folder(self.inbox) and not self._ask_next
            self._preset_used = self._preset_used or preset
            # PC저장을 누르면 화면이 열람제한·비전자 문서의 체크를 푼다. 남은 체크로 다시 센다.
            after = self.ledger.click_pc_save()
            restricted = info.checked - after.checked
            note_restricted = f"PC저장에서 빠진 문서 {restricted}건(열람제한·비전자)" if restricted > 0 else ""
            if after.checked == 0:
                self._record(row, ym, page, total, 0, 0, 0, 0, "skipped",
                             f"모두 열람제한 문서라 저장하지 못했습니다({info.checked}건)")
                return
            info = SelectInfo(info.rows, after.checked, after.non_electronic)
            try:
                out = self.save((self._first and not preset) or self._ask_next, self.ui.notify, stop)
            except SaveWindowNotOpened:
                if self.ui.wait_user(TEXT_NO_WINDOW):
                    continue
                raise _Stop("저장 창이 뜨지 않아 멈췄습니다.")
            except SaveTimeout:
                if self.ui.wait_user(TEXT_TIMEOUT):
                    continue
                raise _Stop("저장이 끝나지 않아 멈췄습니다.")
            msg = out.message
            if msg.cancelled:
                if self.ui.wait_user(TEXT_CANCELLED):
                    continue
                raise _Stop("저장이 취소되어 멈췄습니다.")
            self._first = False
            other = saved_elsewhere(msg.paths, self.inbox)
            # 미리 정한 폴더가 먹히지 않았으면 다음 저장 때 폴더를 고르게 한다. 맞게 들어오면 다시 묻지 않는다
            self._ask_next = other is not None
            if other is not None and not self._told_elsewhere:
                self._told_elsewhere = True
                self.ui.notify(TEXT_ELSEWHERE.format(path=other))
            try:
                moved = move_into(msg.paths, dest, self.inbox)
            except OSError as e:
                raise _Stop(TEXT_MOVE_FAILED.format(err=e.strerror or type(e).__name__))
            body, files = count_saved(moved)
            self._record(row, ym, page, total, info.checked, info.non_electronic, body, files, "done",
                         "; ".join(x for x in [note_restricted, *msg.notices] if x))
            self._batches += 1
            return

    def _record(self, row, ym, page, listed, checked, non_electronic, body, files, status, note=""):
        self.progress.record(BatchRecord(
            person=row.person, ym=ym.key, page=page, listed=listed, checked=checked,
            non_electronic=non_electronic, body_saved=body, files_saved=files, status=status,
            note=note, at=datetime.now().isoformat(timespec="seconds"), open=self._open,
        ))
