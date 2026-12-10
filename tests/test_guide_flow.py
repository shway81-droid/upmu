from upmu import config
from upmu.guide.flow import clean_title, make_notes
from upmu.guide.runscript import load_module, script_path

SCHOOL = "○○초등학교"
_n = iter(range(1, 100_000))


def doc(title, date, task="t0_0", cycle="연1회"):
    n = next(_n)
    ym = int(date[:4]) * 100 + int(date[5:7]) if date else 202504
    return {"id": f"x-{n}", "task_id": task, "date": date, "ym": ym, "cycle": cycle, "title": title}


def flow_of(docs, task="t0_0"):
    return make_notes(docs, [task], SCHOOL)[task]["flow"]


def steps(flow):
    return load_module(script_path("build_html")).flow_steps(flow)


def test_flow_months_in_order_with_priority_titles():
    docs = [doc("○○ 운영 계획", "2025-03-05"), doc("○○ 협조", "2025-03-06"), doc("○○ 신청", "2025-03-20"),
            doc("○○ 안내", "2025-05-02")]
    assert flow_of(docs) == "3월 ○○ 운영 계획·○○ 신청 → 5월 ○○ 안내"


def test_first_doc_of_month_when_no_priority_word():
    assert flow_of([doc("○○ 협조", "2025-04-02"), doc("△△ 요청", "2025-04-09")]) == "4월 ○○ 협조·△△ 요청"


def test_flow_strips_parentheses_and_arrows():
    f = flow_of([doc("2025학년도 ○○초등학교 ○○(1차→2차) 결과 → 보고", "2025-04-02")])
    assert f == "4월 ○○ 결과 보고"
    assert "(" not in f and f.count("→") == 0


def test_build_html_parses_every_step_with_when():
    docs = [doc("○○ 계획", "2025-03-04"), doc("4월 ○○ (가→나) 안내", "2025-04-04"),
            doc("○○ 급식", "2025-03-30", cycle="매월"), doc("○○ 결과", "2026-01-10")]
    for s in steps(flow_of(docs)):
        assert s["when"] and s["what"]


def test_monthly_docs_become_one_step():
    docs = [doc(f"{m}월 ○○ 제출", f"2025-{m:02d}-28", cycle="매월") for m in range(3, 9)]
    assert flow_of(docs) == "매월 ○○ 제출"


def test_next_year_month_written_as_month_only():
    f = flow_of([doc("○○ 계획", "2025-12-01"), doc("○○ 결과", "2026-01-10")])
    assert f == "12월 ○○ 계획 → 1월 ○○ 결과"


def test_single_doc_task_has_flow_and_key():
    d = doc("○○ 협조", "2025-06-01")
    assert make_notes([d], ["t0_0"], SCHOOL) == {"t0_0": {"flow": "6월 ○○ 협조", "key": [d["id"]]}}


def test_steps_capped():
    # 매월은 한 단계로 합쳐지므로, 달을 16개(2025-01 ~ 2026-04)로 늘려 상한을 넘긴다
    months = [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 5)]
    docs = [doc(f"○○ {k} 안내{m}", f"{y}-{m:02d}-{k + 1:02d}") for y, m in months for k in range(3)]
    docs += [doc(f"{s} 제출", f"2025-{m:02d}-28", cycle="매월") for s in "가나다라마바" for m in range(3, 9)]
    whens = [s["when"] for s in steps(make_notes(docs, ["t0_0"], SCHOOL)["t0_0"]["flow"])]
    assert len(whens) == config.GUIDE_FLOW["max_steps"] and "매월" in whens


def test_key_ids_belong_to_task_and_within_bounds():
    docs = [doc("○○ 계획", "2025-03-04"), doc("○○ 안내", "2025-04-04"), doc("○○ 신청", "2025-05-04"),
            doc("○○ 협조", "2025-06-04"), doc("○○ 결과", "2025-07-04"), doc("○○ 정산", "2025-08-04"),
            doc("○○ 보고", "2025-09-04"), doc("○○ 선정", "2025-10-04"), doc("기타 건", "2025-10-05", task="t0_1")]
    key = make_notes(docs, ["t0_0", "t0_1"], SCHOOL)["t0_0"]["key"]
    mine = {d["id"] for d in docs if d["task_id"] == "t0_0"}
    f = config.GUIDE_FLOW
    assert set(key) <= mine and f["key_min"] <= len(key) <= f["key_max"]
    assert key[0] == docs[0]["id"] and docs[4]["id"] in key


def test_undated_docs_not_in_flow():
    assert flow_of([doc("○○ 계획", "2025-03-04"), doc("△△ 결과", "")]) == "3월 ○○ 계획"


def test_only_undated_task_gets_suisi_step():
    assert flow_of([doc("△△ 결과", "")]) == "수시 △△ 결과"


def test_tasks_without_docs_and_etc_skipped():
    notes = make_notes([doc("가 계획", "2025-03-04", task="g0_etc")], ["t0_0", "g0_etc"], SCHOOL)
    assert notes == {}


def test_title_empty_after_cleaning_falls_back():
    f = flow_of([doc("(2025)", "2025-03-04")])
    assert steps(f)[0]["what"].strip()


def test_clean_title_cuts_long_titles():
    t = clean_title("가" * 40, SCHOOL)
    assert len(t) == config.GUIDE_FLOW["title_max"] + 1 and t.endswith("…")


def test_clean_title_removes_school_short_name():
    assert clean_title("○○초 학부모 상담 주간 운영", SCHOOL) == "학부모 상담 주간 운영"


def test_every_dated_month_survives_many_monthly_series():
    # 한 사람 칸에 공문이 많아 '매월' 묶음이 여럿이어도 뒤쪽 달이 잘리지 않아야 한다(검토 Important 1)
    docs = [doc(f"○○ {k} 안내{m}", f"{2025 if m >= 3 else 2026}-{m:02d}-{k + 1:02d}")
            for m in list(range(3, 13)) + [1, 2] for k in range(3)]
    docs += [doc(f"{s} 제출", f"2025-{m:02d}-28", cycle="매월") for s in "가나다라마바아자" for m in range(3, 9)]
    whens = [s["when"] for s in steps(make_notes(docs, ["t0_0"], SCHOOL)["t0_0"]["flow"])]
    for m in list(range(3, 13)) + [1, 2]:
        assert f"{m}월" in whens
    assert whens.count("매월") == 1


def test_monthly_step_names_at_most_two_series_most_frequent_first():
    docs = [doc("가 제출", f"2025-{m:02d}-28", cycle="매월") for m in range(3, 5)]
    docs += [doc("나 제출", f"2025-{m:02d}-27", cycle="매월") for m in range(3, 9)]
    docs += [doc("다 제출", f"2025-{m:02d}-26", cycle="매월") for m in range(3, 6)]
    assert flow_of(docs) == "매월 나 제출·다 제출"


def test_title_starting_with_cho_or_mal_is_not_read_as_when():
    # '3월 초등…'을 화면이 '3월 초' + '등…'으로 읽지 않게(검토 Important 2)
    docs = [doc("초등돌봄교실 운영 계획", "2025-03-04"), doc("말하기 대회 안내", "2025-04-04"),
            doc("말일 제출", "2025-05-28", cycle="매월")]
    got = [(s["when"], s["what"].lstrip("\u200b")) for s in steps(flow_of(docs))]
    assert got == [("3월", "초등돌봄교실 운영 계획"), ("4월", "말하기 대회 안내"), ("매월", "말일 제출")]
