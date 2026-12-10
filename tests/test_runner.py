import csv
import threading
from datetime import date

from tests.fakes import FakeLedger, FakeSaver, FakeUi
from upmu import config
from upmu.bunjang import RosterRow
from upmu.runner import Downloader
from upmu.state import BatchRecord, Progress

SPRING = date(2026, 4, 15)      # 2026학년도: 3월·4월만


def roster(*people):
    return [RosterRow(p, f, "", "", exclude=x) for p, f, x in people]


def make(tmp_path, docs, people=(("김○○", "교무부", ""),), today=SPRING, plan=None, answers=None,
         on_step=None, **ledger_kw):
    ledger = FakeLedger(docs, **ledger_kw)
    saver = FakeSaver(ledger, tmp_path / config.INBOX_DIR, tmp_path / "바탕화면", plan)
    ui = FakeUi(answers, on_step)
    d = Downloader(tmp_path, roster(*people), ledger, saver, ui, 2026, today)
    return d, ledger, saver, ui


def run(d, pause=None):
    return d.run(threading.Event(), pause or threading.Event())


def files_in(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def march_records(tmp_path):
    return [r for r in Progress(tmp_path / config.WORK_DIR / config.PROGRESS_FILE).records() if r.ym == "2026-03"]


def texts(ui, kind):
    return [e[1] for e in ui.log if e[0] == kind]


def report_rows(tmp_path):
    text = (tmp_path / config.WORK_DIR / config.REPORT_FILE).read_text(encoding="utf-8-sig")
    return list(csv.reader(text.splitlines()))[1:]


def test_runs_people_then_months_in_order_skipping_excluded(tmp_path):
    d, ledger, _, _ = make(tmp_path, {}, people=(("김○○", "교무부", ""), ("최○○", "행정실", "Y"), ("이○○", "연구부", "")))
    s = run(d)
    queries = [c[1:] for c in ledger.calls if c[0] == "query"]
    assert queries == [("김○○", "2026-03"), ("김○○", "2026-04"), ("이○○", "2026-03"), ("이○○", "2026-04")]
    assert not s.stopped


def test_empty_month_recorded_without_saving(tmp_path):
    d, ledger, saver, _ = make(tmp_path, {})
    run(d)
    assert saver.calls == []
    p = Progress(tmp_path / config.WORK_DIR / config.PROGRESS_FILE)
    # 4월은 오늘(4/15)이 속한 달이라 아직 끝나지 않았다: 끝났다고 적지 않는다
    assert p.month_done("김○○", "2026-03") and not p.month_done("김○○", "2026-04")
    assert [r.status for r in p.records()] == ["empty", "empty"]


def test_120_documents_split_into_three_pages(tmp_path):
    d, ledger, saver, _ = make(tmp_path, {("김○○", "2026-03"): 120})
    s = run(d)
    assert [c[1] for c in ledger.calls if c[0] == "go_page"] == [1, 2, 3]
    assert len(saver.calls) == 3 and s.batches == 3
    assert len(files_in(tmp_path / "교무부" / "3월")) == 120


def test_files_land_in_folder_and_month(tmp_path):
    docs = {("김○○", "2026-03"): 2, ("김○○", "2027-01"): 1}
    d, *_ = make(tmp_path, docs, today=date(2027, 1, 20))
    run(d)
    assert len(files_in(tmp_path / "교무부" / "3월")) == 2
    assert len(files_in(tmp_path / "교무부" / "2027년 1월")) == 1
    assert files_in(tmp_path / config.INBOX_DIR) == []


def test_first_in_run_true_only_for_first_save(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 3, ("김○○", "2026-04"): 3})
    run(d)
    assert saver.calls == [True, False]


def test_first_in_run_stays_true_until_first_success(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 3}, plan={1: "cancel"})
    run(d)
    assert saver.calls == [True, True]


def test_resume_skips_finished_months_and_redoes_open_batch(tmp_path):
    prog = Progress(tmp_path / config.WORK_DIR / config.PROGRESS_FILE)
    prog.record(BatchRecord("김○○", "2026-03", 1, 3, 3, 0, 3, 3, "done"))
    prog.finish_month("김○○", "2026-03")
    prog.record(BatchRecord("김○○", "2026-04", 1, 60, 50, 0, 50, 50, "done"))
    d, ledger, saver, _ = make(tmp_path, {("김○○", "2026-03"): 3, ("김○○", "2026-04"): 60},
                               today=date(2026, 5, 20))
    s = run(d)
    assert [c[1:] for c in ledger.calls if c[0] == "query"] == [("김○○", "2026-04"), ("김○○", "2026-05")]
    assert [c[1] for c in ledger.calls if c[0] == "go_page"] == [2]
    assert len(saver.calls) == 1 and s.skipped_months == 1


def test_leftover_inbox_files_set_aside_on_start(tmp_path):
    inbox = tmp_path / config.INBOX_DIR
    inbox.mkdir()
    (inbox / "남은.pdf").write_text("x", encoding="utf-8")
    d, _, _, ui = make(tmp_path, {})
    run(d)
    assert files_in(inbox) == []
    left = list((tmp_path / config.WORK_DIR / config.LEFTOVER_DIR).rglob("남은.pdf"))
    assert len(left) == 1
    assert any(config.LEFTOVER_DIR in t for t in texts(ui, "notify"))


def test_non_electronic_recounted_after_save(tmp_path):
    # 실측 2026-12-09: PC저장 때 체크가 풀리는 문서가 바로 비전자 문서였다(1월 10건 중 3건)
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 10}, non_electronic={("김○○", "2026-03"): 3},
                 after_save={("김○○", "2026-03"): (7, 0)})
    run(d)
    [rec] = march_records(tmp_path)
    assert (rec.checked, rec.non_electronic, rec.body_saved) == (7, 0, 7)


def test_current_month_not_finished_and_fetched_again_next_run(tmp_path):
    # SPRING(4/15)에 4월은 아직 끝나지 않았다. 다음 실행에서 4월을 다시 조회해야 한다
    d, ledger, _, _ = make(tmp_path, {("김○○", "2026-03"): 2, ("김○○", "2026-04"): 1})
    run(d)
    ledger.docs[("김○○", "2026-04")] = 3
    d2 = Downloader(tmp_path, roster(("김○○", "교무부", "")), ledger, d.save, FakeUi(), 2026, date(2026, 5, 2))
    run(d2)
    queries = [c[2] for c in ledger.calls if c[0] == "query"]
    assert queries == ["2026-03", "2026-04", "2026-04", "2026-05"]
    april = [r for r in Progress(tmp_path / config.WORK_DIR / config.PROGRESS_FILE).records() if r.ym == "2026-04"]
    assert [(r.listed, r.body_saved) for r in april] == [(3, 3)]


def test_save_folder_set_before_pc_save(tmp_path):
    d, ledger, _, _ = make(tmp_path, {("김○○", "2026-03"): 2})
    d.set_folder = lambda folder: ledger.calls.append(("set_folder",)) or True
    run(d)
    names = [c[0] for c in ledger.calls]
    assert names.index("set_folder") < names.index("pc_save")


def test_saved_elsewhere_despite_preset_asks_on_next_save(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 120}, plan={1: "wrong"})
    d.set_folder = lambda folder: True
    run(d)
    assert saver.calls == [False, True, False]


def test_stale_save_window_asks_before_pc_save(tmp_path):
    d, ledger, _, ui = make(tmp_path, {("김○○", "2026-03"): 2})
    busy = [True, False]
    d.save_busy = lambda: busy.pop(0) if busy else False
    run(d)
    assert any("저장 창" in t for t in texts(ui, "wait_user"))
    assert ("pc_save",) in ledger.calls


def test_original_save_folder_restored_at_end(tmp_path):
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 2})
    told = []
    d.get_folder = lambda: "C:\\예전\\폴더\\"
    d.set_folder = lambda folder: told.append(str(folder)) or True
    run(d)
    assert told[-1] == "C:\\예전\\폴더"
    assert told[0] == str(tmp_path / config.INBOX_DIR)


def test_open_report_does_not_turn_run_into_error(tmp_path, monkeypatch):
    import upmu.runner as runner

    def locked(records, path):
        raise PermissionError(13, "사용 중")

    monkeypatch.setattr(runner, "write_report", locked)
    d, _, _, ui = make(tmp_path, {("김○○", "2026-03"): 2})
    s = run(d)
    assert not s.stopped
    assert any("보고서" in t for t in texts(ui, "notify"))


def test_preset_save_folder_means_no_asking(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 2, ("김○○", "2026-04"): 1})
    told = []
    d.set_folder = lambda folder: told.append(folder) or True
    run(d)
    assert saver.calls == [False, False]
    assert told == [tmp_path / config.INBOX_DIR] * 2


def test_preset_failure_asks_on_first_save_only(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 2, ("김○○", "2026-04"): 1})
    d.set_folder = lambda folder: False
    run(d)
    assert saver.calls == [True, False]


def test_move_failure_stops_with_plain_message(tmp_path, monkeypatch):
    import upmu.runner as runner
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 2, ("김○○", "2026-04"): 1})

    def busy(paths, dest, inbox=None):
        raise PermissionError(32, "사용 중")

    monkeypatch.setattr(runner, "move_into", busy)
    s = run(d)
    assert s.stopped and "다시 실행" in s.reason
    assert march_records(tmp_path) == []


def test_saved_in_other_folder_is_moved_anyway(tmp_path):
    d, _, _, ui = make(tmp_path, {("김○○", "2026-03"): 2}, plan={1: "wrong"})
    s = run(d)
    assert not s.stopped
    assert len(files_in(tmp_path / "바탕화면")) == 2   # 사용자 폴더의 파일은 그대로 두고 복사한다
    assert len([p for p in (tmp_path / "교무부").rglob("*") if p.is_file()]) == 2
    [rec] = march_records(tmp_path)
    assert (rec.status, rec.body_saved) == ("done", 2)
    assert sum("바탕화면" in t for t in texts(ui, "notify")) == 1


def test_cancelled_save_asks_then_retries_same_batch(tmp_path):
    d, ledger, saver, ui = make(tmp_path, {("김○○", "2026-03"): 2}, plan={1: "cancel"})
    s = run(d)
    assert len(saver.calls) == 2 and not s.stopped
    assert len(files_in(tmp_path / "교무부" / "3월")) == 2
    assert len(texts(ui, "wait_user")) == 1


def test_save_window_problem_asks_then_retries(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 2}, plan={1: "no_window", 2: "timeout"})
    s = run(d)
    assert len(saver.calls) == 3 and not s.stopped


def test_frame_gone_waits_for_relogin_then_retries(tmp_path):
    d, ledger, saver, ui = make(tmp_path, {("김○○", "2026-03"): 2}, fail_on={("select_all", 1)})
    s = run(d)
    assert not s.stopped
    assert [c[1:] for c in ledger.calls if c[0] == "query"][:2] == [("김○○", "2026-03"), ("김○○", "2026-03")]
    assert len(files_in(tmp_path / "교무부" / "3월")) == 2
    assert any("로그인" in t for t in texts(ui, "wait_user"))


def test_frame_gone_and_user_gives_up_stops(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 2}, fail_on={("query", 1)}, answers=[False])
    s = run(d)
    assert s.stopped and saver.calls == []


def test_pause_stops_after_current_batch(tmp_path):
    pause = threading.Event()
    docs = {("김○○", "2026-03"): 120}
    d, ledger, saver, _ = make(tmp_path, docs)
    original = saver.__call__

    def pausing(first, notify, stop):
        out = original(first, notify, stop)
        pause.set()
        return out

    d.save = pausing
    s = run(d, pause)
    assert s.stopped and len(files_in(tmp_path / "교무부" / "3월")) == 50
    d2, ledger2, saver2, _ = make(tmp_path, docs)
    s2 = run(d2)
    assert not s2.stopped
    assert [c[1] for c in ledger2.calls if c[0] == "go_page"] == [2, 3]
    assert len(files_in(tmp_path / "교무부" / "3월")) == 120


def test_no_checked_rows_skips_save(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 3}, checked={("김○○", "2026-03"): 0})
    run(d)
    assert saver.calls == []
    recs = Progress(tmp_path / config.WORK_DIR / config.PROGRESS_FILE).records()
    assert recs[0].status == "skipped"


def test_all_rows_restricted_on_save_skips_batch(tmp_path):
    d, _, saver, _ = make(tmp_path, {("김○○", "2026-03"): 3}, after_save={("김○○", "2026-03"): 0})
    run(d)
    assert saver.calls == []
    [rec] = march_records(tmp_path)
    assert rec.status == "skipped" and "열람" in rec.note


def test_restricted_rows_lower_checked_count(tmp_path):
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 5}, after_save={("김○○", "2026-03"): 3})
    run(d)
    [rec] = march_records(tmp_path)
    assert (rec.checked, rec.body_saved, rec.status) == (3, 3, "done")
    assert "열람" in rec.note


def test_shortfall_recorded_not_raised(tmp_path):
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 10}, plan={1: ("short", 6)},
                 non_electronic={("김○○", "2026-03"): 2})
    s = run(d)
    assert not s.stopped
    row = [r for r in report_rows(tmp_path) if r[1] == "2026-03"][0]
    assert row[2:7] == ["10", "8", "6", "6", "2"]


def test_report_written_even_when_stopped(tmp_path):
    d, *_ = make(tmp_path, {("김○○", "2026-03"): 2}, plan={1: "wrong"})
    run(d)
    assert (tmp_path / config.WORK_DIR / config.REPORT_FILE).exists()


def test_stale_save_window_is_brought_to_front_before_asking(tmp_path):
    d, _, _, ui = make(tmp_path, {("김○○", "2026-03"): 2})
    busy = [True, False]
    shown = []
    d.save_busy = lambda: busy.pop(0) if busy else False
    d.show_save_window = lambda: shown.append(len(texts(ui, "wait_user")))
    run(d)
    assert shown == [0]  # 묻기 전에 꺼낸다
    assert any("앞으로 꺼내" in t for t in texts(ui, "wait_user"))
