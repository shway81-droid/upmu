"""크롬을 전용 프로필로 띄우고, 디버깅 프로토콜로 문서등록대장 frame을 다룬다.

로그인은 사람이 한다. 이 모듈은 로그인된 화면을 찾아 값을 넣고 누르기만 한다.
다 쓰면 close_chrome으로 크롬을 닫고 로그인 흔적을 지운다.
"""
import itertools
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import winreg
from pathlib import Path
from typing import Any

import websocket


class FrameGone(Exception):
    """frame이 사라졌거나 다시 읽혀 예전 핸들을 쓸 수 없다(로그아웃 포함)."""


# ── 크롬 실행 ───────────────────────────────────────────────────────────

def find_chrome() -> Path | None:
    rel = Path("Google") / "Chrome" / "Application" / "chrome.exe"
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base and (Path(base) / rel).exists():
            return Path(base) / rel
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key) as k:
                value, _ = winreg.QueryValueEx(k, None)
                if value and Path(value).exists():
                    return Path(value)
        except OSError:
            continue
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def launch_chrome(chrome: Path, profile: Path, port: int, headless: bool = False,
                  url: str = "about:blank") -> subprocess.Popen:
    Path(profile).mkdir(parents=True, exist_ok=True)
    args = [
        str(chrome),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if headless:
        args.append("--headless=new")
    args.append(url)
    return subprocess.Popen(args)


def _http_json(port: int, path: str, timeout: float = 3) -> Any:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def existing_port(profile: Path) -> int | None:
    """이 프로필로 이미 떠 있는 크롬의 디버깅 포트. 같은 프로필로 크롬을 또 띄우면 새 포트가 열리지 않는다."""
    try:
        first = (Path(profile) / "DevToolsActivePort").read_text(encoding="utf-8").splitlines()[0]
        port = int(first.strip())
    except (OSError, ValueError, IndexError):
        return None
    try:
        _http_json(port, "/json/version", timeout=1)
    except OSError:
        return None  # 크롬이 닫힌 뒤 남은 파일
    return port


def start_chrome(chrome: Path, profile: Path, timeout: float = 30, headless: bool = False,
                 url: str = "about:blank") -> int | None:
    """이 프로필의 크롬이 떠 있으면 그 포트를, 아니면 새로 띄워(포트는 크롬이 고름) 그 포트를 돌려준다.

    새로 띄울 때는 지난번에 남은 로그인 흔적을 먼저 지운다(크롬을 직접 닫았거나 프로그램이 멈췄던 경우).
    """
    port = existing_port(profile)
    if port is not None:
        return port
    stale = Path(profile) / "DevToolsActivePort"
    if stale.exists():
        stale.unlink()
    wipe_private_data(profile)
    launch_chrome(chrome, profile, 0, headless=headless, url=url)
    deadline = time.time() + timeout
    while time.time() < deadline:
        port = existing_port(profile)
        if port is not None:
            return port
        time.sleep(0.3)
    return None


# ── 닫기와 흔적 지우기 ─────────────────────────────────────────────────
# 크롬은 원격 조종 통로(디버깅 포트)를 연 채로 떠 있다. 같은 PC의 다른 프로그램이 이 통로로 로그인된 화면을
# 읽거나 로그인 정보를 꺼낼 수 있으므로, 다 쓰면 닫고 로그인 정보·임시 저장 화면(공문 목록)을 지운다.

# 프로필 안에서 남기는 것. 'WXSClient 항상 허용'이 Preferences에 있다. 나머지(쿠키·캐시·방문 기록·
# 저장소 등)는 모두 지운다. 크롬 판마다 폴더 이름이 달라('Local Storage'/'LocalStorage' 등) 남길 것만 적는다.
KEEP_IN_PROFILE = {"Preferences", "Secure Preferences"}


def wipe_private_data(profile: Path) -> list[str]:
    """크롬이 꺼진 뒤에 부른다. Default 폴더에서 KEEP_IN_PROFILE 말고 모두 지운다. 지우지 못한 이름을 돌려준다."""
    base = Path(profile) / "Default"
    if not base.is_dir():
        return []
    failed = []
    for p in base.iterdir():
        if p.name in KEEP_IN_PROFILE:
            continue
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
        except OSError:
            failed.append(p.name)
    return failed


def close_chrome(profile: Path, timeout: float = 20) -> bool:
    """이 프로필로 떠 있는 크롬이 있으면 쿠키를 지우고 닫는다. 꺼지면 프로필의 로그인 흔적도 지운다.

    크롬이 꺼지고 흔적까지 다 지웠으면 True. 크롬이 안 꺼졌거나 못 지운 파일이 있으면 False.
    """
    port = existing_port(profile)
    if port is not None:
        try:
            cdp = _Cdp(_http_json(port, "/json/version")["webSocketDebuggerUrl"])
        except (OSError, KeyError, ValueError, websocket.WebSocketException):
            cdp = None
        if cdp is not None:
            try:
                cdp.call("Storage.clearCookies")  # 꺼지면서 쿠키를 파일에 쓰기 전에 비운다
            except (FrameGone, _CdpError):
                pass
            try:
                cdp.call("Browser.close")
            except (FrameGone, _CdpError):
                pass  # 닫히면서 연결이 먼저 끊길 수 있다
            cdp.close()
        deadline = time.time() + timeout
        while existing_port(profile) is not None:
            if time.time() > deadline:
                return False
            time.sleep(0.3)
    # 디버깅 통로가 닫혀도 크롬의 다른 프로세스가 파일을 잠시 쥐고 있을 수 있다(Windows). 조금씩 다시 시도한다.
    deadline = time.time() + timeout
    while True:
        failed = wipe_private_data(profile)
        if not failed or time.time() > deadline:
            break
        time.sleep(0.5)
    try:
        (Path(profile) / "DevToolsActivePort").unlink(missing_ok=True)
    except OSError:
        pass
    return not failed


def wait_debugger(port: int, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            _http_json(port, "/json/version", timeout=1)
            return True
        except OSError:
            time.sleep(0.3)
    return False


# ── 디버깅 프로토콜 연결 ─────────────────────────────────────────────────

class _Cdp:
    def __init__(self, ws_url: str):
        self._ws = websocket.create_connection(ws_url, timeout=30, suppress_origin=True)
        self._ids = itertools.count(1)
        self.events: list[dict] = []
        self.dialogs: list[tuple[str, str]] = []

    def call(self, method: str, **params) -> dict:
        msg_id = next(self._ids)
        try:
            self._ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
            while True:
                msg = json.loads(self._ws.recv())
                if msg.get("id") == msg_id:
                    if "error" in msg:
                        raise _CdpError(msg["error"].get("message", ""))
                    return msg.get("result", {})
                if msg.get("method") == "Page.javascriptDialogOpening":
                    self._answer_dialog(msg["params"])
                elif "method" in msg:
                    self.events.append(msg)
        except (websocket.WebSocketException, OSError) as e:
            raise FrameGone(f"브라우저 연결이 끊겼습니다: {e}") from e

    def _answer_dialog(self, params: dict) -> None:
        """알림창이 뜨면 화면 스크립트가 멈추므로 바로 닫는다. 알림(alert)은 확인, 그 밖은 취소."""
        kind = params.get("type", "")
        self.dialogs.append((kind, params.get("message", "")))
        self._ws.send(json.dumps({"id": next(self._ids), "method": "Page.handleJavaScriptDialog",
                                  "params": {"accept": kind == "alert"}}))

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


class _CdpError(Exception):
    pass


class FrameHandle:
    def __init__(self, cdp: _Cdp, frame_id: str):
        self._cdp = cdp
        self._frame_id = frame_id
        self._context_id = self._find_context()

    @property
    def dialogs(self) -> list[tuple[str, str]]:
        """지금까지 닫은 알림창 (종류, 문구)."""
        return self._cdp.dialogs

    def _find_context(self) -> int:
        self._cdp.events.clear()
        self._cdp.call("Page.enable")  # 알림창 소식을 받으려면 필요
        self._cdp.call("Runtime.enable")
        for ev in self._cdp.events:
            if ev.get("method") != "Runtime.executionContextCreated":
                continue
            ctx = ev["params"]["context"]
            aux = ctx.get("auxData", {})
            if aux.get("frameId") == self._frame_id and aux.get("isDefault"):
                return ctx["id"]
        raise FrameGone("frame의 실행 문맥을 찾지 못했습니다.")

    def evaluate(self, expr: str, user_gesture: bool = False) -> Any:
        try:
            res = self._cdp.call(
                "Runtime.evaluate", expression=expr, contextId=self._context_id,
                returnByValue=True, awaitPromise=True, userGesture=user_gesture,
            )
        except _CdpError as e:
            raise FrameGone(str(e)) from e
        if "exceptionDetails" in res:
            details = res["exceptionDetails"]
            text = details.get("exception", {}).get("description") or details.get("text", "")
            raise RuntimeError(f"화면 스크립트 오류: {text}")
        return res.get("result", {}).get("value")

    def click(self, selector: str) -> None:
        sel = json.dumps(selector)
        ok = self.evaluate(
            f"(() => {{ const e = document.querySelector({sel}); if (!e) return false; e.click(); return true; }})()",
            user_gesture=True,
        )
        if not ok:
            raise LookupError(selector)

    def mouse_click(self, selector: str) -> None:
        """크롬에 실제 마우스 신호를 보낸다. 외부 앱 열기처럼 '사람의 클릭'이 필요한 곳에 쓴다.

        좌표는 요소 가운데. frame 안의 좌표에 바깥 frame들의 위치를 더해 탭 기준으로 바꾼다.
        """
        sel = json.dumps(selector)
        pos = self.evaluate(f"""(() => {{ const e = document.querySelector({sel}); if (!e) return null;
            e.scrollIntoView({{block: 'center', inline: 'center'}});
            const r = e.getBoundingClientRect();
            let x = r.left + r.width / 2, y = r.top + r.height / 2, w = window;
            while (w.frameElement) {{
                const f = w.frameElement.getBoundingClientRect();
                x += f.left + w.frameElement.clientLeft; y += f.top + w.frameElement.clientTop;
                w = w.parent;
            }}
            return [x, y]; }})()""")
        if not pos:
            raise LookupError(selector)
        x, y = pos
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            try:
                self._cdp.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left",
                               clickCount=0 if kind == "mouseMoved" else 1)
            except _CdpError as e:
                raise FrameGone(str(e)) from e

    def set_value(self, selector: str, value: str) -> None:
        sel, val = json.dumps(selector), json.dumps(value)
        ok = self.evaluate(
            f"""(() => {{ const e = document.querySelector({sel}); if (!e) return false;
                e.value = {val};
                e.dispatchEvent(new Event('input', {{bubbles: true}}));
                e.dispatchEvent(new Event('change', {{bubbles: true}}));
                return true; }})()"""
        )
        if not ok:
            raise LookupError(selector)

    def exists(self, selector: str) -> bool:
        return bool(self.evaluate(f"!!document.querySelector({json.dumps(selector)})"))

    def visible(self, selector: str) -> bool:
        sel = json.dumps(selector)
        return bool(self.evaluate(f"(() => {{ const e = document.querySelector({sel}); return !!e && e.offsetParent !== null; }})()"))

    def text(self) -> str:
        return self.evaluate("document.body ? document.body.innerText : ''") or ""

    def close(self) -> None:
        self._cdp.close()


def _find_in_tree(tree: dict, url_key: str) -> str | None:
    frame = tree.get("frame", {})
    if url_key in frame.get("url", ""):
        return frame["id"]
    for child in tree.get("childFrames", []) or []:
        found = _find_in_tree(child, url_key)
        if found:
            return found
    return None


def find_frame(port: int, url_key: str) -> FrameHandle | None:
    try:
        targets = _http_json(port, "/json/list")
    except OSError:
        return None
    for t in targets:
        if t.get("type") not in ("page", "iframe") or not t.get("webSocketDebuggerUrl"):
            continue
        if t.get("type") == "iframe" and url_key not in t.get("url", ""):
            continue
        try:
            cdp = _Cdp(t["webSocketDebuggerUrl"])
        except (websocket.WebSocketException, OSError):
            continue
        try:
            tree = cdp.call("Page.getFrameTree")["frameTree"]
            frame_id = _find_in_tree(tree, url_key)
            if frame_id:
                return FrameHandle(cdp, frame_id)
        except (FrameGone, _CdpError, KeyError):
            pass
        cdp.close()
    return None


def wait_frame(port: int, url_key: str, timeout: float, stop: threading.Event) -> FrameHandle | None:
    deadline = time.time() + timeout
    while not stop.is_set() and time.time() < deadline:
        fr = find_frame(port, url_key)
        if fr is not None:
            return fr
        stop.wait(1.0)
    return None
