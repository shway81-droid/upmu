from upmu.dev import compare_counts, compare_extracts, count_bodies


def _d(num, title, date="2025-03-14", drafter="김○○", recv="내부결재", body="본문"):
    return dict(num=num, title=title, date=date, drafter=drafter, recv=recv, body=body)


def test_compare_extracts_matches_by_number_and_title():
    old = [_d(1, "가"), _d(2, "나"), _d(3, "다", drafter="이○○"), _d(4, "라")]
    new = [_d(1, "가"), _d(2, "나", date="2025-03-15"), _d(3, "다", body=""), _d(5, "마")]
    r = compare_extracts(new, old)
    assert r == dict(matched=3, only_new=1, only_old=1, date_same=2, drafter_same=2,
                     recv_same=3, body_new=2, body_old=3)


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x", encoding="utf-8")


def test_count_bodies_by_folder_and_month(tmp_path):
    _touch(tmp_path / "교무부" / "3월" / "(○○초등학교-1 (본문)) 가.pdf")
    _touch(tmp_path / "교무부" / "3월" / "(○○초등학교-1 (첨부)) 나.hwpx")
    _touch(tmp_path / "교무부" / "4월" / "(○○초등학교-2 (본문)) 다.pdf")
    _touch(tmp_path / "_작업" / "남은파일" / "x" / "(○○초등학교-3 (본문)) 라.pdf")
    _touch(tmp_path / "_받는중" / "(○○초등학교-4 (본문)) 마.pdf")
    assert count_bodies(tmp_path) == {("교무부", "3월"): 1, ("교무부", "4월"): 1}


def test_compare_marks_differences():
    new = {("교무부", "3월"): 2, ("교무부", "4월"): 1}
    old = {("교무부", "3월"): 2, ("연구부", "3월"): 5}
    rows = compare_counts(new, old)
    assert rows == [
        ("교무부", "3월", 2, 2, ""),
        ("교무부", "4월", 1, 0, "*"),
        ("연구부", "3월", 0, 5, "*"),
    ]
