"""남은 저장 창을 앞으로 꺼내기: 진짜 창(tkinter Toplevel)을 다른 창 뒤에 두고 꺼내 본다."""
import tkinter as tk

import win32gui

from upmu import savewin


def _hwnd(w) -> int:
    w.update()
    return win32gui.GetParent(w.winfo_id()) or w.winfo_id()


def test_bring_window_front_raises_hidden_and_minimized_window(monkeypatch):
    root = tk.Tk()
    try:
        save = tk.Toplevel(root)
        save.title("저장 창 대역")
        cover = tk.Toplevel(root)
        cover.title("가리는 창")
        save.iconify()
        h = _hwnd(save)
        monkeypatch.setattr(savewin, "_save_window_hwnd", lambda: h)
        assert savewin.bring_save_window_front() is True
        root.update()
        assert not win32gui.IsIconic(h)
        assert win32gui.IsWindowVisible(h)
    finally:
        root.destroy()


def test_bring_window_front_without_window_is_false(monkeypatch):
    monkeypatch.setattr(savewin, "_save_window_hwnd", lambda: None)
    assert savewin.bring_save_window_front() is False
