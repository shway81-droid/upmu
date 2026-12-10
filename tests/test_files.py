import csv
from datetime import datetime
from pathlib import Path

import pytest

from upmu.files import (
    count_saved, move_into, parse_save_message, saved_elsewhere, set_aside_leftovers, write_report,
)
from upmu.state import BatchRecord

SAMPLE = (
    "C:\\w\\_받는중\\\\(○○초등학교-4186 (본문)) 제목.pdf ...... ok\n"
    "C:\\w\\_받는중\\\\(○○초등학교-4186 (첨부)) 붙임.hwpx ...... ok\n\n\n"
    "결재문서들을 모두 저장하였습니다."
)


def test_parse_save_message_paths_and_done():
    m = parse_save_message(SAMPLE)
    assert m.done and not m.cancelled
    assert [p.name for p in m.paths] == ["(○○초등학교-4186 (본문)) 제목.pdf", "(○○초등학교-4186 (첨부)) 붙임.hwpx"]
    assert m.paths[0].parent == Path("C:/w/_받는중")
    assert m.notices == []


def test_parse_save_message_in_progress():
    m = parse_save_message("C:\\w\\_받는중\\\\(○○초등학교-1 (본문)) 가.pdf   ......")
    assert not m.done and not m.cancelled and m.paths == []


def test_parse_save_message_cancel_and_notice():
    m = parse_save_message("저장을 취소하였습니다.")
    assert m.cancelled and not m.done
    m = parse_save_message("열람권한이 없는 문서가 존재합니다.\n" + SAMPLE)
    assert m.done and m.notices == ["열람권한이 없는 문서가 존재합니다."]


def _touch(p: Path, text="x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_move_into_overwrites_same_name(tmp_path):
    inbox, dest = tmp_path / "_받는중", tmp_path / "교무부" / "3월"
    _touch(dest / "a.pdf", "old")
    src = _touch(inbox / "a.pdf", "new")
    moved = move_into([src], dest)
    assert moved == [dest / "a.pdf"]
    assert (dest / "a.pdf").read_text(encoding="utf-8") == "new"
    assert not src.exists()


def test_move_into_finds_name_with_collapsed_spaces(tmp_path):
    # 저장 창 결과 글자(innerText)는 제목 속 연속 공백을 한 칸으로 보여 준다 (실측 2026-12-09)
    inbox, dest = tmp_path / "_받는중", tmp_path / "교무부" / "6월"
    real = _touch(inbox / "(○○초등학교-1 (첨부))  여름 캠프 계획.hwp")
    _touch(inbox / "(○○초등학교-2 (본문)) 다른 문서.pdf")
    reported = inbox / "(○○초등학교-1 (첨부)) 여름 캠프 계획.hwp"
    moved = move_into([reported], dest)
    assert moved == [dest / real.name]
    assert not real.exists() and (dest / real.name).exists()


def test_move_into_missing_file_still_fails(tmp_path):
    inbox = tmp_path / "_받는중"
    _touch(inbox / "다른.pdf")
    with pytest.raises(FileNotFoundError):
        move_into([inbox / "없는 파일.pdf"], tmp_path / "교무부" / "6월")


def test_move_into_retries_while_file_is_busy(tmp_path, monkeypatch):
    import upmu.files as files
    src = _touch(tmp_path / "_받는중" / "a.hwp")
    dest = tmp_path / "교무부" / "6월"
    real, tries = files.os.replace, []

    def busy_twice(a, b):
        tries.append(a)
        if len(tries) <= 2:
            raise PermissionError(32, "다른 프로세스가 파일을 사용 중")
        real(a, b)

    monkeypatch.setattr(files.os, "replace", busy_twice)
    monkeypatch.setattr(files.time, "sleep", lambda s: None)
    assert move_into([src], dest) == [dest / "a.hwp"]
    assert len(tries) == 3 and (dest / "a.hwp").exists()


def test_move_into_gives_up_after_busy_too_long(tmp_path, monkeypatch):
    import upmu.files as files
    src = _touch(tmp_path / "_받는중" / "a.hwp")

    def always_busy(a, b):
        raise PermissionError(32, "다른 프로세스가 파일을 사용 중")

    monkeypatch.setattr(files.os, "replace", always_busy)
    monkeypatch.setattr(files.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        move_into([src], tmp_path / "교무부" / "6월")
    assert src.exists()


def test_move_into_takes_files_saved_elsewhere(tmp_path):
    inbox, dest = tmp_path / "_받는중", tmp_path / "교무부" / "3월"
    good = _touch(inbox / "a.pdf")
    other = _touch(tmp_path / "바탕화면" / "b.pdf")
    assert saved_elsewhere([good, other], inbox) == tmp_path / "바탕화면"
    assert saved_elsewhere([good], inbox) is None
    moved = move_into([good, other], dest, inbox)
    assert sorted(p.name for p in moved) == ["a.pdf", "b.pdf"]
    assert not good.exists()
    assert other.exists()  # _받는중 밖(사용자의 다른 폴더)의 파일은 복사만 한다


def test_write_error_log_appends_traceback(tmp_path):
    from upmu.files import write_error_log
    for n in (1, 2):
        try:
            raise FileNotFoundError(2, f"없음{n}")
        except FileNotFoundError as e:
            path = write_error_log(tmp_path, e, datetime(2026, 12, 9, 13, n))
    text = path.read_text(encoding="utf-8-sig")
    assert path == tmp_path / "_작업" / "오류기록.txt"
    assert "2026-12-09 13:01" in text and "2026-12-09 13:02" in text
    assert "없음1" in text and "없음2" in text and "Traceback" in text


def test_count_saved():
    paths = [Path("(○○초등학교-1 (본문)) 가.pdf"), Path("(○○초등학교-1 (첨부)) 나.hwpx"), Path("(○○초등학교-1 (첨부)) 다.xlsx")]
    assert count_saved(paths) == (1, 3)


def test_set_aside_leftovers(tmp_path):
    inbox, work = tmp_path / "_받는중", tmp_path / "_작업"
    _touch(inbox / "a.pdf")
    _touch(inbox / "b.pdf")
    out = set_aside_leftovers(inbox, work, datetime(2026, 12, 9, 10, 30, 0))
    assert out == work / "남은파일" / "20261209-103000"
    assert sorted(p.name for p in out.iterdir()) == ["a.pdf", "b.pdf"]
    assert list(inbox.iterdir()) == []
    assert set_aside_leftovers(inbox, work, datetime(2026, 12, 9, 11, 0, 0)) is None


def test_set_aside_leftovers_missing_inbox(tmp_path):
    assert set_aside_leftovers(tmp_path / "없음", tmp_path / "_작업", datetime(2026, 12, 9)) is None


def test_report_aggregates_pages_per_month(tmp_path):
    recs = [
        BatchRecord("김○○", "2026-03", 1, 60, 50, 2, 47, 90, "done"),
        BatchRecord("김○○", "2026-03", 2, 60, 10, 0, 10, 15, "done"),
        BatchRecord("김○○", "2026-04", 0, 0, 0, 0, 0, 0, "empty"),
    ]
    path = tmp_path / "보고서.csv"
    write_report(recs, path)
    assert path.read_bytes()[:3] == b"\xef\xbb\xbf"
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["담당자", "월", "조회", "예상", "저장된 본문", "전체 파일", "차이", "메모"]
    assert rows[1] == ["김○○", "2026-03", "60", "58", "57", "105", "1", ""]
    assert rows[2][:7] == ["김○○", "2026-04", "0", "0", "0", "0", "0"]
