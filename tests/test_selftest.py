import shutil
from pathlib import Path

from upmu.guide import runscript
from upmu.selftest import run_selftest


def _lines(out):
    return out.read_text(encoding="utf-8-sig").splitlines()


def test_selftest_passes_in_dev(tmp_path):
    out = tmp_path / "r.txt"
    assert run_selftest(out) is True
    lines = _lines(out)
    assert lines[-1] == "결과: 통과"
    assert not any(ln.startswith("FAIL") for ln in lines)


def test_selftest_writes_bom(tmp_path):
    out = tmp_path / "r.txt"
    run_selftest(out)
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


def test_selftest_fails_when_copy_missing(tmp_path):
    g = tmp_path / "guide"
    shutil.copytree(runscript.HERE, g)
    (g / "scripts" / "verify.py").unlink()
    out = tmp_path / "r.txt"
    assert run_selftest(out, g) is False
    text = out.read_text(encoding="utf-8-sig")
    assert "FAIL" in text and "verify.py" in text
    assert text.rstrip().endswith("결과: 실패")


def test_selftest_fails_when_copy_changed(tmp_path):
    g = tmp_path / "guide"
    shutil.copytree(runscript.HERE, g)
    with open(g / "assets" / "template.html", "a", encoding="utf-8") as f:
        f.write("\n<!-- 바뀜 -->\n")
    out = tmp_path / "r.txt"
    assert run_selftest(out, g) is False
    assert any(ln.startswith("FAIL") and "template.html" in ln for ln in _lines(out))


def test_selftest_passes_from_korean_path(tmp_path):
    g = tmp_path / "김○○" / "업무파악" / "guide"
    shutil.copytree(runscript.HERE, g)
    assert run_selftest(tmp_path / "r.txt", g) is True


def test_selftest_checks_runtime_com_modules():
    # pythoncom이 저장 창을 다룰 때 실행 중에 win32com을 부른다(묶음에서 빠져 실측 중 멈춤, 2026-12-10)
    from upmu import selftest
    assert {"pythoncom", "win32com.client", "win32process"} <= set(selftest.MODULES)


def test_selftest_fails_when_com_call_breaks(tmp_path):
    # 저장 창과 같은 방식(_Com: GetIDsOfNames + Invoke)으로 실제 COM을 불러 본다.
    # pythoncom은 한 번 불러 둔 win32com을 기억하므로 새 파이썬 프로세스에서 막고 확인한다.
    import subprocess
    import sys
    out = tmp_path / "r.txt"
    code = ("import sys; sys.modules['win32com'] = None; sys.modules['win32com.client'] = None; "
            "from pathlib import Path; from upmu.selftest import run_selftest; "
            f"sys.exit(0 if run_selftest(Path(r'{out}')) else 1)")
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent)
    assert r.returncode == 1
    assert any(ln.startswith("FAIL COM") for ln in _lines(out))


def test_selftest_com_call_ok_in_dev(tmp_path):
    out = tmp_path / "r.txt"
    run_selftest(out)
    assert any(ln.startswith("OK COM") for ln in _lines(out))


def test_selftest_checks_window_icon(tmp_path):
    out = tmp_path / "r.txt"
    run_selftest(out)
    assert "OK 창 아이콘 upmu.ico" in _lines(out)


def test_selftest_fails_when_window_icon_missing(tmp_path, monkeypatch):
    from upmu import config
    monkeypatch.setattr(config, "ICON", tmp_path / "없음.ico")
    out = tmp_path / "r.txt"
    assert run_selftest(out) is False
    assert any(ln.startswith("FAIL 창 아이콘") for ln in _lines(out))
