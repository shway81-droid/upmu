"""단계 안내 창. 사용자는 작업 폴더 고르기·담당자 체크·로그인만 한다(저장 폴더는 프로그램이 정한다)."""
import csv
import os
import queue
import threading
import tkinter as tk
import tkinter.font as tkfont
from datetime import date
from pathlib import Path
from tkinter import filedialog, ttk

from upmu import __version__, browser, config
from upmu.bunjang import (
    RosterRow, chosen, is_admin, prepare_roster, read_roster, school_years_in, validate_roster, write_roster,
)
from upmu.guide.pipeline import GuideResult, build_guide, guide_summary, has_downloads
from upmu.state import default_school_year, year_choices

FONT = ("맑은 고딕", 10)
FONT_BOLD = ("맑은 고딕", 10, "bold")

CHROME_CLOSING = "업무파악용 크롬을 닫고 로그인 기록을 지우는 중"
CHROME_NOT_CLOSED = ("업무파악용 크롬 창을 닫지 못했습니다. 그 창을 직접 닫아 주십시오"
                     "(열어 두면 같은 PC의 다른 프로그램이 로그인된 화면을 읽을 수 있습니다).")

STEPS = ["1. 업무분장표 읽기", "2. 담당자 확인", "3. 에듀파인 로그인", "4. 공문 내려받기", "5. 업무 길잡이 만들기"]


class UiBridge:
    """작업 스레드 → 창. 창은 queue를 읽어 화면을 바꾼다."""

    def __init__(self, stop: threading.Event | None = None):
        self.queue: queue.Queue = queue.Queue()
        self._stop = stop or threading.Event()
        self._answered = threading.Event()
        self._answer = False

    def status(self, text: str) -> None:
        self.queue.put(("status", text))

    def step(self, index: int, total: int, person: str, month_label: str) -> None:
        self.queue.put(("step", (index, total, person, month_label)))

    def notify(self, text: str) -> None:
        self.queue.put(("notify", text))

    def wait_user(self, text: str) -> bool:
        self._answered.clear()
        self.queue.put(("ask", text))
        while not self._answered.wait(0.2):
            if self._stop.is_set():  # 창을 닫는 중이면 묻지 않고 그만둔다
                return False
        return self._answer

    def answer(self, ok: bool) -> None:
        self._answer = ok
        self._answered.set()


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.stop = threading.Event()
        self.bridge = UiBridge(self.stop)
        self.pause = threading.Event()
        self.work_dir: Path | None = None
        self.worker: threading.Thread | None = None
        self.asking = False
        self.people = 0
        self.rows: list[RosterRow] = []
        self._editor: tk.Entry | None = None
        self.guiding = False
        self.download_line = ""
        self.chrome_note = ""   # 전용 크롬을 못 닫았을 때 알릴 글

        root.title(config.app_title(__version__))
        if config.ICON.exists():
            try:
                root.iconbitmap(default=str(config.ICON))   # 이 창과 뒤에 여는 창 모두
            except tk.TclError:
                pass
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        pad = {"padx": 12, "pady": 4}

        top = tk.Frame(root)
        top.pack(fill="x", **pad)
        tk.Label(top, text="작업 폴더", font=FONT).grid(row=0, column=0, sticky="w")
        self.folder_label = tk.Label(top, text="(아직 고르지 않음)", font=FONT, fg="#555", width=36, anchor="w")
        self.folder_label.grid(row=0, column=1, sticky="w", padx=6)
        self.btn_folder = tk.Button(top, text="폴더 고르기", font=FONT, command=self.choose_folder)
        self.btn_folder.grid(row=0, column=2)
        tk.Label(top, text="학년도", font=FONT).grid(row=1, column=0, sticky="w", pady=(4, 0))
        y = default_school_year(date.today())
        self.year = tk.StringVar(value=str(y))
        yrow = tk.Frame(top)
        yrow.grid(row=1, column=1, columnspan=2, sticky="w", padx=6, pady=(4, 0))
        self.year_box = ttk.Combobox(yrow, textvariable=self.year, values=[str(y - 1), str(y), str(y + 1)],
                                     width=6, state="disabled", font=FONT)
        self.year_box.pack(side="left")
        self.year_note = tk.Label(yrow, text="폴더를 고르면 분장표에서 읽습니다", font=FONT, fg="#555")
        self.year_note.pack(side="left", padx=6)

        steps = tk.Frame(root, bd=1, relief="groove")
        steps.pack(fill="x", **pad)
        self.steps_frame = steps
        self.marks, self.names, self.states = [], [], []
        for i, name in enumerate(STEPS):
            m = tk.Label(steps, text=" ", font=FONT_BOLD, width=2)
            n = tk.Label(steps, text=name, font=FONT, anchor="w", width=20)
            s = tk.Label(steps, text="", font=FONT, anchor="w", width=26, fg="#333")
            m.grid(row=i, column=0, pady=2)
            n.grid(row=i, column=1, sticky="w")
            s.grid(row=i, column=2, sticky="w")
            self.marks.append(m)
            self.names.append(n)
            self.states.append(s)

        self.guide = tk.Label(root, text="업무분장표를 넣어 둔 폴더를 골라 주십시오.", font=FONT,
                              wraplength=420, justify="left", anchor="w", height=5)
        self.guide.pack(fill="x", **pad)
        self.status_line = tk.Label(root, text="", font=FONT, fg="#555", anchor="w", wraplength=420, justify="left")
        self.status_line.pack(fill="x", padx=12)

        bar = tk.Frame(root)
        bar.pack(fill="x", padx=12, pady=(4, 12))
        self.btn_ok = tk.Button(bar, text="이대로 진행", font=FONT_BOLD, command=self.confirm_roster)
        self.btn_guide = tk.Button(bar, text="길잡이만 만들기", font=FONT, command=self.guide_only)
        self.btn_go = tk.Button(bar, text="계속", font=FONT, command=lambda: self.reply(True))
        self.btn_pause = tk.Button(bar, text="잠시 멈춤", font=FONT, command=self.on_pause)
        self.btn_open = tk.Button(bar, text="작업 폴더 열기", font=FONT, command=self.open_folder)
        self.btn_close = tk.Button(bar, text="닫기", font=FONT, command=self.on_close)
        self.btn_close.pack(side="right", padx=2)
        self._build_roster_panel()
        self.root.after(100, self.poll)

    # ── 2단계 담당자 목록 ──────────────────────────────────────────────

    def _build_roster_panel(self) -> None:
        f = tk.Frame(self.root)
        self.roster_frame = f
        scale = self.root.winfo_fpixels("1i") / 96.0  # 화면 배율에 맞춰 칸 너비를 키운다
        line = tkfont.Font(root=self.root, font=FONT).metrics("linespace")
        style = ttk.Style(self.root)
        style.configure("Roster.Treeview", font=FONT, rowheight=line + 8)
        style.configure("Roster.Treeview.Heading", font=FONT_BOLD)
        cols = (("take", "받기", 44, "center"), ("person", "담당자", 80, "w"),
                ("folder", "폴더명 (두 번 클릭해 고침)", 190, "w"), ("note", "메모", 130, "w"))
        tv = ttk.Treeview(f, columns=[c[0] for c in cols], show="headings", height=9,
                          style="Roster.Treeview", selectmode="browse")
        for key, text, width, anchor in cols:
            tv.heading(key, text=text)
            tv.column(key, width=int(width * scale), anchor=anchor, stretch=False)
        sb = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        tv.tag_configure("off", foreground="#999")
        tv.tag_configure("check", background="#fff4cc")
        tv.bind("<Button-1>", self._on_tree_click)
        tv.bind("<Double-1>", self._on_tree_double)
        tv.bind("<space>", lambda e: self._toggle(tv.focus()))
        self.tree = tv
        row = tk.Frame(f)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        tk.Button(row, text="모두 선택", font=FONT, command=lambda: self._set_all(True)).pack(side="left")
        tk.Button(row, text="모두 해제", font=FONT, command=lambda: self._set_all(False)).pack(side="left", padx=4)
        tk.Button(row, text="다시 읽기", font=FONT, command=self._reload_roster).pack(side="right")
        tk.Button(row, text="엑셀로 열기", font=FONT, command=self._open_roster_excel).pack(side="right", padx=4)

    @staticmethod
    def _taken(r: RosterRow) -> bool:
        return r.exclude.strip().upper() != "Y"

    def _row_values(self, r: RosterRow):
        take = self._taken(r)
        if r.check:
            note = r.check
        elif not take and is_admin(r):
            note = "행정실이라 뺌"
        elif not take:
            note = "받지 않음"
        else:
            note = r.note
        tags = (["off"] if not take else []) + (["check"] if r.check else [])
        return ("☑" if take else "☐", r.person, r.folder, note), tags

    def _fill_roster(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            values, tags = self._row_values(r)
            self.tree.insert("", "end", iid=str(i), values=values, tags=tags)
        self._count_roster()

    def _refresh_row(self, iid: str) -> None:
        values, tags = self._row_values(self.rows[int(iid)])
        self.tree.item(iid, values=values, tags=tags)
        self._count_roster()

    def _count_roster(self) -> None:
        self.states[1].config(text=f"{len(chosen(self.rows))}명 받기 / {len(self.rows)}명")

    def _toggle(self, iid: str) -> None:
        if not iid:
            return
        r = self.rows[int(iid)]
        r.exclude = "Y" if self._taken(r) else ""
        self._refresh_row(iid)

    def _set_all(self, take: bool) -> None:
        # '모두 선택'은 행정실을 넣지 않는다. 행정실도 받으려면 그 줄을 직접 체크한다.
        for r in self.rows:
            r.exclude = "" if take and not is_admin(r) else "Y"
        self._fill_roster()

    def _on_tree_click(self, e):
        if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) == "#1":
            self._toggle(self.tree.identify_row(e.y))
            return "break"
        return None

    def _on_tree_double(self, e):
        iid = self.tree.identify_row(e.y)
        if iid and self.tree.identify_column(e.x) == "#3":
            self._edit_folder(iid)
            return "break"
        return None

    def _edit_folder(self, iid: str) -> None:
        self._commit_editor()
        x, y, w, h = self.tree.bbox(iid, "#3")
        ent = tk.Entry(self.tree, font=FONT)
        ent.insert(0, self.rows[int(iid)].folder)
        ent.select_range(0, "end")
        ent.place(x=x, y=y, width=w, height=h)
        ent.focus_set()
        ent.iid = iid
        ent.bind("<Return>", lambda e: self._commit_editor())
        ent.bind("<FocusOut>", lambda e: self._commit_editor())
        ent.bind("<Escape>", lambda e: self._drop_editor())
        self._editor = ent

    def _commit_editor(self) -> None:
        ent = self._editor
        if ent is None:
            return
        self._editor = None
        self.rows[int(ent.iid)].folder = ent.get().strip()
        self._refresh_row(ent.iid)
        ent.destroy()

    def _drop_editor(self) -> None:
        if self._editor is not None:
            self._editor.destroy()
            self._editor = None

    def _roster_path(self) -> Path:
        return self.work_dir / config.ROSTER_FILE

    def _open_roster_excel(self) -> None:
        self._commit_editor()
        try:
            write_roster(self.rows, self._roster_path())
        except PermissionError:
            pass  # 이미 엑셀에 열려 있다
        try:
            os.startfile(self._roster_path())
        except OSError:
            self.say(f"엑셀이 열리지 않았습니다. {self._roster_path()} 를 직접 열어 주십시오.")
            return
        self.say("엑셀에서 고치고 저장한 뒤 엑셀을 닫고 '다시 읽기'를 눌러 주십시오.")

    def _reload_roster(self) -> None:
        self._drop_editor()
        try:
            self.rows = read_roster(self._roster_path())
        except (OSError, UnicodeDecodeError, csv.Error):
            self.say("담당자.csv를 읽지 못했습니다. 엑셀에서 저장하고 닫은 뒤 다시 눌러 주십시오.")
            return
        self._fill_roster()
        self.say("받을 사람을 체크해 주십시오. 다 되면 '이대로 진행'을 눌러 주십시오.")

    # ── 화면 바꾸기 ────────────────────────────────────────────────────

    def show_buttons(self, *buttons: tk.Button) -> None:
        for b in (self.btn_ok, self.btn_guide, self.btn_go, self.btn_pause, self.btn_open):
            b.pack_forget()
        for b in reversed(buttons):
            b.pack(side="right", padx=2)

    def mark(self, index: int, state: str, text: str | None = None) -> None:
        self.marks[index].config(text={"done": "✔", "now": "▶", "": " "}[state],
                                 fg="#2a7" if state == "done" else "#c60")
        if text is not None:
            self.states[index].config(text=text)

    def say(self, text: str) -> None:
        self.guide.config(text=text)

    def _apply_years(self, found: list[int]) -> None:
        """분장표의 학년도: 1개면 그 값으로 잠그고, 여럿이면 그중에서 고르게, 없으면 오늘 날짜로."""
        values, first, locked = year_choices(found, date.today())
        self.year_box.config(values=[str(v) for v in values], state="disabled" if locked else "readonly")
        self.year.set(str(first))
        if locked:
            note = "분장표에서 읽음"
        elif found:
            note = "분장표에 학년도가 여럿입니다. 골라 주십시오"
        else:
            note = "분장표에 학년도가 없어 오늘 날짜로 정함"
        self.year_note.config(text=note)

    # ── 1·2단계 ───────────────────────────────────────────────────────

    def choose_folder(self) -> None:
        picked = filedialog.askdirectory(title="업무분장표를 넣어 둔 폴더를 골라 주십시오")
        if not picked:
            return
        self.work_dir = Path(picked)
        shown = str(self.work_dir)
        self.folder_label.config(text=shown if len(shown) <= 34 else "…" + shown[-33:])
        self.mark(0, "now")
        try:
            st = prepare_roster(self.work_dir)
        except OSError as e:
            self.say(f"폴더에 파일을 쓰지 못했습니다. 다른 폴더를 골라 주십시오. ({e.strerror})")
            return
        try:
            self.rows = read_roster(st.path)
        except (OSError, UnicodeDecodeError, csv.Error):
            self.rows = []
        if st.kind == "blank" or not self.rows:
            self.mark(0, "done", "표를 찾지 못함")
            self.say((st.reason or "담당자를 읽지 못했습니다.") + " '엑셀로 열기'로 담당자.csv에 이름과 폴더명을 "
                     "직접 적어 저장하고 엑셀을 닫은 뒤 '다시 읽기'를 눌러 주십시오.")
        else:
            self.mark(0, "done", f"담당자 {st.rows}명" + (" (기존 파일)" if st.kind == "existing" else ""))
            extra = " 노란 줄은 분장표에서 확인이 필요한 줄입니다." if any(r.check for r in self.rows) else ""
            self.say("받을 사람을 체크해 주십시오. 폴더명은 두 번 클릭해 고칠 수 있습니다." + extra +
                     " 다 되면 '이대로 진행'을 눌러 주십시오.")
        try:
            years = school_years_in(self.work_dir)
        except OSError:
            years = []
        self._apply_years(years)
        if len(years) > 1:
            self.say(self.guide.cget("text") + " 분장표에 학년도가 여럿 적혀 있습니다. 위의 학년도 칸에서 받을 "
                     "학년도를 골라 주십시오.")
        self.mark(1, "now")
        self._fill_roster()
        self.roster_frame.pack(fill="x", padx=12, pady=4, after=self.steps_frame)
        self.btn_folder.config(state="disabled")
        if has_downloads(self.work_dir):
            self.say(self.guide.cget("text") + " 이미 받은 공문으로 길잡이만 다시 만들려면 '길잡이만 만들기'를 "
                     "눌러 주십시오.")
            self.show_buttons(self.btn_guide, self.btn_ok)
        else:
            self.show_buttons(self.btn_ok)

    def _save_roster(self) -> bool:
        self._commit_editor()
        problems = validate_roster(self.rows)
        if problems:
            self.say("\n".join(problems))
            return False
        try:
            write_roster(self.rows, self._roster_path())
        except PermissionError:
            self.say("담당자.csv가 엑셀에 열려 있어 저장하지 못했습니다. 엑셀을 닫고 다시 눌러 주십시오.")
            return False
        except OSError as e:
            self.say(f"담당자.csv를 저장하지 못했습니다. ({e.strerror})")
            return False
        people = chosen(self.rows)
        self.people = len(people)
        self.roster_frame.pack_forget()
        self.mark(1, "done", f"{len(people)}명 받기")
        self.year_box.config(state="disabled")
        return True

    def confirm_roster(self) -> None:
        if self._save_roster():
            self.start_chrome()

    def guide_only(self) -> None:
        """이미 받은 공문으로 5단계만. 크롬을 띄우지 않는다."""
        if not self._save_roster():
            return
        self.mark(2, "done", "건너뜀")
        self.mark(3, "done", "건너뜀")
        self.show_buttons()
        year = int(self.year.get())
        self.worker = threading.Thread(target=self._guide_work, args=(year,), daemon=True)
        self.worker.start()

    # ── 3·4단계 ───────────────────────────────────────────────────────

    def start_chrome(self) -> None:
        chrome = browser.find_chrome()
        if chrome is None:
            self.say("크롬을 찾지 못했습니다. 크롬을 설치한 뒤 '이대로 진행'을 다시 눌러 주십시오.")
            return
        self.show_buttons()
        self.mark(2, "now", "로그인 기다리는 중")
        port = browser.start_chrome(chrome, config.PROFILE_DIR)  # 전용 크롬이 이미 떠 있으면 그대로 쓴다
        if port is None:
            self.say("크롬과 연결하지 못했습니다. 전용 크롬 창을 모두 닫고 '이대로 진행'을 다시 눌러 주십시오.")
            self.mark(2, "now", "연결 실패")
            self.show_buttons(self.btn_ok)
            return
        self.say("열린 크롬에서 에듀파인 주소로 들어가 로그인하고 '문서관리 > 문서함 > 문서등록대장'을 열어 "
                 "주십시오. 열리면 자동으로 다음 단계로 넘어갑니다.")
        self.worker = threading.Thread(target=self.work, args=(port, int(self.year.get())), daemon=True)
        self.worker.start()

    def work(self, port: int, year: int) -> None:
        """3·4단계(작업 스레드). 끝나면(마침·멈춤·실패 모두) 전용 크롬을 닫고 로그인 흔적을 지운 뒤 알린다."""
        q = self.bridge.queue
        try:
            kind, payload = self._download(port, year)
        except Exception as e:  # 작업 스레드가 조용히 죽지 않게 창에 알린다(전체 내용은 파일로)
            kind, payload = "fail", (f"예상하지 못한 오류로 멈췄습니다({type(e).__name__}). 프로그램을 다시 실행하면 "
                                     f"끝난 달은 건너뛰고 이어서 받습니다.{self._crash_log(e)}")
        self.bridge.status(CHROME_CLOSING)
        try:
            closed = browser.close_chrome(config.PROFILE_DIR)
        except Exception:  # 닫지 못해도 결과는 알린다
            closed = False
        self.chrome_note = "" if closed else CHROME_NOT_CLOSED
        q.put((kind, payload))
        if kind == "done" and not payload.stopped and not self.stop.is_set():
            self._guide_work(year)

    def _download(self, port: int, year: int):
        """("done", 요약) 또는 ("fail", 알릴 글)."""
        if not browser.wait_debugger(port, 30):
            return "fail", "크롬과 연결하지 못했습니다. 프로그램을 닫고 다시 실행해 주십시오."
        frame = browser.wait_frame(port, config.FRAME_URL_KEY, config.TIMEOUTS["frame_wait"], self.stop)
        if frame is None:
            return "fail", "문서등록대장 화면을 찾지 못했습니다. 프로그램을 다시 실행해 주십시오."
        frame.close()
        self.bridge.queue.put(("phase", "download"))
        from upmu.edufine import Ledger
        from upmu.runner import Downloader
        from upmu.savewin import (bring_save_window_front, read_save_folder, save_selected,
                                  save_window_open, set_save_folder)

        def get_frame():
            fr = browser.find_frame(port, config.FRAME_URL_KEY)
            if fr is None:
                raise browser.FrameGone("문서등록대장을 찾지 못했습니다.")
            return fr

        d = Downloader(self.work_dir, self.rows, Ledger(get_frame), save_selected, self.bridge,
                       year, date.today())
        d.set_folder = set_save_folder
        d.get_folder = read_save_folder
        d.save_busy = save_window_open
        d.show_save_window = bring_save_window_front
        return "done", d.run(self.stop, self.pause)

    def _crash_log(self, e: Exception) -> str:
        from datetime import datetime
        from upmu.files import write_error_log
        try:
            log = write_error_log(self.work_dir, e, datetime.now())
            return f" 자세한 내용은 {config.WORK_DIR}\\{log.name}에 있습니다."
        except OSError:
            return ""

    def _guide_work(self, year: int) -> None:
        """5단계(작업 스레드). 내려받기에 이어서 하거나 '길잡이만 만들기'로 한다."""
        q = self.bridge.queue
        q.put(("guide_start", None))
        try:
            result = build_guide(self.work_dir, self.rows, year, self.bridge, self.stop)
        except Exception as e:
            q.put(("fail", config.GUIDE_TEXT["crash"].format(name=type(e).__name__) + self._crash_log(e)))
            return
        q.put(("guide_done", result))

    def poll(self) -> None:
        try:
            while True:
                kind, payload = self.bridge.queue.get_nowait()
                self.handle(kind, payload)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def handle(self, kind: str, payload) -> None:
        if kind == "phase":
            self.mark(2, "done", "")
            self.mark(3, "now", "시작")
            self.say("지금은 PC를 사용하지 마십시오. 첫 저장 때 크롬의 'WXSClient를 여시겠습니까?'에서 "
                     "'항상 허용'을 체크하고 '열기'를 눌러 주십시오.")
            self.show_buttons(self.btn_pause)
        elif kind == "step":
            index, total, person, month = payload
            self.states[3].config(text=f"{person} {month} ({index}/{total})")
        elif kind == "status":
            self.status_line.config(text=payload)
            if self.guiding:
                self.states[4].config(text=payload if len(payload) <= 24 else payload[:23] + "…")
        elif kind == "notify":
            self.say(payload)
        elif kind == "ask":
            self.asking = True
            self.say(payload)
            self.show_buttons(self.btn_go)
        elif kind == "fail":
            self.say(payload + ("\n" + self.chrome_note if self.chrome_note else ""))
            self.status_line.config(text="")
            self.show_buttons(self.btn_open)
        elif kind == "done":
            self.finish(payload)
        elif kind == "guide_start":
            self.guiding = True
            self.mark(4, "now", "공문 읽는 중")
            self.say((self.download_line + "\n" if self.download_line else "") + config.GUIDE_TEXT["start"])
            self.show_buttons()
        elif kind == "guide_done":
            self.guide_finished(payload)

    def reply(self, ok: bool) -> None:
        if not self.asking:
            return
        self.asking = False
        self.say("지금은 PC를 사용하지 마십시오.")
        self.show_buttons(self.btn_pause)
        self.bridge.answer(ok)

    def finish(self, summary) -> None:
        body, months_short = 0, 0
        report = self.work_dir / config.WORK_DIR / config.REPORT_FILE
        try:
            with open(report, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    body += int(row["저장된 본문"] or 0)
                    if int(row["차이"] or 0) != 0:
                        months_short += 1
        except (OSError, ValueError, KeyError):
            pass
        line = f"담당자 {self.people}명, 받은 본문 {body}개, 차이가 난 달 {months_short}개."
        if self.chrome_note:
            line += "\n" + self.chrome_note
        self.download_line = f"내려받기를 마쳤습니다. {line}"
        if summary.stopped:
            self.mark(3, "now", "멈춤")
            self.say(f"{summary.reason}\n{line} 보고서: {report.name}")
        else:
            self.mark(3, "done", "끝")
            self.say(f"내려받기를 마쳤습니다. {line}\n자세한 내용은 _작업\\{report.name}에 있습니다.")
        self.status_line.config(text="")
        self.show_buttons(self.btn_open)

    # ── 5단계 끝 ──────────────────────────────────────

    def guide_finished(self, result: GuideResult) -> None:
        self.guiding = False
        self.status_line.config(text="")
        text = guide_summary(result)
        if self.download_line:
            text = self.download_line + "\n" + text
        if result.html is not None:
            self.mark(4, "done", "끝")
            try:
                os.startfile(result.html)
            except OSError:
                pass
        else:
            self.mark(4, "now", "멈춤" if result.stopped else "만들지 못함")
        self.guide.config(height=0)
        self.say(text)
        self.show_buttons(self.btn_open)

    # ── 버튼 ──────────────────────────────────────────────────────────

    def on_pause(self) -> None:
        self.pause.set()
        self.btn_pause.config(state="disabled")
        self.say("지금 받는 묶음이 끝나면 멈춥니다. 다시 실행하면 이어서 받습니다.")

    def open_folder(self) -> None:
        if self.work_dir:
            os.startfile(self.work_dir)

    def on_close(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.stop.set()
            if self.asking:
                self.asking = False
                self.bridge.answer(False)
            if self.guiding:
                self.say(config.GUIDE_TEXT["closing"])
                self.mark(4, "now", "닫는 중…")
                self.btn_close.config(text="닫는 중…", state="disabled")
                self.show_buttons()
                self.root.after(500, self._close_when_idle)
                return
            self.say("지금 받는 묶음(저장 창)이 끝나면 저절로 닫힙니다. 1~2분 걸릴 수 있으니 "
                     "저장 창은 그대로 두고 기다려 주십시오. 다시 실행하면 이어서 받습니다.")
            self.mark(3, "now", "닫는 중…")
            self.btn_close.config(text="닫는 중…", state="disabled")
            self.btn_pause.config(state="disabled")
            self.root.attributes("-topmost", True)  # 저장 창에 가려 안 닫힌 것처럼 보이지 않게
            self.root.after(500, self._close_when_idle)
            return
        self._quit()

    def _close_when_idle(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.root.after(500, self._close_when_idle)
            return
        self._quit()

    def _quit(self) -> None:
        """창을 닫기 전에, 남아 있는 전용 크롬(지난번에 멈춘 뒤 남은 것 포함)을 닫고 로그인 흔적을 지운다."""
        try:
            browser.close_chrome(config.PROFILE_DIR)
        except Exception:  # 닫기를 막지 않는다
            pass
        self.root.destroy()


def main() -> None:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
