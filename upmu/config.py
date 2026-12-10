"""에듀파인이 바뀌면 고칠 곳은 이 파일 하나다.

요소 ID·화면 문구·대기 시간·분장표 열 이름 낱말·폴더 이름을 모두 여기에 둔다.
"""
import os
from pathlib import Path

# 창 아이콘. 설치 파일·바로 가기 아이콘과 같은 파일(묶음에도 upmu/upmu.ico로 들어간다)
ICON = Path(__file__).resolve().parent / "upmu.ico"

# ── 문서등록대장 (문서관리 > 문서함 > 문서등록대장) ──────────────────────────
# 에듀파인 주소는 교육청마다 다르므로 넣지 않는다. 이 글자가 주소에 든 frame을 찾는다.
FRAME_URL_KEY = "retrieveDocRegistRegstrList"

LEDGER = {
    "drafter": "#reportr",                  # 기안(접수)자. 상세 패널이 접혀도 값 유지
    "date_from_basic": "#basicReportDe",    # 패널 접힘 — 값 형식 2026-11-09
    "date_to_basic": "#basicReportDe3",
    "date_from_detail": "#reportDe",        # 패널 펼침 — 값 형식 20261109
    "date_to_detail": "#reportDe3",
    "page_unit": "#pageUnit",               # 5·10·15·20·30·50·100
    "doc_kind": "#docKnd",                  # 전체·전자·비전자
    "check_all": "#chkAll",
    "row_check": 'input[name="docinfo"]',
    "pc_save": 'a[onclick*="doCallFileManagerExtra"]',
    "non_electronic": 'img[alt^="비전자문서"]',  # 비전자문서/첨부 등 변형이 있어 앞부분 일치
    # 화면 조사(2026-12-09 실측)
    "drafter_id": "#reportrID",             # 사람 찾기 창으로 고른 사람의 ID. 이름으로 조회하려면 비운다
    "drafter_exact": "#reportrIncludeAt1",  # 기안(접수)자 '일치'
    "sanction_type": "#prdctnTy1",          # 결재유형 '생산' (값 1,2)
    "search_button": "#searchDocBtn",       # 조회. 누르면 frame을 새로 읽는다
    "detail_open_js": "fncSearchDetail('2')",  # 상세조회 패널 펼치기(화면 함수)
    "page_js": "fncEgovLinkPage",           # 페이지 이동(화면 함수). frame을 새로 읽는다
    "page_current": ".pg_num_focus",        # 지금 페이지 번호 글자(#pageIndex는 다시 읽히면 0이라 못 씀)
}

# 저장 창은 한 번에 50건 초과를 저장하지 않는다(화면 코드의 제한).
PAGE_SIZE = 50

# ── PC저장 창 (WXSClient) ────────────────────────────────────────────────
SAVE_WIN = {
    "process": "WXSClient.exe",
    "ie_class": "Internet Explorer_Server",  # 창 안의 웹 화면
    "body": "hwpsave",                       # 파일구분: 본문
    "attach": "attsave",                     # 파일구분: 첨부파일
    "pdf": "HWPDISTSAVE02",                  # 문서형식: 배포(PDF). 매번 ODT로 돌아간다
    "name_format": "CHOSAVE03",              # 저장형식: (문서번호 (본문)) 문서의제목
    "confirm_class": "Lbtn",                 # 확인 링크
    "message": "pMsg",                       # 문서저장 결과 글자
    "folder_tree_class": "SysTreeView32",    # 폴더 찾아보기 창의 나무
    "folder_ok_id": 1,                       # 폴더 찾아보기 창의 확인 버튼
}

SAVE_TEXT = {
    "all_saved": "결재문서들을 모두 저장하였습니다",
    "cancelled": "저장을 취소하였습니다",
    "no_permission": "열람권한이 없",
    # 문서등록대장: PC저장 때 체크가 모두 풀리면 뜨는 알림(실측 2026-12-09). 다른 알림은 멈추고 알린다
    "no_selection": "문서를 선택해 주십시오",
}

# ── 업무분장표 열 이름 (공백을 모두 지운 뒤 완전히 같은지 비교) ──────────────
HEADER_WORDS = {
    "dept": ["부서", "소속"],
    "team": ["계", "업무구분"],
    "person": ["담당자", "성명", "이름", "업무담당자", "담당교사"],
    "task": ["업무내용", "업무", "담당업무", "주요업무"],
}

# 부서·계에 이 낱말이 들어 있으면 초안에서 '제외'로 표시한다.
TITLE_WORDS = {"부장", "교사", "교감", "교장", "선생님", "담임", "실장", "주무관", "보직교사", "부장교사"}  # 담당자 칸의 이름 뒤 직함
ADMIN_WORDS = ["행정실", "주무관", "시설", "조리", "통학"]

# ── 대기 시간(초) ──────────────────────────────────────────────────────
TIMEOUTS = {
    "save_window_hint": 20,     # 저장 창이 이만큼 안 뜨면 크롬 확인 창 안내
    "save_window_give_up": 140,
    "save_batch": 600,          # 한 묶음 저장 상한
    "frame_wait": 1800,         # 로그인·문서등록대장 열기를 기다리는 상한
    "poll": 0.5,
}

# ── 폴더·파일 이름 ─────────────────────────────────────────────────────
INBOX_DIR = "_받는중"
# 저장 창(WXSClient)이 마지막 저장 폴더를 적어 두는 파일. 실측 2026-12-09: [File] Recent=경로\ (cp949)
HXDATA_INI = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "HandyX" / "hxdata.ini"
WORK_DIR = "_작업"
ROSTER_FILE = "담당자.csv"
DUTIES_FILE = "분장표.json"
PROGRESS_FILE = "진행.json"
REPORT_FILE = "내려받기_보고서.csv"
ERROR_LOG_FILE = "오류기록.txt"   # 예상 못한 오류의 전체 내용(창에는 짧게만 보인다)
LEFTOVER_DIR = "남은파일"

# ── 2단계: 업무 길잡이 ───────────────────────────────────────────────────
# 1년 흐름: 대표 공문으로 먼저 고르는 말(앞일수록 먼저), 달마다 고르는 수, 단계 상한, 제목 길이, 핵심 문서 수
GUIDE_FLOW = {"priority": ["계획", "결과", "보고", "정산", "신청", "선정", "안내"], "per_month": 2,
              "max_steps": 14, "title_max": 22, "key_min": 3, "key_max": 6}

# 담당자마다 하나뿐인 업무 칸(칩)의 이름. 화면은 칩을 눌러야 1년 흐름을 보여 주므로 누를 것임을 드러낸다(사용자 결정 2026-12-10)
GUIDE_CHIP_NAME = "1년 흐름 보기"
GUIDE_LOG_FILE = "길잡이_기록.txt"
GUIDE_TEXT = {
    "reading": "공문 읽는 중 ({n}/{total})",
    "sorting": "담당자별로 담는 중",
    "building": "길잡이 만드는 중",
    "no_docs": "받은 공문이 없습니다. 공문을 먼저 내려받아 주십시오.",
    "html_locked": "길잡이 파일을 쓰지 못했습니다. 다른 프로그램에 열려 있으면 닫고 다시 해 주십시오.",
    "stopped": "길잡이 만들기를 멈췄습니다. 다시 실행해 같은 폴더를 고르고 '길잡이만 만들기'로 다시 할 수 있습니다.",
    "start": "공문을 읽어 업무 길잡이를 만드는 중입니다. 몇 분 걸립니다. 창을 닫지 말고 기다려 주십시오.",
    "closing": "지금 하던 일을 마치면 저절로 닫힙니다. 잠시 기다려 주십시오.",
    "crash": "예상하지 못한 오류로 길잡이를 만들지 못했습니다({name}). 작업 폴더를 다시 골라 '길잡이만 만들기'로 다시 할 수 있습니다.",
    "notices": ["폴더째 옮겨야 문서 링크가 유지됩니다.",
                "교내 공유 전용입니다(본문 요지에 실명이 남을 수 있습니다).",
                "hwp·hwpx·xlsx 첨부는 브라우저에서 열리지 않고 내려받아집니다."],
}

PROFILE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "upmu-pahak" / "chrome-profile"


def app_title(version: str) -> str:
    """창 제목. 1.0.0 전까지는 시험판으로 표시한다."""
    trial = version.split(".", 1)[0] == "0"
    return f"업무파악 {version}" + (" 시험판" if trial else "")
