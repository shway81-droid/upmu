# -*- mode: python ; coding: utf-8 -*-
# 업무파악 묶음 설정. packaging/build.py가 부른다(직접: python -m PyInstaller packaging/upmu.spec).
import importlib.util
from pathlib import Path

PACK = Path(SPECPATH)
ROOT = PACK.parent
GUIDE = ROOT / "upmu" / "guide"
ICON = ROOT / "upmu" / "upmu.ico"   # exe 아이콘이자 창 아이콘(config.ICON)

_spec = importlib.util.spec_from_file_location("_upmu_build", PACK / "build.py")
_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_build)

hidden = _build.script_imports([GUIDE / "scripts" / f"{n}.py" for n in ("extract", "build_html", "verify")])
hidden += ["pypdf"]
# pythoncom이 실행 중에 부르는 win32com(코드에 import가 없어 PyInstaller가 못 봄). selftest.MODULES가 확인한다.
hidden += ["win32com", "win32com.client"]

datas = [(str(p), "upmu/guide/scripts") for p in sorted((GUIDE / "scripts").glob("*.py"))]
datas += [(str(GUIDE / "assets" / "template.html"), "upmu/guide/assets"),
          (str(GUIDE / "SOURCE.txt"), "upmu/guide"),
          (str(ICON), "upmu")]

a = Analysis(
    [str(PACK / "entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["fitz"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="업무파악",
    icon=str(ICON),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="upmu", upx=False)
