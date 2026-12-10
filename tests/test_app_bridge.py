import threading
import time

from upmu.app import UiBridge


def drain(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait())
    return out


def test_bridge_queues_calls_in_order():
    b = UiBridge()
    b.status("가")
    b.step(1, 4, "김○○", "3월")
    b.notify("나")
    assert drain(b.queue) == [("status", "가"), ("step", (1, 4, "김○○", "3월")), ("notify", "나")]


def _answer_later(b, ok):
    def go():
        time.sleep(0.2)
        b.answer(ok)
    threading.Thread(target=go, daemon=True).start()


def test_wait_user_blocks_until_answer():
    b = UiBridge()
    _answer_later(b, True)
    t0 = time.time()
    assert b.wait_user("다시 로그인해 주십시오") is True
    assert time.time() - t0 >= 0.15
    assert drain(b.queue) == [("ask", "다시 로그인해 주십시오")]


def test_wait_user_returns_false_once_stop_is_set():
    stop = threading.Event()
    b = UiBridge(stop)
    threading.Timer(0.2, stop.set).start()
    t0 = time.time()
    assert b.wait_user("다시 로그인해 주십시오") is False
    assert time.time() - t0 < 2


def test_wait_user_false_when_answered_no():
    b = UiBridge()
    _answer_later(b, False)
    assert b.wait_user("계속할까요") is False

