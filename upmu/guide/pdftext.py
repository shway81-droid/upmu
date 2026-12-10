"""pypdf로 공문 PDF의 글자를 읽되, 표의 칸마다 줄을 나눈다.

사본 extract.py는 PyMuPDF가 칸마다 줄을 나눠 준다고 보고 글자를 읽는다('수신' 다음 줄이 수신처 등).
pypdf의 기본 읽기는 한 줄에 놓인 칸을 띄어쓰기 하나로 붙여 버려 기안자·수신처·본문 요지를 못 찾는다.
그래서 글자 조각의 위치를 보고, 앞 조각 끝에서 글자 폭보다 멀리 떨어진 조각은 새 줄로 둔다.
(실측 2026-12-09: 공문 765건에서 결재일·기안자·수신처·근거·붙임이 PyMuPDF 결과와 모두 같고,
본문 요지는 762건이 같음. PyMuPDF는 AGPL이라 넣지 않는다.)
"""
from pypdf import PdfReader

GAP = 0.8      # 글자 크기의 이 배보다 떨어지면 다른 칸
BASELINE = 0.3  # 글자 크기의 이 배보다 높이가 달라지면 다른 줄

Chunk = tuple[str, float, float, float]  # 글자, x, y, 글자 크기


def _width(text: str, size: float) -> float:
    return sum(size if ord(c) > 0x2E80 else size * 0.5 for c in text)


def cells_from_chunks(chunks: list[Chunk]) -> list[str]:
    lines: list[str] = []
    cur = ""
    last: tuple[float, float] | None = None  # (y, 끝 x)

    def flush() -> None:
        nonlocal cur
        if cur.strip():
            lines.append(cur.strip())
        cur = ""

    for text, x, y, size in chunks:
        if not text:
            continue
        if "\n" in text:
            for i, part in enumerate(text.split("\n")):
                if i:
                    flush()
                    last = None
                cur += part
            continue
        if last is not None and (abs(y - last[0]) > size * BASELINE or x - last[1] > size * GAP):
            flush()
        cur += text
        last = (y, x + _width(text, size))
    flush()
    return lines


def read_pdf_cells(path) -> tuple[str, int]:
    """사본 extract.read_pdf 자리에 넣는 함수. (글자, 쪽수)."""
    reader = PdfReader(path)
    lines: list[str] = []
    for page in reader.pages:
        chunks: list[Chunk] = []
        page.extract_text(visitor_text=lambda t, cm, tm, fd, fs: chunks.append((t, tm[4], tm[5], fs)))
        lines += cells_from_chunks(chunks)
    return "\n".join(lines), len(reader.pages)
