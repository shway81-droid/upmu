"""공개 저장소로 내보내기(packaging/export_public.py). 진짜 git 저장소 두 개를 tmp에 만든다."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"_pkg_{name}", ROOT / "packaging" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ep = _load("export_public")
TERMS = {"김○○"}


def _git(repo, *args) -> str:
    r = subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
                       check=True, capture_output=True)
    return r.stdout.decode("utf-8").strip()


def _commit(repo, msg):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=dev", "-c", "user.email=dev@example.com", "commit", "-q", "-m", msg)


@pytest.fixture
def dev(tmp_path):
    repo = tmp_path / "dev"
    (repo / "docs" / "superpowers" / "specs").mkdir(parents=True)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "a.py").write_text("print('a')\n", encoding="utf-8")
    (repo / "docs" / "superpowers" / "specs" / "x.md").write_text("설계\n", encoding="utf-8")
    (repo / "docs" / "안내.md").write_text("안내\n", encoding="utf-8")
    _commit(repo, "first")
    return repo


def _count(pub):
    return int(_git(pub, "rev-list", "--count", "HEAD"))


def test_export_never_includes_superpowers(dev, tmp_path):
    pub = tmp_path / "pub"
    ep.export(dev, pub, "0.1.0", TERMS)
    assert (pub / "a.py").exists() and (pub / "docs" / "안내.md").exists()
    assert not (pub / "docs" / "superpowers").exists()
    assert "superpowers" not in _git(pub, "log", "--all", "--name-only", "--format=")


def test_export_commit_author_is_handle(dev, tmp_path):
    pub = tmp_path / "pub"
    head = ep.export(dev, pub, "0.1.0", TERMS)
    assert _git(pub, "log", "-1", "--format=%an <%ae>") == "shway81-droid <shway81-droid@users.noreply.github.com>"
    assert _git(pub, "log", "-1", "--format=%s") == "업무파악 0.1.0"
    assert _git(pub, "rev-parse", "HEAD") == head
    assert _git(pub, "branch", "--show-current") == "main"


def test_export_mirrors_deletions(dev, tmp_path):
    pub = tmp_path / "pub"
    ep.export(dev, pub, "0.1.0", TERMS)
    (dev / "a.py").unlink()
    (dev / "b.py").write_text("print('b')\n", encoding="utf-8")
    _commit(dev, "second")
    ep.export(dev, pub, "0.1.1", TERMS)
    assert (pub / "b.py").exists() and not (pub / "a.py").exists()
    assert _count(pub) == 2


def test_export_ignores_uncommitted(dev, tmp_path):
    (dev / "draft.py").write_text("x\n", encoding="utf-8")
    pub = tmp_path / "pub"
    ep.export(dev, pub, "0.1.0", TERMS)
    assert not (pub / "draft.py").exists()


def test_export_blocked_on_hit(dev, tmp_path):
    pub = tmp_path / "pub"
    ep.export(dev, pub, "0.1.0", TERMS)
    (dev / "c.py").write_text("# 담당 김 ○○\n", encoding="utf-8")
    _commit(dev, "leak")
    with pytest.raises(ep.ExportBlocked) as e:
        ep.export(dev, pub, "0.1.1", TERMS)
    assert e.value.hits == 1
    assert _count(pub) == 1


def test_export_blocked_without_terms(dev, tmp_path):
    with pytest.raises(ep.ExportBlocked):
        ep.export(dev, tmp_path / "pub", "0.1.0", set())


def test_export_twice_without_change_makes_no_commit(dev, tmp_path):
    pub = tmp_path / "pub"
    first = ep.export(dev, pub, "0.1.0", TERMS)
    assert ep.export(dev, pub, "0.1.0", TERMS) == first
    assert _count(pub) == 1


def test_export_refuses_non_empty_folder_without_git(dev, tmp_path):
    other = tmp_path / "바탕화면"
    (other / "작업").mkdir(parents=True)
    (other / "메모.txt").write_text("중요", encoding="utf-8")
    with pytest.raises(ep.ExportRefused):
        ep.export(dev, other, "0.1.0", TERMS)
    assert (other / "메모.txt").exists() and (other / "작업").exists() and not (other / ".git").exists()


def test_export_refuses_dev_repo_or_its_parent(dev, tmp_path):
    for target in (dev, dev.parent):
        with pytest.raises(ep.ExportRefused):
            ep.export(dev, target, "0.1.0", TERMS)
    assert (dev / "a.py").exists()


def test_export_into_empty_new_folder_is_fine(dev, tmp_path):
    empty = tmp_path / "빈폴더"
    empty.mkdir()
    ep.export(dev, empty, "0.1.0", TERMS)
    assert (empty / "a.py").exists()
