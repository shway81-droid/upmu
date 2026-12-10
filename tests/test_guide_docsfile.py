from upmu.guide.docsfile import fill_undated, load_docs, save_docs, title_key
from upmu.guide.runscript import run_script, script_path
from tests.fakes import FakeDoc, fake_read_pdf, make_guide_root


def _extract(root):
    def patch(mod):
        mod.read_pdf = fake_read_pdf

    r = run_script(script_path("extract"), ["--root", str(root)], root / "_작업" / "log.txt", patch=patch)
    assert r.code == 0, r.output
    return load_docs(root / "_작업")


def test_fake_root_extracts_with_dates(tmp_path):
    make_guide_root(tmp_path, [FakeDoc("교무기획부", "3월", 101, "○○ 운영 계획", "2025-03-14", ["계획서.hwpx"])])
    data = _extract(tmp_path)
    (d,) = data["docs"]
    assert d["date"] == "2025-03-14" and d["folder"] == "교무기획부" and d["month"] == "3월"
    assert d["id"] == "2025-101" and len(d["attachments"]) == 1


def test_undated_doc_takes_month_folder(tmp_path):
    make_guide_root(tmp_path, [FakeDoc("교무기획부", "3월", 1, "○○ 계획", "2025-03-04"),
                               FakeDoc("교무기획부", "4월", 2, "○○ 안내", None)])
    data = _extract(tmp_path)
    assert fill_undated(data, 2025) == 1
    d = next(x for x in data["docs"] if x["num"] == 2)
    assert (d["month"], d["ym"], d["date"]) == ("4월", 202504, "")


def test_undated_in_next_year_folder(tmp_path):
    make_guide_root(tmp_path, [FakeDoc("교무기획부", "3월", 1, "○○ 계획", "2025-03-04"),
                               FakeDoc("교무기획부", "2026년 1월", 2, "○○ 안내", None)])
    data = _extract(tmp_path)
    fill_undated(data, 2025)
    d = next(x for x in data["docs"] if x["num"] == 2)
    assert (d["month"], d["ym"]) == ("2026년 1월", 202601)


def test_meta_months_follow_filled_docs(tmp_path):
    make_guide_root(tmp_path, [FakeDoc("교무기획부", "3월", 1, "가 계획", "2025-03-04"),
                               FakeDoc("교무기획부", "5월", 3, "다 계획", "2025-05-04"),
                               FakeDoc("교무기획부", "4월", 2, "나 안내", None)])
    data = _extract(tmp_path)
    assert "날짜 미상" in data["meta"]["months"]
    fill_undated(data, 2025)
    assert data["meta"]["months"] == ["3월", "4월", "5월"]


def test_undated_outside_month_folder_kept():
    data = {"meta": {"school_year": 2025, "months": ["날짜 미상"]},
            "docs": [{"date": "", "rel": "교무기획부/(○○초등학교-1 (본문)) 가.pdf", "month": "날짜 미상", "ym": 0}]}
    assert fill_undated(data, 2025) == 0
    assert data["docs"][0]["month"] == "날짜 미상"
    assert data["meta"]["months"] == ["날짜 미상"]


def test_school_year_fallback_when_no_dated_docs():
    data = {"meta": {"school_year": 0, "months": ["날짜 미상"]},
            "docs": [{"date": "", "rel": "교무기획부/3월/(○○초등학교-1 (본문)) 가.pdf", "month": "날짜 미상", "ym": 0}]}
    fill_undated(data, 2025)
    assert (data["docs"][0]["month"], data["docs"][0]["ym"]) == ("3월", 202503)


def test_save_and_load_round_trip(tmp_path):
    data = {"meta": {"school": "○○초등학교"}, "docs": [{"id": "2025-1", "title": "가"}]}
    save_docs(tmp_path, data)
    assert load_docs(tmp_path) == data
    assert not list(tmp_path.glob("*.tmp"))


def test_title_key_ignores_year_month_round():
    assert title_key("2025학년도 4월 ○○ 급식 (2차)") == title_key("2025학년도 5월 ○○ 급식 (3차)")
    assert title_key("○○ 급식 계획") != title_key("○○ 급식 결과")
