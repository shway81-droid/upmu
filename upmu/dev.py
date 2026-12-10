"""개발·점검용 명령. 사용자에게 배포하는 화면에는 쓰지 않는다.

python -m upmu.dev chrome
python -m upmu.dev save-once --inbox <폴더> [--first]
"""
import argparse
import os
import sys
import threading
from pathlib import Path

from upmu import browser, config

PORT_FILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "upmu-pahak" / "dev-port.txt"


def _frame():
    port = int(PORT_FILE.read_text(encoding="utf-8").strip())
    fr = browser.find_frame(port, config.FRAME_URL_KEY)
    if fr is None:
        sys.exit("문서등록대장 frame을 찾지 못했습니다. 로그인하고 문서등록대장을 열어 주십시오.")
    return fr


def cmd_chrome(_args) -> None:
    chrome = browser.find_chrome()
    if chrome is None:
        sys.exit("크롬을 찾지 못했습니다.")
    port = browser.start_chrome(chrome, config.PROFILE_DIR)
    if port is None:
        sys.exit("크롬과 연결하지 못했습니다.")
    PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    PORT_FILE.write_text(str(port), encoding="utf-8")
    print(f"port {port}")


def cmd_save_once(args) -> None:
    from upmu.savewin import save_selected
    inbox = Path(args.inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    fr = _frame()
    sel = config.LEDGER["row_check"]
    # 열람제한 문서는 PC저장을 누를 때 화면이 체크를 풀어 버린다. 그러면 알림창이 뜨므로 다음 줄로 넘어간다.
    for attempt in range(1, 11):
        n = fr.evaluate(f"""(() => {{ const rows = [...document.querySelectorAll('{sel}')];
            const r = rows.find(x => !x.checked && !x.dataset.upmuTried); if (!r) return -1;
            r.dataset.upmuTried = '1'; r.click();
            return rows.filter(x => x.checked).length; }})()""", user_gesture=True)
        if n == -1:
            sys.exit("체크할 줄이 남지 않았습니다.")
        before = len(fr.dialogs)
        fr.mouse_click(config.LEDGER["pc_save"])  # 외부 앱 열기는 '사람의 클릭'이어야 한다
        new = fr.dialogs[before:]
        if not new:
            print(f"{attempt}번째 시도: 체크된 줄 {n}개로 PC저장")
            break
        print(f"{attempt}번째 시도: 알림창 {new} — 다음 줄")
    else:
        sys.exit("10줄을 시도했지만 저장할 수 있는 문서가 없었습니다.")
    fr.close()
    out = save_selected(args.first, lambda t: print("안내:", t), threading.Event())
    m = out.message
    in_inbox = all(os.path.normcase(str(p.parent)) == os.path.normcase(str(inbox.resolve())) for p in m.paths)
    print(f"done={m.done} cancelled={m.cancelled} 저장 경로 {len(m.paths)}개 "
          f"모두 받는중={in_inbox} 알림 {len(m.notices)}줄 {out.seconds:.1f}초")


INSPECT_JS = r"""(() => {
  const out = [];
  for (const e of document.querySelectorAll('input, select, a, button, img[onclick], span[onclick]')) {
    const on = (e.getAttribute('onclick') || e.getAttribute('href') || '').replace(/\s+/g, ' ').slice(0, 120);
    if (e.tagName === 'A' && !on) continue;
    if (/doCallDocInfoWnd|doCallClientApp|fncRelateInfo/.test(on)) continue;  // 목록 줄(제목·사용자 ID)은 출력하지 않는다
    if (e.tagName === 'INPUT' && e.name === 'docinfo') continue;
    const item = {tag: e.tagName.toLowerCase(), id: e.id, name: e.name || '', type: e.type || '',
                  cls: (e.className || '').toString().slice(0, 30), on, vis: e.offsetParent !== null};
    if (e.tagName === 'INPUT' && e.type !== 'checkbox' && e.type !== 'radio') item.valueLen = (e.value || '').length;
    if (e.tagName === 'INPUT' && (e.type === 'checkbox' || e.type === 'radio')) { item.checked = e.checked; item.value = (e.value || '').slice(0, 20); }
    if (e.tagName === 'SELECT') item.options = [...e.options].slice(0, 15).map(o => o.value + '=' + o.text.trim().slice(0, 12)), item.sel = e.value;
    if (e.tagName === 'A' || e.tagName === 'BUTTON' || e.tagName === 'IMG' || e.tagName === 'SPAN') item.text = (e.innerText || e.alt || e.title || '').trim().slice(0, 20);
    out.push(item);
  }
  const body = document.body.innerText;
  const m = body.match(/총\s*[\d,]+\s*건[^\n]{0,30}/);
  return {items: out, counts: m ? m[0] : null};
})()"""


def cmd_inspect(_args) -> None:
    import json
    fr = _frame()
    data = fr.evaluate(INSPECT_JS)
    fr.close()
    print("건수 글자:", data["counts"])
    for it in data["items"]:
        print(json.dumps(it, ensure_ascii=False))


def cmd_query(args) -> None:
    """조회 → (페이지 이동) → 전체선택까지. PC저장은 누르지 않는다. 이름은 출력하지 않는다."""
    import time
    from datetime import date

    from upmu.edufine import Ledger, pages_for
    from upmu.state import YearMonth, month_bounds
    port = int(PORT_FILE.read_text(encoding="utf-8").strip())

    def get_frame():
        fr = browser.find_frame(port, config.FRAME_URL_KEY)
        if fr is None:
            raise browser.FrameGone("문서등록대장 없음")
        return fr

    led = Ledger(get_frame)
    y, m = map(int, args.month.split("-"))
    start, end = month_bounds(YearMonth(y, m))
    t0 = time.monotonic()
    total = led.query(args.person, start, end)
    print(f"조회: 총 {total}건, {pages_for(total)}쪽 ({time.monotonic() - t0:.1f}초)")
    if args.page > 1:
        t0 = time.monotonic()
        led.go_page(args.page)
        print(f"{args.page}쪽으로 이동 → 지금 {led.current_page()}쪽 ({time.monotonic() - t0:.1f}초)")
    info = led.select_all()
    print(f"전체선택: 줄 {info.rows}, 체크 {info.checked}, 체크된 비전자 {info.non_electronic}")


def count_bodies(root: Path) -> dict[tuple[str, str], int]:
    """[폴더]/[월] 마다 (본문) 파일 수. _로 시작하는 폴더(_작업·_받는중)는 세지 않는다."""
    out: dict[tuple[str, str], int] = {}
    for dept in sorted(Path(root).iterdir()):
        if not dept.is_dir() or dept.name.startswith("_"):
            continue
        for month in sorted(dept.iterdir()):
            if month.is_dir():
                n = sum(1 for p in month.iterdir() if p.is_file() and "(본문)" in p.name)
                out[(dept.name, month.name)] = n
    return out


def compare_counts(new: dict, old: dict) -> list[tuple[str, str, int, int, str]]:
    rows = []
    for key in sorted(set(new) | set(old)):
        a, b = new.get(key, 0), old.get(key, 0)
        rows.append((key[0], key[1], a, b, "" if a == b else "*"))
    return rows


def cmd_compare(args) -> None:
    rows = compare_counts(count_bodies(Path(args.new)), count_bodies(Path(args.old)))
    print("폴더\t월\t새 본문\t기존 본문\t다름")
    for dept, month, a, b, mark in rows:
        print(f"{dept}\t{month}\t{a}\t{b}\t{mark}")
    print(f"칸 {len(rows)}개, 다른 칸 {sum(1 for r in rows if r[4])}개")


def compare_extracts(new_docs: list[dict], old_docs: list[dict]) -> dict[str, int]:
    """두 docs.json의 문서를 (문서번호, 제목)으로 짝지어 결재일·기안자·수신처가 같은지 센다.
    결재일이 다르면 id가 달라지므로 id로 짝짓지 않는다."""
    def by_key(docs):
        return {(d["num"], d["title"]): d for d in docs}

    new, old = by_key(new_docs), by_key(old_docs)
    both = [k for k in new if k in old]
    same = lambda f: sum(1 for k in both if new[k][f] == old[k][f])  # noqa: E731
    return dict(matched=len(both), only_new=len(new.keys() - old.keys()), only_old=len(old.keys() - new.keys()),
                date_same=same("date"), drafter_same=same("drafter"), recv_same=same("recv"),
                body_new=sum(1 for k in both if new[k]["body"]), body_old=sum(1 for k in both if old[k]["body"]))


def cmd_pdf_compare(args) -> None:
    """공문 폴더를 pypdf(칸 나누기 읽기)로 읽어 정답 docs.json과 비교한다. 숫자만 찍는다."""
    import json
    import time
    from upmu.guide.pdftext import read_pdf_cells
    from upmu.guide.runscript import run_script, script_path
    root = Path(args.root)
    work = root / config.WORK_DIR
    t0 = time.monotonic()
    r = run_script(script_path("extract"), ["--root", str(root)], work / "길잡이_기록.txt",
                   patch=lambda m: setattr(m, "read_pdf", read_pdf_cells), block_fitz=True)
    print(f"읽기 끝: 종료코드 {r.code}, {time.monotonic() - t0:.0f}초")
    new = json.loads((work / "docs.json").read_text(encoding="utf-8"))["docs"]
    old = json.loads((Path(args.answer) / "docs.json").read_text(encoding="utf-8"))["docs"]
    print(f"새 {len(new)}건, 정답 {len(old)}건")
    for k, v in compare_extracts(new, old).items():
        print(f"{k}\t{v}")
    print(f"결재일 없음(새)\t{sum(1 for d in new if not d['date'])}")


class _QuietUi:
    def status(self, text):
        pass


def _roster_rows(root: Path):
    from upmu.bunjang import read_roster
    return read_roster(root / config.ROSTER_FILE)


def cmd_guide_build(args) -> None:
    from upmu.guide.pipeline import build_guide, guide_summary
    root = Path(args.root)
    r = build_guide(root, _roster_rows(root), args.year, _QuietUi(), threading.Event())
    print(guide_summary(r))
    print("검사 실패:", r.failed)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m upmu.dev")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("chrome").set_defaults(fn=cmd_chrome)
    sub.add_parser("inspect").set_defaults(fn=cmd_inspect)
    q = sub.add_parser("query")
    q.add_argument("--person", default="")
    q.add_argument("--month", required=True)
    q.add_argument("--page", type=int, default=1)
    q.set_defaults(fn=cmd_query)
    c = sub.add_parser("compare")
    c.add_argument("new")
    c.add_argument("old")
    c.set_defaults(fn=cmd_compare)
    pc = sub.add_parser("pdf-compare")
    pc.add_argument("root")
    pc.add_argument("answer")
    pc.set_defaults(fn=cmd_pdf_compare)
    gb = sub.add_parser("guide-build")
    gb.add_argument("root")
    gb.add_argument("--year", type=int, default=2025)
    gb.set_defaults(fn=cmd_guide_build)
    s = sub.add_parser("save-once")
    s.add_argument("--inbox", required=True)
    s.add_argument("--first", action="store_true")
    s.set_defaults(fn=cmd_save_once)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
