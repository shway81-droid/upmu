import sys
import traceback

from upmu import selftest
from upmu.launch import launch


def test_launch_gives_streams_when_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert launch(["--selftest", str(tmp_path / "r.txt")]) == 0
    print("ok")
    traceback.print_stack()  # 창 프로그램에서도 죽지 않아야 한다
    assert sys.stdout is not None and sys.stderr is not None


def test_launch_selftest_failure_code(monkeypatch, tmp_path):
    monkeypatch.setattr(selftest, "run_selftest", lambda out, guide_dir=None: False)
    assert launch(["--selftest", str(tmp_path / "r.txt")]) == 1


def test_launch_without_args_opens_window(monkeypatch):
    opened = []
    import upmu.app
    monkeypatch.setattr(upmu.app, "main", lambda: opened.append(True))
    assert launch([]) == 0 and opened == [True]
