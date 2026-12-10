"""설치 파일 만들기: 시험 → 묶기(PyInstaller) → 묶음 자가 점검 → 라이선스·안내문 → 설치 파일(Inno Setup) → SHA-256.

실행: PYTHONUTF8=1 .venv/Scripts/python packaging/build.py
"""
import ast
import base64
import hashlib
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
DIST = ROOT / "dist"
BUNDLE = DIST / "upmu"
EXE = BUNDLE / "업무파악.exe"
SELFTEST_OUT = DIST / "selftest.txt"
GUIDE_SRC = ROOT / "docs" / "사용안내" / "사용안내.src.html"
GUIDE_OUT = DIST / "upmu-guide.html"   # 설치 폴더에는 사용안내.html로 들어간다
ISS = PACKAGING / "upmu.iss"

# 함께 묶는 라이브러리와 라이선스 종류(licenses/README.txt에 적는다)
LICENSED = [("pypdf", "BSD-3-Clause"), ("pywin32", "PSF"), ("websocket-client", "Apache-2.0")]
_LICENSE_NAME = re.compile(r"(LICEN[CS]E|COPYING|NOTICE)", re.I)
_IMG = re.compile(r'src="(img/[^"]+\.png)"')


def version() -> str:
    text = (ROOT / "upmu" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def setup_name(ver: str) -> str:
    # GitHub 릴리스가 한글 파일 이름을 "_._0.1.0.exe"처럼 바꿔 버려 영문 이름을 쓴다
    return f"upmu-setup-{ver}.exe"


def find_iscc(candidates: list[Path] | None = None) -> Path | None:
    if candidates is None:
        env = os.environ
        candidates = [Path(env.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                      Path(env.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
                      Path(env.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe"]
    return next((Path(c) for c in candidates if Path(c).is_file()), None)


def collect_licenses(dest: Path) -> list[str]:
    """묶는 라이브러리와 파이썬의 라이선스 문서를 dest에 모은다. 라이선스 파일을 못 찾은 패키지 이름을 돌려준다."""
    dest.mkdir(parents=True, exist_ok=True)
    missing = []
    for name, _ in LICENSED:
        found = False
        try:
            dist = importlib.metadata.distribution(name)
            for f in dist.files or []:
                if _LICENSE_NAME.search(Path(f).name):
                    src = Path(dist.locate_file(f))
                    if src.is_file():
                        shutil.copyfile(src, dest / f"{name}-{Path(f).name}")
                        found = True
        except importlib.metadata.PackageNotFoundError:
            pass
        if not found:
            missing.append(name)
    py_license = Path(sys.base_prefix) / "LICENSE.txt"
    if py_license.exists():
        shutil.copyfile(py_license, dest / "python-LICENSE.txt")
    rows = [f"- {name}: {kind}" for name, kind in LICENSED] + ["- Python (Tcl/Tk 포함): PSF"]
    lines = ["업무파악 설치본에 함께 들어 있는 소프트웨어와 라이선스", "", *rows]
    (dest / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return missing


def inline_images(src: Path) -> str:
    """사용 안내 원본의 <img src="img/x.png">를 HTML 안에 넣어, 파일 하나로 열리게 한다."""
    src = Path(src)
    text = src.read_text(encoding="utf-8")

    def data_uri(m: re.Match) -> str:
        raw = (src.parent / m.group(1)).read_bytes()
        return 'src="data:image/png;base64,' + base64.b64encode(raw).decode("ascii") + '"'

    return _IMG.sub(data_uri, text)


def script_imports(paths: list[Path]) -> list[str]:
    """2단계 사본의 모듈 수준 import에서 최상위 모듈 이름을 모은다.

    사본은 실행 중에 파일에서 읽히므로 PyInstaller가 그 import를 보지 못한다. 이 목록을 hiddenimports로 준다.
    함수 안의 import(fitz/pypdf 갈래)는 넣지 않는다 — pypdf는 spec이 따로 넣고 fitz는 빼야 한다.
    """
    names = set()
    for path in paths:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return sorted(names)


def _fail(message: str) -> None:
    print("실패:", message)
    raise SystemExit(1)


def _run(args: list, what: str) -> None:
    print(f"== {what}")
    r = subprocess.run([str(a) for a in args], cwd=ROOT)
    if r.returncode != 0:
        _fail(f"{what} (종료 코드 {r.returncode})")


def run_tests() -> None:
    _run([sys.executable, "-m", "pytest", "-q"], "시험")


def run_pyinstaller() -> None:
    _run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
          "--distpath", DIST, "--workpath", ROOT / "build", PACKAGING / "upmu.spec"], "묶기(PyInstaller)")
    if not EXE.exists():
        _fail(f"{EXE.name}이 만들어지지 않았습니다")


def run_bundle_selftest() -> None:
    print("== 묶음 자가 점검")
    SELFTEST_OUT.unlink(missing_ok=True)
    r = subprocess.run([str(EXE), "--selftest", str(SELFTEST_OUT)],
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
    last = ""
    if SELFTEST_OUT.exists():
        lines = SELFTEST_OUT.read_text(encoding="utf-8-sig").splitlines()
        for ln in lines:
            if ln.startswith("FAIL"):
                print("  ", ln)
        last = lines[-1] if lines else ""
    if r.returncode != 0 or last != "결과: 통과":
        _fail(f"묶음 자가 점검 (종료 코드 {r.returncode}, {last or '결과 파일 없음'})")
    print("   결과: 통과")


def make_guide_doc() -> bool:
    if not GUIDE_SRC.exists():
        print("   (사용 안내 원본이 아직 없어 건너뜁니다)")
        return False
    GUIDE_OUT.write_text(inline_images(GUIDE_SRC), encoding="utf-8")
    return True


def run_iscc(ver: str) -> Path:
    iscc = find_iscc()
    if iscc is None:
        _fail("Inno Setup 6(ISCC.exe)을 찾지 못했습니다")
    _run([iscc, f"/DAppVersion={ver}", f"/DBundleDir={BUNDLE}", f"/DGuideHtml={GUIDE_OUT}",
          f"/O{DIST}", ISS], "설치 파일(Inno Setup)")
    out = DIST / setup_name(ver)
    if not out.exists():
        _fail(f"{out.name}이 만들어지지 않았습니다")
    return out


def write_sums(paths: list[Path]) -> None:
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in paths if p.exists()]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for ln in lines:
        print("  ", ln)


def main() -> None:
    ver = version()
    run_tests()
    run_pyinstaller()
    run_bundle_selftest()
    print("== 라이선스·사용 안내")
    missing = collect_licenses(BUNDLE / "licenses")
    if missing:
        print("   라이선스 파일을 못 찾음(README.txt 표로 대신):", ", ".join(missing))
    make_guide_doc()
    setup = run_iscc(ver)
    print("== 완료")
    write_sums([setup, GUIDE_OUT])


if __name__ == "__main__":
    main()
