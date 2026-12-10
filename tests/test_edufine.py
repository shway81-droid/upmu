from upmu.edufine import pages_for, parse_counts


def test_parse_counts():
    assert parse_counts("총 854건 / 조회 30건") == (854, 30)
    assert parse_counts("총 1,234건 / 조회 50건") == (1234, 50)
    assert parse_counts("총 0건 / 조회 0건") == (0, 0)
    assert parse_counts("자료가 없습니다") is None


def test_parse_counts_inside_page_text():
    assert parse_counts("문서등록대장\n총 254건 / 조회 50건\n번호") == (254, 50)


def test_only_exact_no_selection_alert_means_nothing_left():
    from upmu.edufine import is_no_selection_alert
    assert is_no_selection_alert("문서를 선택해 주십시오.")
    assert not is_no_selection_alert("50건까지 선택할 수 있습니다.")
    assert not is_no_selection_alert("선택한 문서 중 저장할 수 없는 문서가 있습니다.")


def test_pages_for():
    assert [pages_for(n) for n in (0, 1, 50, 51, 120)] == [0, 1, 1, 2, 3]
