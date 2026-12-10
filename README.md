# 업무파악

에듀파인에서 우리 학교의 1년치 생산 공문을 **담당자별·월별로 내려받고**, 담당자마다 1년 업무 흐름을 한눈에 보는 **업무 길잡이** HTML을 만들어 주는 Windows 프로그램입니다.

> 지금은 **시험판**입니다. 써 보시고 막힌 곳을 알려 주시면 고쳐 나가겠습니다.

## 받기

- 설치 파일: <https://github.com/shway81-droid/upmu/releases/latest> 에서 `upmu-setup-(판 번호).exe`(업무파악 설치 파일)를 받아 실행합니다. 관리자 권한은 필요 없습니다.
- 사용 안내: 같은 릴리스 페이지의 `upmu-guide.html`을 받아 브라우저로 여십시오. 설치한 뒤에는 시작 메뉴의 **업무파악 사용 안내**로도 열 수 있습니다.
- 서명 인증서를 쓰지 않은 무료 프로그램이라 처음 실행할 때 "Windows의 PC 보호" 창이 뜹니다. **추가 정보 → 실행**을 누르십시오.

준비물: Windows PC, 크롬, 에듀파인 PC저장(WXSClient)이 되는 환경, 업무분장표 파일을 넣은 빈 폴더.

## 지키는 원칙

- 로그인은 자동화하지 않습니다. 인증서 비밀번호를 프로그램이 받거나 저장하지 않습니다.
- 원본 공문 파일은 고치지 않습니다.
- 결과 HTML은 교내 공유 전용입니다(본문 요지에 실명이 남을 수 있습니다).
- 행정실 업무는 제외합니다.
- 프로그램은 바깥 서버로 아무것도 보내지 않습니다. 모든 작업은 선생님 PC 안에서 이루어집니다.

## 문의

- [이슈](https://github.com/shway81-droid/upmu/issues)에 증상을 **글로만** 적어 주십시오. 기록 파일·화면 그림·업무분장표·공문은 올리지 마십시오(공개된 곳입니다).
- 기록 파일(`_작업` 폴더)은 프로그램 링크를 준 선생님께 따로 보내 주십시오.

## 개발

```
pip install -r requirements-dev.txt
python -m pytest
python packaging/build.py
```

Windows · Python 3.14 기준입니다. `PYTHONUTF8=1`을 켜고 실행하십시오. 설치 파일을 만들려면 Inno Setup 6이 필요합니다.

`upmu/guide/scripts/`와 `upmu/guide/assets/`의 네 파일은 [upmu-pahak](https://github.com/shway81-droid/upmu-pahak) 스킬의 사본입니다(`upmu/guide/SOURCE.txt`).

## 라이선스

MIT — [LICENSE](LICENSE). 설치본에 함께 들어 있는 라이브러리의 라이선스는 설치 폴더의 `licenses` 폴더에 있습니다.
