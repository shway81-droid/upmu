"""공개 저장소(upmu-public)로 내보내기.

개발 저장소의 **커밋된 파일**(`git archive HEAD`)에서 `docs/superpowers/`를 뺀 것을 공개 저장소에 덮어쓰고,
개인정보 검사를 통과할 때만 `shway81-droid` 이름으로 커밋한다. 개발 기록은 공개 저장소에 들어가지 않는다.

실행: PYTHONUTF8=1 .venv/Scripts/python packaging/export_public.py [--public 폴더] [--version 판] [--roots 폴더]...
"""
import argparse
import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTHOR_NAME = "shway81-droid"
AUTHOR_EMAIL = "shway81-droid@users.noreply.github.com"
PRIVATE = ("docs/superpowers",)


def _privacy():
    spec = importlib.util.spec_from_file_location("_upmu_privacy", Path(__file__).with_name("privacy_check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ExportBlocked(Exception):
    def __init__(self, hits: int, reason: str = ""):
        super().__init__(reason or f"개인정보 검사에 걸린 곳 {hits}곳")
        self.hits = hits


class ExportRefused(Exception):
    """공개 폴더로 쓰면 안 되는 곳(개발 저장소, 그 상위, git이 아닌 비어 있지 않은 폴더)."""


def _check_target(dev_repo: Path, public_dir: Path) -> None:
    dev, pub = dev_repo.resolve(), public_dir.resolve()
    if pub == dev or pub in dev.parents:
        raise ExportRefused("공개 폴더가 개발 저장소이거나 그 상위 폴더입니다")
    if pub.exists() and not (pub / ".git").exists() and any(pub.iterdir()):
        raise ExportRefused("공개 폴더가 git 저장소가 아닌데 비어 있지 않습니다(안의 파일을 지우지 않으려고 멈춤)")


def _git(repo: Path, *args: str) -> bytes:
    r = subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} 실패: {r.stderr.decode('utf-8', 'ignore').strip()}")
    return r.stdout


def _clear(public_dir: Path) -> None:
    for child in public_dir.iterdir():
        if child.name == ".git":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def export(dev_repo: Path, public_dir: Path, version: str, terms: set[str]) -> str:
    dev_repo, public_dir = Path(dev_repo), Path(public_dir)
    if not terms:
        raise ExportBlocked(0, "검사 낱말이 0개입니다(작업 폴더에서 이름을 읽지 못함)")
    _check_target(dev_repo, public_dir)
    if not (public_dir / ".git").exists():
        public_dir.mkdir(parents=True, exist_ok=True)
        _git(public_dir, "init", "-q", "-b", "main")
    _clear(public_dir)
    archive = _git(dev_repo, "archive", "--format=tar", "HEAD")
    with tarfile.open(fileobj=io.BytesIO(archive), encoding="utf-8") as tar:
        tar.extractall(public_dir, filter="data")
    for rel in PRIVATE:
        shutil.rmtree(public_dir / rel, ignore_errors=True)
    hits = _privacy().scan_tree(public_dir, terms)
    if hits:
        raise ExportBlocked(len(hits))
    _git(public_dir, "add", "-A")
    if not _git(public_dir, "status", "--porcelain").strip():
        return _git(public_dir, "rev-parse", "HEAD").decode().strip()
    _git(public_dir, "-c", f"user.name={AUTHOR_NAME}", "-c", f"user.email={AUTHOR_EMAIL}",
         "commit", "-q", "-m", f"업무파악 {version}")
    return _git(public_dir, "rev-parse", "HEAD").decode().strip()


def _version() -> str:
    text = (ROOT / "upmu" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="공개 저장소로 내보내기")
    ap.add_argument("--public", type=Path, default=ROOT.parent / "upmu-public")
    ap.add_argument("--version", default=None)
    ap.add_argument("--roots", action="append", type=Path)
    args = ap.parse_args(argv)
    pc = _privacy()
    terms = pc.collect_terms(args.roots if args.roots else pc.default_roots())
    print(f"검사 낱말 {len(terms)}개")
    try:
        head = export(ROOT, args.public, args.version or _version(), terms)
    except ExportRefused as e:
        print("내보내지 않았습니다:", e)
        return 1
    except ExportBlocked as e:
        print("내보내지 않았습니다:", e)
        for rel, n in pc.scan_tree(args.public, terms)[:200]:
            print(f"  {rel}:{n}")
        return 1
    files = len(_git(args.public, "ls-files").splitlines())
    print(f"공개 커밋 {head[:7]}, 파일 {files}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
