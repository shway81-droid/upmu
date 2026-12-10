"""실행 입구. `python -m upmu`와 묶음의 `업무파악.exe`가 모두 여기로 들어온다."""
import os
import sys
from pathlib import Path

from upmu import selftest


# 창 프로그램에서 화면 쪽(Tk 콜백) 오류가 사라지지 않게 남기는 곳. 작업 중 오류는 작업 폴더의 _작업\오류기록.txt.
WINDOW_ERROR_LOG = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "upmu-pahak" / "오류기록.txt"


class _LazyLog:
    """처음 쓸 때만 파일을 연다(오류가 없으면 파일도 없다). 메모장에서 읽히게 UTF-8 BOM."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._f = None

    def _open(self):
        if self._f is None:
            from datetime import datetime
            from upmu import __version__
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.path.exists()
            self._f = open(self.path, "a", encoding="utf-8-sig" if new else "utf-8")
            self._f.write(f"\n=== 업무파악 {__version__} {datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
        return self._f

    def write(self, s: str) -> int:
        try:
            n = self._open().write(s)
            self._f.flush()
            return n
        except OSError:
            return len(s)

    def flush(self) -> None:
        if self._f is not None:
            self._f.flush()

    def isatty(self) -> bool:
        return False


def _ensure_streams() -> None:
    """창 프로그램으로 묶이면 sys.stdout·sys.stderr가 None이다. print·traceback이 죽지 않게 채운다.
    stderr는 사용자가 보낼 수 있게 WINDOW_ERROR_LOG(LOCALAPPDATA 아래 upmu-pahak 폴더의 오류기록.txt)로 보낸다."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = _LazyLog(WINDOW_ERROR_LOG)


def launch(argv: list[str]) -> int:
    _ensure_streams()
    if argv[:1] == ["--selftest"]:
        out = Path(argv[1]) if len(argv) > 1 else Path("selftest.txt")
        return 0 if selftest.run_selftest(out) else 1
    from upmu import app
    app.main()
    return 0
