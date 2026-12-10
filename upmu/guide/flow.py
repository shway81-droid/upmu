"""업무마다 '1년 흐름'(notes.json)을 대표 공문 제목으로 만든다. 공문에 없는 말은 쓰지 않는다.

화면(build_html.flow_steps)은 괄호 밖의 '→'에서 단계를 끊고, 단계 앞의 '3월'·'매월'·'수시'를 시기로 본다.
그래서 제목의 괄호와 '→'는 지우고, 해가 바뀐 달도 '1월'로 쓴다.
화면은 '3월 초'·'매월 말'도 시기로 읽으므로, '초'·'말'로 시작하는 글 앞에는 보이지 않는 글자(U+200B)를 둔다.
"""
import re

from upmu import config
from upmu.guide.docsfile import title_key

_BRACKETS = r"\([^()]*\)|（[^（）]*）|\[[^\[\]]*\]|「[^「」]*」|『[^『』]*』|<[^<>]*>"
_BRACKET_CHARS = "()（）[]「」『』<>"


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" -·,.")


def _cut(text: str) -> str:
    n = config.GUIDE_FLOW["title_max"]
    return text[:n] + "…" if len(text) > n else text


def clean_title(title: str, school: str) -> str:
    t = title
    short = school.replace("등학교", "")
    for name in (school, short):
        if name:
            t = t.replace(name, " ")
    prev = None
    while prev != t:
        prev, t = t, re.sub(_BRACKETS, " ", t)
    t = t.replace("→", " ")
    for ch in _BRACKET_CHARS:
        t = t.replace(ch, " ")
    t = _squash(t)
    t = re.sub(r"^20\d\d\s*(학년도|년도|년)?\.?\s*", "", t)
    t = re.sub(r"^\d{1,2}\s*월\s*", "", t)
    t = _squash(t)
    if not t:
        t = title.replace("→", " ")
        for ch in _BRACKET_CHARS:
            t = t.replace(ch, " ")
        t = _squash(t) or title
    return _cut(t)


def _rank(title: str) -> int:
    pri = config.GUIDE_FLOW["priority"]
    return next((i for i, w in enumerate(pri) if w in title), len(pri))


_GUARD = "\u200b"   # 폭 없는 빈칸. 정규식의 \s에 걸리지 않아 '초'·'말'이 시기에 붙지 않는다


def _step(when: str, text: str) -> str:
    return f"{when} {_GUARD if text[:1] in '초말' else ''}{text}"


def _month_label(ym: int) -> str:
    return f"{ym % 100}월"


def _steps(dated: list[dict], school: str, per_month: int) -> list[tuple[int, int, str, list[dict], bool]]:
    """(ym, 순서, 글자, 대표 문서들, 우선 낱말 있음)."""
    out = []
    monthly: dict[str, list[dict]] = {}
    by_month: dict[int, list[dict]] = {}
    for d in dated:
        if d["cycle"] == "매월":
            monthly.setdefault(title_key(d["title"]), []).append(d)
        else:
            by_month.setdefault(d["ym"], []).append(d)
    for ym, ds in by_month.items():
        picked, seen = [], set()
        for d in sorted(ds, key=lambda x: (_rank(x["title"]), x["date"], x["id"])):
            ct = clean_title(d["title"], school)
            if ct not in seen:
                seen.add(ct)
                picked.append((d, ct))
            if len(picked) == per_month:
                break
        picked.sort(key=lambda p: (p[0]["date"], p[0]["id"]))
        text = _step(_month_label(ym), "·".join(ct for _, ct in picked))
        has_pri = any(_rank(d["title"]) < len(config.GUIDE_FLOW["priority"]) for d, _ in picked)
        out.append((ym, 0, text, [d for d, _ in picked], has_pri))
    if monthly:   # '매월' 묶음은 모두 한 단계로. 건수가 많은 것부터 per_month개까지 이름을 단다
        series = sorted(monthly.values(), key=lambda ds: (-len(ds), ds[0]["date"], ds[0]["id"]))
        names: list[str] = []
        firsts = []
        for ds in series:
            ct = clean_title(ds[0]["title"], school)
            if ct not in names:
                names.append(ct)
                firsts.append(ds[0])
            if len(names) == per_month:
                break
        start = min(ds[0]["ym"] for ds in monthly.values())
        out.append((start, 1, _step("매월", "·".join(names)), firsts, True))
    out.sort(key=lambda s: (s[0], s[1], s[2]))
    return out


def _flow_and_reps(docs: list[dict], school: str) -> tuple[str, list[dict]]:
    dated = sorted((d for d in docs if d["date"]), key=lambda d: (d["date"], d["id"]))
    if not dated:
        first = sorted(docs, key=lambda d: d["id"])[0]
        return _step("수시", clean_title(first["title"], school)), [first]
    f = config.GUIDE_FLOW
    steps = _steps(dated, school, f["per_month"])
    while len(steps) > f["max_steps"]:   # 학년도 12달 + 매월 1단계라 보통은 넘지 않는다
        idx = next((i for i in range(len(steps) - 1, -1, -1) if not steps[i][4]), len(steps) - 1)
        steps.pop(idx)
    return " → ".join(s[2] for s in steps), [d for s in steps for d in s[3]]


def _key(docs: list[dict], reps: list[dict]) -> list[str]:
    f = config.GUIDE_FLOW
    ordered = sorted(docs, key=lambda d: (d["date"] or "9999", d["id"]))
    plans = [d for d in ordered if "계획" in d["title"]]
    results = [d for d in ordered if "결과" in d["title"]]
    key: list[str] = []
    for d in plans[:1] + results[-1:] + reps:
        if d["id"] not in key and len(key) < f["key_max"]:
            key.append(d["id"])
    for d in ordered:          # 대표가 모자라면 결재일 순으로 채운다
        if len(key) >= f["key_min"]:
            break
        if d["id"] not in key:
            key.append(d["id"])
    return key


def make_notes(docs: list[dict], task_ids: list[str], school: str) -> dict[str, dict]:
    notes = {}
    for tid in task_ids:
        if tid.endswith("_etc"):
            continue
        mine = [d for d in docs if d.get("task_id") == tid]
        if not mine:
            continue
        flow, reps = _flow_and_reps(mine, school)
        notes[tid] = {"flow": flow, "key": _key(mine, reps)}
    return notes
