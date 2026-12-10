"""아이콘(upmu/upmu.ico — 창·설치 파일·바로 가기에 쓴다)을 한 번 만든다. 결과 파일을 커밋하므로 다시 돌릴 일은 드물다.

실행: .venv/Scripts/python packaging/make_icon.py   (개발용 Pillow 필요)
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "upmu" / "upmu.ico"
BLUE = (47, 111, 181, 255)
WHITE = (255, 255, 255, 255)
PALE = (190, 210, 235, 255)


def draw(size: int = 256) -> Image.Image:
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8 * s, 8 * s, 248 * s, 248 * s], radius=44 * s, fill=BLUE)
    # 접힌 귀퉁이가 있는 흰 문서
    left, top, right, bottom, fold = 64 * s, 40 * s, 192 * s, 216 * s, 40 * s
    d.polygon([(left, top), (right - fold, top), (right, top + fold), (right, bottom), (left, bottom)], fill=WHITE)
    d.polygon([(right - fold, top), (right - fold, top + fold), (right, top + fold)], fill=PALE)
    for i, width in enumerate((96, 96, 72, 96, 56)):
        y = (96 + i * 22) * s
        d.rounded_rectangle([84 * s, y, (84 + width) * s, y + 10 * s], radius=5 * s, fill=BLUE)
    return img


def main() -> None:
    draw(256).save(OUT, sizes=[(256, 256), (48, 48), (32, 32), (16, 16)])
    print(OUT.name, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
