"""실행 입구. `python -m upmu`와 묶음의 `업무파악.exe`가 모두 여기로 들어온다."""
import os
import sys
from pathlib import Path

from upmu import selftest


def _ensure_streams() -> None:
    """창 프로그램으로 묶이면 sys.stdout·sys.stderr가 None이다. print·traceback이 죽지 않게 채운다."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def launch(argv: list[str]) -> int:
    _ensure_streams()
    if argv[:1] == ["--selftest"]:
        out = Path(argv[1]) if len(argv) > 1 else Path("selftest.txt")
        return 0 if selftest.run_selftest(out) else 1
    from upmu import app
    app.main()
    return 0
