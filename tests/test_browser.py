import functools
import http.server
import socket
import subprocess
import threading
import time

import pytest

from upmu.browser import (
    FrameGone, close_chrome, existing_port, find_chrome, find_frame, free_port, start_chrome, wait_debugger,
    wait_frame, wipe_private_data,
)

PROFILE = {}

KEY = "retrieveDocRegistRegstrList"

INDEX = ('<!doctype html><meta charset="utf-8"><div style="height:120px"></div>'
         '<iframe id="f" style="margin-left:80px;width:500px;height:400px" '
         'src="bms/retrieveDocRegistRegstrList.html"></iframe>')
LEDGER = """<!doctype html><meta charset="utf-8">
<input id="a"><div id="out"></div>
<button id="b" onclick="document.getElementById('out2').textContent=String(navigator.userActivation.isActive)">b</button>
<div id="out2"></div><div id="hid" style="display:none">h</div>
<button id="al" onclick="alert('문서를 선택해 주십시오.'); document.getElementById('out3').textContent='after'">al</button>
<button id="cf" onclick="document.getElementById('out3').textContent=String(confirm('지울까요?'))">cf</button>
<div id="out3"></div>
<script>
document.getElementById('a').addEventListener('change', e => { document.getElementById('out').textContent = e.target.value; });
</script>"""


def test_free_port_is_bindable():
    port = free_port()
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))


@pytest.fixture(scope="module")
def chrome_page(tmp_path_factory):
    chrome = find_chrome()
    if chrome is None:
        pytest.skip("크롬이 없습니다")
    root = tmp_path_factory.mktemp("site")
    (root / "bms").mkdir()
    (root / "index.html").write_text(INDEX, encoding="utf-8")
    (root / "bms" / "retrieveDocRegistRegstrList.html").write_text(LEDGER, encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    PROFILE["dir"] = tmp_path_factory.mktemp("profile")
    port = start_chrome(chrome, PROFILE["dir"], 20, headless=True,
                        url=f"http://127.0.0.1:{server.server_address[1]}/index.html")
    try:
        assert port is not None and wait_debugger(port, 20)
        deadline = time.time() + 20
        while find_frame(port, KEY) is None and time.time() < deadline:
            time.sleep(0.3)
        yield port
    finally:
        _close_browser(port)
        server.shutdown()


def _close_browser(port):
    import json as _json
    import urllib.request
    import websocket
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
            ws_url = _json.loads(r.read())["webSocketDebuggerUrl"]
        ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
        ws.send(_json.dumps({"id": 1, "method": "Browser.close"}))
        ws.close()
    except Exception:
        pass


@pytest.mark.chrome
def test_existing_port_finds_running_profile(chrome_page):
    assert existing_port(PROFILE["dir"]) == chrome_page


def test_existing_port_none_for_unused_or_stale_profile(tmp_path):
    assert existing_port(tmp_path) is None
    (tmp_path / "DevToolsActivePort").write_text(f"{free_port()}\n/devtools/browser/x\n", encoding="utf-8")
    assert existing_port(tmp_path) is None


@pytest.mark.chrome
def test_find_frame_by_url_key(chrome_page):
    fr = find_frame(chrome_page, KEY)
    assert fr is not None
    assert fr.evaluate("location.pathname").endswith("retrieveDocRegistRegstrList.html")
    assert fr.exists("#a") and not fr.exists("#nothing")
    assert fr.visible("#a") and not fr.visible("#hid")
    fr.close()


@pytest.mark.chrome
def test_set_value_fires_change(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.set_value("#a", "2026-03-01")
    assert fr.evaluate("document.getElementById('out').textContent") == "2026-03-01"
    fr.close()


@pytest.mark.chrome
def test_click_has_user_activation(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.click("#b")
    assert fr.evaluate("document.getElementById('out2').textContent") == "true"
    with pytest.raises(LookupError):
        fr.click("#nothing")
    fr.close()


@pytest.mark.chrome
def test_mouse_click_hits_element_inside_offset_frame(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.evaluate("document.getElementById('out2').textContent=''")
    fr.mouse_click("#b")
    assert fr.evaluate("document.getElementById('out2').textContent") == "true"
    with pytest.raises(LookupError):
        fr.mouse_click("#nothing")
    fr.close()


@pytest.mark.chrome
def test_alert_during_click_is_accepted_and_recorded(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.click("#al")
    assert fr.dialogs == [("alert", "문서를 선택해 주십시오.")]
    assert fr.evaluate("document.getElementById('out3').textContent") == "after"
    fr.close()


@pytest.mark.chrome
def test_confirm_during_click_is_dismissed(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.click("#cf")
    assert fr.dialogs == [("confirm", "지울까요?")]
    assert fr.evaluate("document.getElementById('out3').textContent") == "false"
    fr.close()


@pytest.mark.chrome
def test_reloaded_frame_raises_frame_gone(chrome_page):
    fr = find_frame(chrome_page, KEY)
    fr.evaluate("setTimeout(() => location.reload(), 10); 1")
    time.sleep(1.5)
    with pytest.raises(FrameGone):
        fr.evaluate("1")
    fr.close()
    again = find_frame(chrome_page, KEY)
    assert again is not None and again.evaluate("1+1") == 2
    again.close()


@pytest.mark.chrome
def test_wait_frame_gives_up_on_stop(chrome_page):
    stop = threading.Event()
    stop.set()
    t0 = time.time()
    assert wait_frame(chrome_page, "no-such-key", 30, stop) is None
    assert time.time() - t0 < 2


# ── 닫기와 흔적 지우기 ─────────────────────────────────────────────────

def _fake_profile(root):
    d = root / "Default"
    (d / "Cache" / "Cache_Data").mkdir(parents=True)
    (d / "Cache" / "Cache_Data" / "data_1").write_text("공문 목록", encoding="utf-8")
    (d / "Network").mkdir()
    (d / "Network" / "Cookies").write_text("login", encoding="utf-8")
    (d / "Local Storage").mkdir()
    (d / "History").write_text("visited", encoding="utf-8")
    (d / "Preferences").write_text('{"protocol_handler": {}}', encoding="utf-8")
    (d / "Secure Preferences").write_text("{}", encoding="utf-8")
    (root / "Local State").write_text("{}", encoding="utf-8")
    return d


def test_wipe_private_data_keeps_only_preferences(tmp_path):
    d = _fake_profile(tmp_path)
    assert wipe_private_data(tmp_path) == []
    assert sorted(p.name for p in d.iterdir()) == ["Preferences", "Secure Preferences"]
    assert (d / "Preferences").read_text(encoding="utf-8") == '{"protocol_handler": {}}'  # WXSClient '항상 허용'
    assert (tmp_path / "Local State").exists()


def test_wipe_private_data_without_profile(tmp_path):
    assert wipe_private_data(tmp_path / "없음") == []


def test_close_chrome_without_running_chrome_still_wipes(tmp_path):
    d = _fake_profile(tmp_path)
    (tmp_path / "DevToolsActivePort").write_text(f"{free_port()}\n/devtools/browser/x\n", encoding="utf-8")
    assert close_chrome(tmp_path, timeout=2) is True
    assert sorted(p.name for p in d.iterdir()) == ["Preferences", "Secure Preferences"]
    assert not (tmp_path / "DevToolsActivePort").exists()


@pytest.fixture
def cookie_site(tmp_path_factory):
    root = tmp_path_factory.mktemp("cookie-site")
    (root / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><script>'
        'document.cookie = "LOGIN=secret; max-age=86400; path=/"; localStorage.setItem("k", "v");'
        '</script>문서등록대장', encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/index.html"
    server.shutdown()


def _cookies(port):
    import json as _json
    import urllib.request
    import websocket
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
        ws_url = _json.loads(r.read())["webSocketDebuggerUrl"]
    ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
    try:
        ws.send(_json.dumps({"id": 1, "method": "Storage.getCookies"}))
        return [c["name"] for c in _json.loads(ws.recv())["result"]["cookies"]]
    finally:
        ws.close()


@pytest.mark.chrome
def test_close_chrome_closes_port_and_wipes_login(tmp_path, cookie_site):
    chrome = find_chrome()
    if chrome is None:
        pytest.skip("크롬이 없습니다")
    port = start_chrome(chrome, tmp_path, 20, headless=True, url=cookie_site)
    assert port is not None and wait_debugger(port, 20)
    deadline = time.time() + 20
    while "LOGIN" not in _cookies(port) and time.time() < deadline:
        time.sleep(0.3)
    assert "LOGIN" in _cookies(port)

    assert close_chrome(tmp_path) is True
    assert existing_port(tmp_path) is None
    with pytest.raises(OSError):  # 원격 조종 통로가 닫혔다
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    left = sorted(p.name for p in (tmp_path / "Default").iterdir())
    assert set(left) <= {"Preferences", "Secure Preferences"}

    # 다시 띄워도 로그인이 남아 있지 않다
    port = start_chrome(chrome, tmp_path, 20, headless=True)
    try:
        assert port is not None and wait_debugger(port, 20)
        assert "LOGIN" not in _cookies(port)
    finally:
        assert close_chrome(tmp_path) is True


@pytest.mark.chrome
def test_start_chrome_wipes_leftovers_before_launch(tmp_path):
    chrome = find_chrome()
    if chrome is None:
        pytest.skip("크롬이 없습니다")
    d = _fake_profile(tmp_path)  # 크롬을 직접 닫았거나 프로그램이 멈춰 남은 흔적
    port = start_chrome(chrome, tmp_path, 20, headless=True)
    try:
        assert port is not None
        # 크롬이 같은 이름의 새 파일을 만들 수는 있으나, 남아 있던 내용은 없어야 한다
        for rel, old in (("Network/Cookies", b"login"), ("History", b"visited")):
            p = d / rel
            assert not p.exists() or p.read_bytes() != old
        assert not (d / "Cache" / "Cache_Data" / "data_1").exists()
        assert (d / "Preferences").exists()
    finally:
        close_chrome(tmp_path)
