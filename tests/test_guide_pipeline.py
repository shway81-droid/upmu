import json
import threading

from upmu import config
from upmu.bunjang import Duty, RosterRow, write_duties
from upmu.guide import pipeline
from upmu.guide.pipeline import GuideResult, build_guide, guide_summary, has_downloads
from upmu.state import BatchRecord, Progress
from tests.fakes import FakeDoc, fake_read_pdf, make_guide_root

A, B = "교무기획부", "연구기획부-정보"
ROWS = [RosterRow("김○○", A, "", ""), RosterRow("이○○", B, "", ""), RosterRow("박○○", "행정실", "", "", exclude="Y")]
DUTIES = [Duty(A, "학교폭력", "김○○", "∘학교폭력 예방 교육∘전담기구 운영"),
          Duty(A, "방과후", "김○○", "∘방과후학교 프로그램∘강사 계약"),
          Duty(B, "정보", "이○○", "∘정보 기기")]
SURE_DOCS = [
    FakeDoc(A, "3월", 11, "학교폭력 예방 교육 계획", "2025-03-04", ["계획서.hwpx"]),
    FakeDoc(A, "4월", 12, "학교폭력 전담기구 회의 결과", "2025-04-10"),
    FakeDoc(A, "3월", 13, "방과후학교 프로그램 운영 계획", "2025-03-05"),
    FakeDoc(A, "5월", 14, "방과후학교 강사 계약", "2025-05-02"),
    FakeDoc(B, "3월", 21, "정보 기기 점검", "2025-03-06"),
    FakeDoc(B, "4월", 22, "○○ 안내", "2025-04-07"),
]
UNSURE = FakeDoc(A, "5월", 15, "○○ 협조 요청", "2025-05-20")


class Ui:
    def __init__(self):
        self.statuses = []

    def status(self, text):
        self.statuses.append(text)


def setup(tmp_path, docs):
    write_duties(DUTIES, tmp_path / "_작업" / "분장표.json")
    make_guide_root(tmp_path, docs)


def run(tmp_path, ui=None, stop=None, read_pdf=fake_read_pdf):
    ui = ui or Ui()
    return build_guide(tmp_path, ROWS, 2025, ui, stop or threading.Event(), read_pdf=read_pdf), ui


def _work(tmp_path, name):
    return json.loads((tmp_path / "_작업" / name).read_text(encoding="utf-8"))


def test_end_to_end_builds_html_and_passes_verify(tmp_path):
    setup(tmp_path, SURE_DOCS + [UNSURE])
    r, ui = run(tmp_path)
    assert r.html == tmp_path / "○○초_업무파악.html" and r.html.exists()
    assert r.failed == [] and not r.stopped
    assert (r.docs, r.people) == (7, 2)
    docs = _work(tmp_path, "docs.json")["docs"]
    assert {(d["folder"], d["task_id"]) for d in docs} == {(A, "t0_0"), (B, "t1_0")}
    tasks = _work(tmp_path, "tasks.json")["groups"]
    assert [[t["name"] for t in g["tasks"]] for g in tasks] == [["1년 흐름 보기"]] * 2
    assert set(_work(tmp_path, "notes.json")) == {"t0_0", "t1_0"}
    assert any("공문 읽는 중" in s for s in ui.statuses)
    assert "OK" in (tmp_path / "_작업" / config.GUIDE_LOG_FILE).read_text(encoding="utf-8")


def test_undated_doc_shown_and_date_check_is_notice(tmp_path):
    setup(tmp_path, SURE_DOCS + [FakeDoc(A, "4월", 16, "학교폭력 사안 처리", None)])
    r, _ = run(tmp_path)
    assert r.failed == [] and r.undated == 1
    assert "학교폭력 사안 처리" in r.html.read_text(encoding="utf-8")


def test_no_documents_message(tmp_path):
    (tmp_path / "_작업").mkdir()
    (tmp_path / "_작업" / "docs.json").write_text('{"meta": {}, "docs": [{"id": "old"}]}', encoding="utf-8")
    r, _ = run(tmp_path)
    assert r.html is None and r.message == config.GUIDE_TEXT["no_docs"]


def test_stop_during_reading_stops(tmp_path):
    setup(tmp_path, SURE_DOCS)
    stop = threading.Event()

    def reader(path):
        stop.set()
        return fake_read_pdf(path)

    r, _ = run(tmp_path, stop=stop, read_pdf=reader)
    assert r.stopped and r.html is None


def test_html_locked_reports_plainly(tmp_path, monkeypatch):
    setup(tmp_path, SURE_DOCS)
    real = pipeline.run_script

    def fake(path, *a, **k):
        if path.stem == "build_html":
            raise PermissionError(13, "잠김")
        return real(path, *a, **k)

    monkeypatch.setattr(pipeline, "run_script", fake)
    r, _ = run(tmp_path)
    assert r.html is None and r.message == config.GUIDE_TEXT["html_locked"]


def test_other_folders_excluded_from_screen(tmp_path):
    setup(tmp_path, SURE_DOCS + [FakeDoc("행정실", "3월", 31, "○○ 구입", "2025-03-09")])
    r, _ = run(tmp_path)
    assert r.failed == [] and r.docs == 6
    d = next(x for x in _work(tmp_path, "docs.json")["docs"] if x["num"] == 31)
    assert d["excluded"] is True


def test_has_downloads(tmp_path):
    assert has_downloads(tmp_path) is False
    p = Progress(tmp_path / "_작업" / config.PROGRESS_FILE)
    p.record(BatchRecord("김○○", "2025-03", 1, 0, 0, 0, 0, 0, "empty"))
    assert has_downloads(tmp_path) is False
    p.record(BatchRecord("김○○", "2025-04", 1, 3, 3, 0, 3, 3, "done"))
    assert has_downloads(tmp_path) is True


def test_summary_text_mentions_counts_and_notices(tmp_path):
    r = GuideResult(tmp_path / "○○초_업무파악.html", 200, 5, 2, 1, [], False, "")
    text = guide_summary(r)
    assert "업무 " not in text.splitlines()[1] and "기타" not in text
    for part in ("문서 200건", "담당자 5명", "읽지 못한 PDF 2건", "결재일을 읽지 못한 공문 1건",
                 "폴더째", "교내 공유", "내려받아집니다"):
        assert part in text


def test_summary_text_without_html_is_message():
    r = GuideResult(None, 0, 0, 0, 0, [], False, "받은 공문이 없습니다.")
    assert guide_summary(r) == "받은 공문이 없습니다."


def test_summary_mentions_failed_check(tmp_path):
    r = GuideResult(tmp_path / "x.html", 10, 2, 0, 0, ["링크 대상 파일 존재 9/10"], False, "")
    assert "링크 대상 파일 존재" in guide_summary(r) and config.GUIDE_LOG_FILE in guide_summary(r)


def test_person_whose_folder_has_no_docs_is_reported(tmp_path):
    # 담당자.csv의 폴더명을 받은 폴더와 다르게 고친 경우: 빈 탭을 조용히 두지 않고 알린다(검토 Important 3)
    setup(tmp_path, SURE_DOCS)
    rows = ROWS + [RosterRow("최○○", "교무기획부-돌봄", "", "")]
    r = build_guide(tmp_path, rows, 2025, Ui(), threading.Event(), read_pdf=fake_read_pdf)
    assert r.empty == ["교무기획부-돌봄"] and r.people == 2
    text = guide_summary(r)
    assert "교무기획부-돌봄" in text and "폴더명" in text


def test_verify_node_runs_without_console(tmp_path, monkeypatch):
    import subprocess
    calls = []

    def fake_run(args, *a, **kw):
        calls.append((list(args), kw))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    setup(tmp_path, SURE_DOCS)
    r, _ = run(tmp_path)
    node = [kw for args, kw in calls if args and args[0] == "node"]
    assert node, "verify가 node를 부르지 않았습니다"
    assert all(kw.get("creationflags") == subprocess.CREATE_NO_WINDOW for kw in node)
