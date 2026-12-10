"""공개 전 개인정보 검사(packaging/privacy_check.py). 이름은 모두 ○○ 표기만 쓴다."""
import importlib.util
import json
import subprocess
from pathlib import Path

from upmu.bunjang import RosterRow, write_roster

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"_pkg_{name}", ROOT / "packaging" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pc = _load("privacy_check")


def _work(tmp_path, person="김○○", duty_person="이○○", drafter="박○○", school="△△초"):
    w = tmp_path / "업무파악예시"
    (w / "_작업").mkdir(parents=True)
    write_roster([RosterRow(person, "교무부", "교무부", "x")], w / "담당자.csv")
    (w / "_작업" / "분장표.json").write_text(
        json.dumps([{"dept": "교무부", "team": "", "person": duty_person, "task": "x"}], ensure_ascii=False),
        encoding="utf-8")
    (w / "_작업" / "docs.json").write_text(
        json.dumps({"meta": {"school": school}, "docs": [{"drafter": drafter}]}, ensure_ascii=False),
        encoding="utf-8")
    return w


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_school_variants():
    assert pc.school_variants("○○초등학교") == {"○○초등학교", "○○초", "○○"}
    assert pc.school_variants("○○초") == {"○○초등학교", "○○초", "○○"}


def test_school_variants_other_levels():
    assert pc.school_variants("○○중학교") == {"○○중학교", "○○중", "○○"}


def test_collect_terms_reads_three_files(tmp_path):
    t = pc.collect_terms([_work(tmp_path)])
    assert {"김○○", "이○○", "박○○", "△△초등학교", "△△초", "△△"} <= t


def test_one_letter_terms_dropped(tmp_path):
    t = pc.collect_terms([_work(tmp_path, person="김", duty_person="", drafter="")])
    assert "김" not in t and "" not in t


def test_broken_file_is_skipped(tmp_path):
    w = _work(tmp_path)
    (w / "_작업" / "docs.json").write_text("{깨짐", encoding="utf-8")
    t = pc.collect_terms([w])
    assert "김○○" in t and "박○○" not in t


def test_scan_text_ignores_spaces():
    assert pc.scan_text("첫 줄\n담당 김 ○○ 선생님\n", {"김○○"}) == [2]


def test_scan_tree_checks_names_and_binary(tmp_path):
    (tmp_path / "김○○.txt").write_text("x", encoding="utf-8")
    (tmp_path / "b.bin").write_bytes("앞김○○뒤".encode("utf-8") + b"\x00\xff")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "x").write_text("김○○", encoding="utf-8")
    hits = pc.scan_tree(tmp_path, {"김○○"})
    assert any(n == 0 and p.startswith("[가림-") and "김○○" not in p for p, n in hits)
    assert any(p == "b.bin" for p, _ in hits)
    assert not any(p.startswith(".git") for p, _ in hits)


def test_scan_history_finds_removed_line(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("담당 김○○\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "1")
    (repo / "a.txt").write_text("담당 없음\n", encoding="utf-8")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-am", "2")
    assert pc.scan_tree(repo, {"김○○"}) == []
    assert pc.scan_history(repo, {"김○○"})


def test_no_terms_is_failure(tmp_path, capsys):
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "a.txt").write_text("깨끗함", encoding="utf-8")
    assert pc.main(["--roots", str(tmp_path / "없음"), str(clean)]) == 1
    assert "검사 낱말 0개" in capsys.readouterr().out


def test_clean_tree_passes(tmp_path, capsys):
    w = _work(tmp_path)
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "a.txt").write_text("깨끗함", encoding="utf-8")
    assert pc.main(["--roots", str(w), str(clean)]) == 0
    assert "걸린 곳 0곳" in capsys.readouterr().out


def test_main_never_prints_terms(tmp_path, capsys):
    w = _work(tmp_path)
    dirty = tmp_path / "dirty"
    dirty.mkdir()
    (dirty / "a.txt").write_text("줄1\n김○○ 선생님\n", encoding="utf-8")
    assert pc.main(["--roots", str(w), str(dirty)]) == 1
    out = capsys.readouterr().out
    assert "a.txt:2" in out and "김○○" not in out


def test_single_file_path(tmp_path, capsys):
    w = _work(tmp_path)
    f = tmp_path / "one.md"
    f.write_text("△△초 안내\n", encoding="utf-8")
    assert pc.main(["--roots", str(w), str(f)]) == 1
    assert "김○○" not in capsys.readouterr().out


def test_hit_in_file_name_is_masked(tmp_path, capsys):
    w = _work(tmp_path)
    d = tmp_path / "t" / "sub"
    d.mkdir(parents=True)
    (d / "김○○_보고.txt").write_text("x", encoding="utf-8")
    assert pc.main(["--roots", str(w), str(tmp_path / "t")]) == 1
    out = capsys.readouterr().out
    assert "김○○" not in out and "sub/" in out and ":0" in out


def test_folder_name_with_term_is_masked_for_content_hit(tmp_path, capsys):
    w = _work(tmp_path)
    d = tmp_path / "t" / "이○○자료"
    d.mkdir(parents=True)
    (d / "a.txt").write_text("박○○\n", encoding="utf-8")
    assert pc.main(["--roots", str(w), str(tmp_path / "t")]) == 1
    out = capsys.readouterr().out
    assert "이○○" not in out and "a.txt:1" in out


def test_roster_saved_by_excel_cp949_is_read(tmp_path):
    w = _work(tmp_path, person="최○○")
    (w / "담당자.csv").write_bytes("담당자,폴더명\r\n최○○,교무부\r\n".encode("cp949"))
    assert "최○○" in pc.collect_terms([w])
