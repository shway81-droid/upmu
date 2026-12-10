from upmu.guide.pdftext import cells_from_chunks

# 조각 = (글자, x, y, 글자 크기). 한글은 글자 크기만큼, 그 밖의 글자는 절반만큼 폭을 차지한다고 본다.


def test_wide_gap_starts_new_line():
    # '수신'(12pt) 끝은 59.5+24=83.5, 다음 조각은 98.8 → 한 글자 넘게 떨어짐
    assert cells_from_chunks([("수신", 59.5, 654.5, 12), (" 내부결재", 98.8, 654.5, 12)]) == ["수신", "내부결재"]


def test_touching_chunks_join():
    chunks = [("제목", 59.5, 615.2, 12), ("학교", 122.8, 615.2, 12), (" ", 146.8, 615.2, 12),
              ("운영", 152.8, 615.2, 12)]
    assert cells_from_chunks(chunks) == ["제목", "학교 운영"]


def test_new_baseline_starts_new_line():
    assert cells_from_chunks([("가나", 10, 700, 10), ("다라", 30, 680, 10)]) == ["가나", "다라"]


def test_newline_chunk_breaks_line():
    assert cells_from_chunks([("가", 10, 700, 10), ("\n", 0, 0, 10), ("나", 20, 700, 10)]) == ["가", "나"]


def test_blank_cells_dropped():
    assert cells_from_chunks([("  ", 10, 700, 10), ("가", 200, 700, 10)]) == ["가"]
