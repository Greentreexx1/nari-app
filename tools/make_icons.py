#!/usr/bin/env python3
"""NARI v2.2 앱 아이콘 생성기 — 로즈골드 · 앰버 스튜디오 웨이브.

원본: /workspace/downloads/nari-icon-b-color-1-amber.png (1024x1024 풀블리드 다크 배경)
- 웨이브 바가 중앙 80% 원형 안전영역 안(가로 약 47%, 세로 약 47%)에 있어
  원형·스쿠아클·마스크 잘림 없이 maskable 에도 그대로 쓸 수 있다.
- 산출물: web/icon-192.png, web/icon-512.png, web/icon-512-maskable.png
"""
import os
import sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "web"))
DEFAULT_SRC = "/workspace/downloads/nari-icon-b-color-1-amber.png"


def load_source(path):
    im = Image.open(path)
    if im.mode != "RGB":
        bg = Image.new("RGB", im.size, (11, 12, 13))
        if im.mode in ("RGBA", "LA"):
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
    w, h = im.size
    if w != h:
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        im = im.crop((left, top, left + side, top + side))
    if im.size[0] != 1024:
        im = im.resize((1024, 1024), Image.LANCZOS)
    return im


def centered_icon(src, size, maskable=False):
    """중앙 정렬 + LANCZOS 리사이즈. maskable 은 안전영역(중앙 80% 원) 안에 들어오는지 확인."""
    im = src.resize((size, size), Image.LANCZOS)
    # maskable 안전영역 점검: 중앙 원(지름 80%) 밖으로 밝은 픽셀이 거의 없는지 확인용 로그
    if maskable:
        px = im.load()
        r = size * 0.40
        c = size / 2.0
        brightest = 0
        for y in range(0, size, 4):
            for x in range(0, size, 4):
                if (x - c) ** 2 + (y - c) ** 2 > r * r:
                    v = max(px[x, y][:3])
                    if v > brightest:
                        brightest = v
        print(f"  maskable {size}px: outside-safe-zone max luminance = {brightest}")
    return im


def main():
    src_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC
    os.makedirs(OUT, exist_ok=True)
    src = load_source(src_path)
    centered_icon(src, 512, False).save(os.path.join(OUT, "icon-512.png"), "PNG", optimize=True)
    centered_icon(src, 192, False).save(os.path.join(OUT, "icon-192.png"), "PNG", optimize=True)
    centered_icon(src, 512, True).save(os.path.join(OUT, "icon-512-maskable.png"), "PNG", optimize=True)
    print("icons written:", OUT)
    for name in ("icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        p = os.path.join(OUT, name)
        im = Image.open(p)
        print(f"  {name}: {im.size} {im.mode} {os.path.getsize(p)} bytes")


if __name__ == "__main__":
    main()
