import pytest

from tests.fakes import make_hwpx, make_xlsx
from upmu.bunjang import UnsupportedFile, read_tables


def test_hwpx_fills_row_and_col_spans(tmp_path):
    p = make_hwpx(tmp_path / "a.hwpx", [[
        (0, 0, 1, 1, "부서"), (0, 1, 1, 2, "계"), (0, 3, 1, 1, "담당자"),
        (1, 0, 2, 1, "교무부"), (1, 1, 1, 2, "학적"), (1, 3, 2, 1, "김○○"),
        (2, 1, 1, 1, "방과후"), (2, 2, 1, 1, "돌봄"),
    ]])
    [t] = read_tables(p)
    assert t[0] == ["부서", "계", "계", "담당자"]
    assert t[1] == ["교무부", "학적", "학적", "김○○"]
    assert t[2] == ["교무부", "방과후", "돌봄", "김○○"]


def test_hwpx_reads_all_tables_in_order(tmp_path):
    p = make_hwpx(tmp_path / "a.hwpx", [
        [(0, 0, 1, 1, "첫째")],
        [(0, 0, 1, 1, "둘째")],
        [(0, 0, 1, 1, "셋째")],
    ])
    tables = read_tables(p)
    assert [t[0][0] for t in tables] == ["첫째", "둘째", "셋째"]


def test_hwpx_multi_paragraph_cell_joined_with_space(tmp_path):
    p = make_hwpx(tmp_path / "a.hwpx", [[(0, 0, 1, 1, "∘가\n∘나")]])
    [t] = read_tables(p)
    assert t[0][0] == "∘가 ∘나"


def test_xlsx_fills_merged_cells(tmp_path):
    p = make_xlsx(
        tmp_path / "a.xlsx",
        {"A1": "부서", "B1": "담당자", "A2": "교무부", "B2": "김○○", "B3": "이○○"},
        ["A2:A3"],
    )
    [t] = read_tables(p)
    assert [r[0] for r in t] == ["부서", "교무부", "교무부"]
    assert [r[1] for r in t] == ["담당자", "김○○", "이○○"]


def test_xlsx_inline_and_shared_strings(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", {"A1": "공유", "B1": "직접"}, [], inline={"B1"})
    [t] = read_tables(p)
    assert t[0] == ["공유", "직접"]


@pytest.mark.parametrize("name", ["a.hwp", "a.pdf"])
def test_hwp_and_pdf_raise_unsupported(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"x")
    with pytest.raises(UnsupportedFile):
        read_tables(p)
