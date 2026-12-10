"""학년도 칸: 분장표에서 찾은 학년도로 정한다(실제 Tk 창, 화면에는 띄우지 않음)."""
import tkinter as tk

import pytest

from upmu.app import App


@pytest.fixture(scope="module")
def tk_root():
    # Tk()를 여러 번 새로 만들면 Windows에서 가끔 'tcl_findLibrary' 오류가 나서 하나만 쓴다
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def app(tk_root):
    win = tk.Toplevel(tk_root)
    win.withdraw()
    a = App(win)
    yield a
    win.destroy()


def test_year_box_waits_for_folder(app):
    assert str(app.year_box.cget("state")) == "disabled"
    assert "폴더" in app.year_note.cget("text")


def test_one_year_is_set_and_locked(app):
    app._apply_years([2025])
    assert app.year.get() == "2025"
    assert str(app.year_box.cget("state")) == "disabled"
    assert "분장표" in app.year_note.cget("text")


def test_two_years_can_be_chosen(app):
    app._apply_years([2025, 2026])
    assert list(app.year_box.cget("values")) == ["2025", "2026"]
    assert str(app.year_box.cget("state")) == "readonly"
    assert "골라" in app.year_note.cget("text")


def test_no_year_falls_back_to_today_and_can_be_chosen(app):
    app._apply_years([])
    assert len(app.year_box.cget("values")) == 3
    assert str(app.year_box.cget("state")) == "readonly"
    assert "날짜" in app.year_note.cget("text")


def test_window_uses_upmu_icon(tk_root, monkeypatch):
    from upmu import config
    assert config.ICON.read_bytes()[:4] == b"\x00\x00\x01\x00"   # .ico 머리
    win = tk.Toplevel(tk_root)
    win.withdraw()
    calls = []
    monkeypatch.setattr(win, "iconbitmap", lambda *a, **k: calls.append((a, k)), raising=False)
    App(win)
    win.destroy()
    assert calls == [((), {"default": str(config.ICON)})]
