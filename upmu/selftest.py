"""묶음 자가 점검(`업무파악.exe --selftest 결과파일`).

설치 파일을 만들 때 묶음에 빠진 파일·모듈이 없는지 창 없이 확인한다.
결과 파일에는 줄마다 `OK 항목` 또는 `FAIL 항목 이유`, 마지막 줄에 `결과: 통과`/`결과: 실패`를 적는다.
"""
import hashlib
import importlib
import re
from pathlib import Path

from upmu.guide import runscript

MODULES = ("pypdf", "win32gui", "win32con", "win32process", "pythoncom", "win32com.client", "websocket", "tkinter")
SCRIPTS = ("extract", "build_html", "verify")
_SOURCE_LINE = re.compile(r"^([0-9a-f]{64}) (\S+)$")


def _check_copies(guide_dir: Path) -> list[tuple[bool, str]]:
    source = guide_dir / "SOURCE.txt"
    if not source.exists():
        return [(False, "SOURCE.txt 없음")]
    out = []
    for line in source.read_text(encoding="utf-8").splitlines():
        m = _SOURCE_LINE.match(line)
        if not m:
            continue
        digest, rel = m.groups()
        path = guide_dir / rel
        if not path.exists():
            out.append((False, f"{rel} 없음"))
        elif hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest:
            out.append((False, f"{rel} 내용이 다름"))
        else:
            out.append((True, rel))
    if not out:
        out.append((False, "SOURCE.txt에 해시 없음"))
    return out


def _check_modules() -> list[tuple[bool, str]]:
    out = []
    for name in MODULES:
        try:
            importlib.import_module(name)
            out.append((True, f"모듈 {name}"))
        except Exception as e:  # 묶음에 빠진 모듈은 무엇이든 실패로 적는다
            out.append((False, f"모듈 {name} {type(e).__name__}: {e}"))
    return out


def _check_com() -> list[tuple[bool, str]]:
    """저장 창을 다루는 방식(_Com: GetIDsOfNames + Invoke)으로 실제 COM을 불러 본다.

    pythoncom은 인자가 있는 Invoke 때 실행 중에 win32com.client를 부른다. 묶음에서 빠지면 내려받기 도중에 멈춘다.
    """
    try:
        import pythoncom
        from upmu.savewin import _Com
        disp = pythoncom.CoCreateInstance("Scripting.Dictionary", None,
                                          pythoncom.CLSCTX_INPROC_SERVER, pythoncom.IID_IDispatch)
        d = _Com(disp)
        d.call("Add", "k", "v")
        count = d.get("Count")
        return [(count == 1, "COM 호출(저장 창 방식)" + ("" if count == 1 else f" 결과 {count}"))]
    except Exception as e:
        return [(False, f"COM 호출 {type(e).__name__}: {e}")]


def _check_scripts(guide_dir: Path) -> list[tuple[bool, str]]:
    out = []
    for name in SCRIPTS:
        path = guide_dir / "scripts" / f"{name}.py"
        try:
            runscript.load_module(path)
            out.append((True, f"읽기 {name}.py"))
        except BaseException as e:  # 사본이 SystemExit를 던져도 점검은 계속한다
            out.append((False, f"읽기 {name}.py {type(e).__name__}: {e}"))
    return out


def _check_icon() -> list[tuple[bool, str]]:
    from upmu import config
    ok = config.ICON.exists()
    return [(ok, "창 아이콘 upmu.ico" + ("" if ok else " 없음"))]


def run_selftest(out: Path, guide_dir: Path | None = None) -> bool:
    guide_dir = Path(guide_dir) if guide_dir is not None else runscript.HERE
    checks = (_check_copies(guide_dir) + _check_modules() + _check_com() + _check_scripts(guide_dir)
              + _check_icon())
    ok = all(passed for passed, _ in checks)
    lines = [("OK " if passed else "FAIL ") + text for passed, text in checks]
    lines.append("결과: 통과" if ok else "결과: 실패")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return ok
