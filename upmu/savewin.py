"""WXSClient 저장 창 처리.

창 안의 웹 화면(Internet Explorer_Server)에서 HTML 문서를 얻어 요소 ID로 누른다.
좌표 클릭이나 다른 프로그램 메모리 쓰기는 하지 않는다. (점검 6번에서 실측한 방법)
"""
import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

import pythoncom
import win32con
import win32gui
import win32process

from upmu import config
from upmu.files import SaveMessage, parse_save_message


class SaveWindowNotOpened(Exception):
    """PC저장을 눌렀는데 저장 창이 뜨지 않았다."""


class SaveTimeout(Exception):
    """저장이 제한 시간 안에 끝나지 않았다."""


@dataclass
class SaveOutcome:
    message: SaveMessage
    seconds: float


TEXT_PROTOCOL_HINT = "크롬에 'WXSClient를 여시겠습니까?' 창이 떠 있으면 '항상 허용'을 체크하고 '열기'를 눌러 주십시오."
TEXT_PICK_FOLDER = ("폴더 찾아보기 창에서 작업 폴더 안의 '_받는중' 폴더를 고르고 확인을 눌러 주십시오. "
                    "(다른 곳에 저장해도 프로그램이 작업 폴더로 옮깁니다.)")

def read_save_folder(ini=None) -> str | None:
    """저장 창이 지금 기억하는 폴더([File] Recent). 없거나 못 읽으면 None. 끝날 때 되돌려 놓으려고 읽는다."""
    from pathlib import Path
    ini = Path(ini) if ini is not None else config.HXDATA_INI
    try:
        text = ini.read_bytes().decode("cp949")
    except (OSError, UnicodeDecodeError):
        return None
    section = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip().lower()
        elif section == "file" and "=" in s and s.split("=", 1)[0].strip().lower() == "recent":
            return s.split("=", 1)[1].strip() or None
    return None


def set_save_folder(folder, ini=None) -> bool:
    """저장 창이 기억하는 마지막 폴더([File] Recent, cp949)를 folder로 바꾼다.

    저장 창은 실행될 때 이 값을 읽어 폴더 찾아보기 창에서 그 폴더를 골라 둔다.
    그러면 사용자가 고를 필요 없이 확인만 누르면 된다. 못 바꾸면 False.
    """
    from pathlib import Path
    ini = Path(ini) if ini is not None else config.HXDATA_INI
    value = str(Path(folder)).rstrip("\\") + "\\"
    try:
        value.encode("cp949")
    except UnicodeEncodeError:
        return False
    try:
        old = ini.read_bytes().decode("cp949", errors="surrogateescape") if ini.exists() else ""
    except OSError:
        return False
    lines = old.splitlines()
    section = None
    start = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip().lower()
            if section == "file":
                start = i
        elif section == "file" and s.split("=", 1)[0].strip().lower() == "recent":
            lines[i] = f"Recent={value}"
            break
    else:
        if start is None:
            lines += ["[File]", f"Recent={value}"]
        else:
            lines.insert(start + 1, f"Recent={value}")
    try:
        ini.parent.mkdir(parents=True, exist_ok=True)
        ini.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp949", errors="surrogateescape"))
    except OSError:
        return False
    return True


_CONFIRM_JS = ("setTimeout(function(){var a=document.getElementsByTagName('a');"
               "for(var i=0;i<a.length;i++){if(a[i].className=='%s'){a[i].click();break;}}},50);")
_CLOSE_JS = "setTimeout(function(){var a=document.getElementsByTagName('a');if(a.length){a[0].click();}},50);"


# ── 창 찾기 ────────────────────────────────────────────────────────────

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _process_name(pid: int) -> str:
    h = _kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1]
        return ""
    finally:
        _kernel32.CloseHandle(h)


def _is_wxs(pid: int, cache: dict[int, bool]) -> bool:
    if pid not in cache:
        cache[pid] = _process_name(pid).lower() == config.SAVE_WIN["process"].lower()
    return cache[pid]


def _wxs_windows() -> list[int]:
    cache: dict[int, bool] = {}
    found: list[int] = []

    def cb(hwnd, _):
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if _is_wxs(pid, cache):
            found.append(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    return found


def wxs_running() -> bool:
    cache: dict[int, bool] = {}
    return any(_is_wxs(pid, cache) for pid in win32process.EnumProcesses())


def _children(hwnd: int, cls: str) -> list[int]:
    out: list[int] = []

    def cb(child, _):
        if win32gui.GetClassName(child) == cls:
            out.append(child)
        return True

    try:
        win32gui.EnumChildWindows(hwnd, cb, None)
    except win32gui.error:
        pass
    return out


_WM_HTML_GETOBJECT = win32gui.RegisterWindowMessage("WM_HTML_GETOBJECT")


class _Com:
    """IDispatch를 이름으로만 부른다.

    win32com의 감싸기는 형식 정보(IHTMLDocument2)를 따라가서 getElementById(IHTMLDocument3 쪽)를
    인자 없는 속성으로 잘못 만든다. 그래서 GetIDsOfNames + Invoke를 직접 쓴다.
    """

    def __init__(self, disp):
        self._d = disp

    def _invoke(self, name: str, flags: int, *args):
        dispid = self._d.GetIDsOfNames(name)
        out = self._d.Invoke(dispid, 0, flags, True, *args)
        return _Com(out) if type(out).__name__ == "PyIDispatch" else out

    def call(self, name: str, *args):
        return self._invoke(name, pythoncom.DISPATCH_METHOD, *args)

    def get(self, name: str):
        return self._invoke(name, pythoncom.DISPATCH_PROPERTYGET)

    def by_id(self, element_id: str):
        return self.call("getElementById", element_id)

    def run_js(self, code: str) -> None:
        self.get("parentWindow").call("execScript", code, "JavaScript")


def _html_document(ie_hwnd: int):
    try:
        _, lresult = win32gui.SendMessageTimeout(ie_hwnd, _WM_HTML_GETOBJECT, 0, 0,
                                                 win32con.SMTO_ABORTIFHUNG, 3000)
    except win32gui.error:
        return None
    if not lresult:
        return None
    try:
        return _Com(pythoncom.ObjectFromLresult(lresult, pythoncom.IID_IDispatch, 0))
    except pythoncom.com_error:
        return None


def _find_doc(element_id: str):
    """WXSClient 창 안의 웹 화면 가운데 element_id 요소가 있는 문서."""
    for top in _wxs_windows():
        for ie in _children(top, config.SAVE_WIN["ie_class"]):
            doc = _html_document(ie)
            if doc is None:
                continue
            try:
                if doc.by_id(element_id) is not None:
                    return doc
            except pythoncom.com_error:
                continue
    return None


def save_window_open(grace: float = 5.0) -> bool:
    """저장 창(옵션·폴더·결과)이 떠 있는가. 방금 닫는 중인 창은 grace초까지 기다려 본다.
    PC저장 전에 불러, 지난번에 남은 창의 글자를 새 저장 결과로 읽지 않게 한다."""
    pythoncom.CoInitialize()
    try:
        end = time.monotonic() + grace
        while True:
            busy = _folder_dialog() is not None or any(
                _find_doc(config.SAVE_WIN[k]) is not None for k in ("pdf", "message"))
            if not busy or time.monotonic() > end:
                return busy
            time.sleep(0.5)
    finally:
        pythoncom.CoUninitialize()


def _save_window_hwnd() -> int | None:
    """떠 있는 저장 창(폴더 찾아보기, 또는 옵션·결과 화면이 든 WXSClient 창)의 창 핸들."""
    folder = _folder_dialog()
    if folder is not None:
        return folder
    for top in _wxs_windows():
        if not win32gui.IsWindowVisible(top):
            continue
        for ie in _children(top, config.SAVE_WIN["ie_class"]):
            doc = _html_document(ie)
            try:
                if doc is not None and any(doc.by_id(config.SAVE_WIN[k]) is not None for k in ("pdf", "message")):
                    return top
            except pythoncom.com_error:
                continue
    return None


def bring_window_front(hwnd: int) -> bool:
    """창을 펴서 맨 위로 올린다. 다른 프로그램이 앞에 있어도 보이게 잠깐 '항상 위'로 올렸다 내린다."""
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW
        win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
        win32gui.SetWindowPos(hwnd, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass  # 앞 창 바꾸기를 Windows가 막아도 위로는 올라와 있다
        return True
    except win32gui.error:
        return False


def bring_save_window_front() -> bool:
    """남은 저장 창을 앞으로 꺼낸다. 없으면 False."""
    pythoncom.CoInitialize()
    try:
        hwnd = _save_window_hwnd()
        return hwnd is not None and bring_window_front(hwnd)
    finally:
        pythoncom.CoUninitialize()


def _folder_dialog() -> int | None:
    for top in _wxs_windows():
        if win32gui.GetClassName(top) == "#32770" and win32gui.IsWindowVisible(top) \
                and _children(top, config.SAVE_WIN["folder_tree_class"]):
            return top
    return None


# ── 저장 한 번 ─────────────────────────────────────────────────────────

def _checked(doc, element_id: str) -> bool:
    e = doc.by_id(element_id)
    return bool(e is not None and e.get("checked"))


def _set_options(doc) -> None:
    w = config.SAVE_WIN
    for eid in (w["body"], w["attach"]):
        if not _checked(doc, eid):
            doc.by_id(eid).call("click")
    doc.by_id(w["pdf"]).call("click")          # 매번 ODT로 돌아가므로 늘 누른다
    if not _checked(doc, w["name_format"]):
        doc.by_id(w["name_format"]).call("click")


def _wait(stop: threading.Event, seconds: float) -> None:
    if stop.wait(seconds):
        raise SaveTimeout("멈춤 요청")


def save_selected(first_in_run: bool, notify: Callable[[str], None], stop: threading.Event) -> SaveOutcome:
    """PC저장을 누른 직후에 부른다. 옵션 고르기 → 확인 → 폴더 확인 → 완료 대기 → 창 닫기."""
    pythoncom.CoInitialize()
    try:
        return _save(first_in_run, notify, stop)
    finally:
        pythoncom.CoUninitialize()


def _save(first_in_run: bool, notify, stop: threading.Event) -> SaveOutcome:
    t = config.TIMEOUTS
    poll = t["poll"]
    t0 = time.monotonic()

    # 1. 저장 창
    hinted = False
    while True:
        doc = _find_doc(config.SAVE_WIN["pdf"])
        if doc is not None:
            break
        waited = time.monotonic() - t0
        if waited > t["save_window_give_up"]:
            raise SaveWindowNotOpened()
        if waited > t["save_window_hint"] and not hinted:
            notify(TEXT_PROTOCOL_HINT)
            hinted = True
        _wait(stop, poll)
    time.sleep(0.5)  # 화면 스크립트가 다 읽히도록

    # 2. 옵션과 확인
    _set_options(doc)
    doc.run_js(_CONFIRM_JS % config.SAVE_WIN["confirm_class"])
    del doc

    # 3. 폴더 창 → 4. 결과 글자
    # 확인을 누른 뒤에는 멈춤 요청이 와도 이 묶음을 끝까지 받고 창을 닫는다(저장 창이 주인 없이 남지 않게).
    # 기다림의 끝은 save_batch 시간이 정한다.
    deadline = time.monotonic() + t["save_batch"]
    folder_handled = False
    message = SaveMessage([], False, False, [])
    while time.monotonic() < deadline:
        if not folder_handled:
            dlg = _folder_dialog()
            if dlg is not None:
                if first_in_run:
                    notify(TEXT_PICK_FOLDER)
                    while win32gui.IsWindow(dlg) and win32gui.IsWindowVisible(dlg):
                        if time.monotonic() > deadline:
                            raise SaveTimeout()
                        time.sleep(poll)
                else:
                    ok = win32gui.GetDlgItem(dlg, config.SAVE_WIN["folder_ok_id"])
                    win32gui.PostMessage(ok, win32con.BM_CLICK, 0, 0)
                folder_handled = True
        result = _find_doc(config.SAVE_WIN["message"])
        if result is not None:
            try:
                text = result.by_id(config.SAVE_WIN["message"]).get("innerText") or ""
            except pythoncom.com_error:
                text = ""
            message = parse_save_message(text)
            if message.done or message.cancelled:
                _close(result)
                break
            del result
        time.sleep(poll)
    else:
        raise SaveTimeout()
    return SaveOutcome(message, time.monotonic() - t0)


def _close(result_doc) -> None:
    try:
        result_doc.run_js(_CLOSE_JS)
    except pythoncom.com_error:
        pass
    end = time.monotonic() + 10
    while time.monotonic() < end and wxs_running():
        time.sleep(0.3)
