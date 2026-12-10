import hashlib
import re
import sys
from pathlib import Path

import pytest

import subprocess

from upmu.guide.runscript import load_module, no_console_window, run_script, script_path

GUIDE = Path(__file__).resolve().parent.parent / "upmu" / "guide"


def _script(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "s.py"
    p.write_text("import sys\nsys.stdout.reconfigure(encoding='utf-8')\n" + body, encoding="utf-8")
    return p


def test_copies_unchanged():
    lines = (GUIDE / "SOURCE.txt").read_text(encoding="utf-8").splitlines()
    pairs = [m.groups() for m in (re.match(r"^([0-9a-f]{64}) (\S+)$", ln) for ln in lines) if m]
    assert len(pairs) == 4
    for digest, rel in pairs:
        data = (GUIDE / rel).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == digest, rel


def test_run_script_without_stdout(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    log = tmp_path / "_작업" / "log.txt"
    r = run_script(script_path("extract"), ["--root", str(tmp_path)], log)
    assert "본문 0건" in r.output and r.code == 0
    assert sys.stdout is None and sys.stderr is None
    assert "본문 0건" in log.read_text(encoding="utf-8")


def test_run_script_returns_exit_code_and_lines(tmp_path):
    p = _script(tmp_path, "print('OK  가')\nprint('FAIL 나')\nsys.exit(1)\n")
    r = run_script(p, [], tmp_path / "log.txt")
    assert r.code == 1
    assert "FAIL 나" in r.output.splitlines()


def test_argv_passed_and_restored(tmp_path):
    before = list(sys.argv)
    p = _script(tmp_path, "def main():\n    print('|'.join(sys.argv[1:]))\nif __name__ == '__main__':\n    main()\n")
    r = run_script(p, ["--root", "x"], tmp_path / "log.txt")
    assert "--root|x" in r.output
    assert sys.argv == before


def test_patch_replaces_module_function(tmp_path):
    p = _script(tmp_path, "def word():\n    return 'old'\ndef main():\n    print(word())\n")

    def patch(mod):
        mod.word = lambda: "new"

    r = run_script(p, [], tmp_path / "log.txt", patch=patch)
    assert r.output.strip().splitlines()[-1] == "new"


def test_block_fitz_makes_import_fail(tmp_path):
    p = _script(tmp_path, "def main():\n    try:\n        import fitz\n        print('있음')\n"
                          "    except ImportError:\n        print('없음')\n")
    r = run_script(p, [], tmp_path / "log.txt", block_fitz=True)
    assert "없음" in r.output
    assert "fitz" not in sys.modules or sys.modules["fitz"] is not None


def test_other_errors_propagate(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    p = _script(tmp_path, "def main():\n    raise PermissionError('잠김')\n")
    with pytest.raises(PermissionError):
        run_script(p, [], tmp_path / "log.txt")
    assert sys.stdout is None


def test_load_module_gives_functions_without_main():
    mod = load_module(script_path("build_html"))
    steps = mod.flow_steps("3월 가 → 4월 나")
    assert [s["when"] for s in steps] == ["3월", "4월"]


def test_no_console_adds_flag(monkeypatch):
    seen = {}

    def fake_run(*a, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(a[0], 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    mod = load_module(script_path("verify"))
    no_console_window(mod)
    mod.subprocess.run(["node", "--check", "x.js"], capture_output=True, text=True)
    assert seen["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert seen["capture_output"] is True


def test_no_console_keeps_file_not_found(monkeypatch):
    def missing(*a, **kw):
        raise FileNotFoundError("node")

    monkeypatch.setattr(subprocess, "run", missing)
    mod = load_module(script_path("verify"))
    no_console_window(mod)
    with pytest.raises(FileNotFoundError):
        mod.subprocess.run(["node", "--check", "x.js"])
