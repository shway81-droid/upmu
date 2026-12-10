"""upmu-pahak 스킬의 사본 스크립트를 프로그램 안에서 실행한다.

설치 파일에는 python.exe가 따로 없으므로 새 프로세스를 띄우지 않고 모듈로 읽어 main()을 부른다.
사본은 읽히자마자 sys.stdout.reconfigure(...)를 부른다. 창만 있는 프로그램에는 sys.stdout이 없으므로
읽기 전에 출력을 바꿔 둔다(reconfigure가 있는 TextIOWrapper).
"""
import importlib.util
import io
import itertools
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Callable

HERE = Path(__file__).resolve().parent
_counter = itertools.count()


@dataclass
class ScriptRun:
    output: str
    code: int


def script_path(name: str) -> Path:
    return HERE / "scripts" / f"{name}.py"


def _new_stream() -> io.TextIOWrapper:
    return io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)


def _text(stream: io.TextIOWrapper) -> str:
    stream.flush()
    return stream.buffer.getvalue().decode("utf-8", errors="replace")


def _import(path: Path) -> ModuleType:
    name = f"_upmu_script_{path.stem}_{next(_counter)}"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_module(path: Path) -> ModuleType:
    """읽기만 하고 main()은 부르지 않는다(사본 안의 함수를 시험에서 쓸 때)."""
    saved = sys.stdout
    sys.stdout = _new_stream()
    try:
        return _import(Path(path))
    finally:
        sys.stdout = saved


class _NoWindowSubprocess:
    """사본의 subprocess 자리에 끼운다. run만 콘솔 창 없이 부르고 나머지는 진짜 subprocess로 넘긴다."""

    def run(self, *args, **kwargs):
        kwargs.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
        return subprocess.run(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(subprocess, name)


def no_console_window(mod: ModuleType) -> None:
    """창 프로그램에서 사본이 콘솔 프로그램(node)을 부를 때 검은 창이 깜빡이지 않게 한다(사본은 고치지 않음)."""
    mod.subprocess = _NoWindowSubprocess()


_MISSING = object()


def run_script(path: Path, args: list[str], log: Path,
               patch: Callable[[ModuleType], None] | None = None,
               block_fitz: bool = False) -> ScriptRun:
    path = Path(path)
    out = _new_stream()
    saved = (sys.stdout, sys.stderr, sys.argv)
    saved_fitz = sys.modules.get("fitz", _MISSING)
    sys.stdout = sys.stderr = out
    sys.argv = [path.name, *args]
    if block_fitz:
        sys.modules["fitz"] = None  # import fitz → ImportError, 사본이 pypdf를 쓴다
    code = 0
    try:
        try:
            mod = _import(path)
            if patch is not None:
                patch(mod)
            mod.main()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.stdout, sys.stderr, sys.argv = saved
        if block_fitz:
            if saved_fitz is _MISSING:
                sys.modules.pop("fitz", None)
            else:
                sys.modules["fitz"] = saved_fitz
        text = _text(out)
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(text)
    return ScriptRun(text, code)
