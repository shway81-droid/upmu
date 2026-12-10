"""packaging/ 도구의 시험. 표준 이름 packaging과 겹치지 않게 파일 경로로 읽는다."""
import importlib.util
from pathlib import Path

from upmu.guide.runscript import script_path

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"_pkg_{name}", ROOT / "packaging" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_imports_reads_copies():
    b = _load("build")
    names = b.script_imports([script_path(n) for n in ("extract", "build_html", "verify")])
    for n in ("argparse", "collections", "glob", "json", "subprocess", "tempfile"):
        assert n in names
    assert names == sorted(set(names))


def test_find_iscc_picks_first_existing(tmp_path):
    b = _load("build")
    a = tmp_path / "a" / "ISCC.exe"
    c = tmp_path / "c" / "ISCC.exe"
    c.parent.mkdir()
    c.write_bytes(b"")
    assert b.find_iscc([a, c]) == c
    assert b.find_iscc([a]) is None


def test_setup_name():
    # GitHub 릴리스가 한글 파일 이름을 "_._0.1.0.exe"로 바꿔 버려 영문 이름을 쓴다(2026-12-10 확인)
    assert _load("build").setup_name("0.1.0") == "upmu-setup-0.1.0.exe"
    assert _load("build").GUIDE_OUT.name == "upmu-guide.html"


def test_inline_images(tmp_path):
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "a.png").write_bytes(b"\x89PNG..")
    src = tmp_path / "s.html"
    src.write_text('<meta charset="utf-8"><img src="img/a.png" alt="가">', encoding="utf-8")
    html = _load("build").inline_images(src)
    assert 'src="data:image/png;base64,' in html and "img/a.png" not in html


def test_collect_licenses_copies_and_lists(tmp_path):
    missing = _load("build").collect_licenses(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert "README.txt" in names and "python-LICENSE.txt" in names
    assert any(n.startswith("pypdf-") for n in names)
    assert isinstance(missing, list)
    readme = (tmp_path / "README.txt").read_text(encoding="utf-8")
    for pkg in ("pypdf", "pywin32", "websocket-client", "Python"):
        assert pkg in readme


def test_iss_is_utf8_bom_and_user_level():
    raw = (ROOT / "packaging" / "upmu.iss").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig")
    assert "PrivilegesRequired=lowest" in t and r"{userpf}\upmu" in t
    assert r"{localappdata}\upmu-pahak\chrome-profile" in t


GUIDE_SRC = ROOT / "docs" / "사용안내" / "사용안내.src.html"


def test_guide_doc_has_charset_first_and_sections():
    t = GUIDE_SRC.read_text(encoding="utf-8")
    assert t.lstrip().lower().startswith("<!doctype html>")
    assert t.index('<meta charset="utf-8">') < 1024
    for h in ("하는 일과 하지 않는 일", "준비물", "받기와 설치", "쓰는 순서", "결과 보기", "다시 하기", "막혔을 때", "지우기"):
        assert h in t, h
    assert "인증서 비밀번호" in t and "행정실" in t and "교내" in t


def test_guide_doc_images_exist_and_inline():
    html = _load("build").inline_images(GUIDE_SRC)
    assert "img/" not in html and "data:image/png;base64," in html


def test_readme_and_license():
    r = (ROOT / "README.md").read_text(encoding="utf-8")
    # releases/latest는 시험판(pre-release)을 건너뛰어 목록으로 안내한다
    assert "github.com/shway81-droid/upmu/releases>" in r and "releases/latest" not in r and "시험판" in r
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT" in lic and "shway81-droid" in lic


SMARTSCREEN_IMG = ROOT / "docs" / "사용안내" / "img" / "00-smartscreen.png"


def test_smartscreen_steps_with_picture_in_readme_and_guide():
    """파란 PC 보호 창에서 '실행 안 함'만 보여 막힌 줄 아는 일을 그림과 함께 안내한다."""
    assert SMARTSCREEN_IMG.read_bytes().startswith(b"\x89PNG")
    r = (ROOT / "README.md").read_text(encoding="utf-8")
    g = GUIDE_SRC.read_text(encoding="utf-8")
    assert (SMARTSCREEN_IMG.parent / "00-smartscreen-2.png").read_bytes().startswith(b"\x89PNG")
    assert 'src="img/00-smartscreen.png"' in g and 'src="img/00-smartscreen-2.png"' in g
    assert "img/00-smartscreen.png" in r and "img/00-smartscreen-2.png" in r
    for t in (r, g):
        assert "추가 정보" in t and "실행 안 함" in t and "알 수 없는 게시자" in t
        # Windows 판에 따라 밑줄 없는 회색 글자·'Windows Defender'로 나오는 화면도 알린다
        assert "밑줄" in t and "Windows Defender SmartScreen" in t
    # README의 안내가 '받기' 맨 앞, 설치 파일 줄보다 위에 온다(먼저 읽히게)
    assert r.index("실행 안 함") < r.index("upmu-guide.html")


def test_iss_outputs_ascii_name_and_installs_korean_guide_name():
    t = (ROOT / "packaging" / "upmu.iss").read_bytes().decode("utf-8-sig")
    assert "OutputBaseFilename=upmu-setup-{#AppVersion}" in t
    assert 'DestName: "사용안내.html"' in t


def test_window_icon_is_bundled_and_used_by_setup():
    spec = (ROOT / "packaging" / "upmu.spec").read_text(encoding="utf-8")
    assert '"upmu" / "upmu.ico"' in spec and '(str(ICON), "upmu")' in spec
    iss = (ROOT / "packaging" / "upmu.iss").read_bytes().decode("utf-8-sig")
    assert r"SetupIconFile=..\upmu\upmu.ico" in iss
    assert (ROOT / "upmu" / "upmu.ico").exists() and not (ROOT / "packaging" / "upmu.ico").exists()


def test_iss_removes_old_bundle_and_allows_only_64bit():
    iss = (ROOT / "packaging" / "upmu.iss").read_bytes().decode("utf-8-sig")
    # 덮어 설치할 때 예전 판의 _internal이 남아 섞이지 않게 먼저 지운다
    assert '[InstallDelete]\nType: filesandordirs; Name: "{app}' + chr(92) + '_internal"' in iss.replace("\r\n", "\n")
    assert "ArchitecturesAllowed=x64compatible" in iss
