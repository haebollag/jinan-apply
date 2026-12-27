#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""진안 구인·지원사업(apply.jin-an.kr) PWA 아이콘 5종을 Pillow로 직접 렌더링 (외부 이미지 API 사용 안 함).

디자인: 로열 블루 그라데이션 위에 하얀 공고 카드 —
파란 제목 줄 + 에메랄드 체크 배지(지원·모집), 마감을 알리는 코랄 점.
진안 달력(한지빛 달력)과 같은 둥근 사각형 패밀리 룩이되 색과 그림은 다르다.
"""
from PIL import Image, ImageDraw

BLUE_TOP = (37, 99, 235)    # #2563EB
BLUE_BOT = (23, 64, 175)    # #1740AF
EMERALD = (22, 163, 74)     # #16A34A
CORAL = (239, 68, 68)       # #EF4444
WHITE = (255, 255, 255)
LINE = (203, 213, 225)      # slate-300
SOFT = (239, 246, 255)      # #EFF6FF


def _check(d, cx, cy, r, width):
    """에메랄드 원 안의 흰 체크 표시."""
    pts = [
        (cx - r * 0.46, cy + r * 0.02),
        (cx - r * 0.12, cy + r * 0.36),
        (cx + r * 0.50, cy - r * 0.34),
    ]
    d.line(pts, fill=WHITE, width=width, joint="curve")
    for p in (pts[0], pts[-1]):
        d.ellipse([p[0] - width / 2, p[1] - width / 2, p[0] + width / 2, p[1] + width / 2], fill=WHITE)


def render(size, maskable=False, apple=False):
    S = size * 4
    k = 0.80 if maskable else 0.92
    radius = 0 if (maskable or apple) else int(S * 0.225)

    # 대각선 느낌의 세로 그라데이션 배경 (로열 블루)
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        c = tuple(int(BLUE_TOP[i] * (1 - t) + BLUE_BOT[i] * t) for i in range(3))
        gd.line([(0, y), (S, y)], fill=c + (255,))

    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, S - 1, S - 1], radius=radius, fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    def P(v):
        """1024 기준 좌표 → 실제 픽셀 (가운데 정렬 + k 배율)"""
        return int((512 + (v - 512) * k) * S / 1024)

    def box(x0, y0, x1, y1):
        return [P(x0), P(y0), P(x1), P(y1)]

    #뒤에 살짝 비치는 밝은 원 (깊이감)
    d.ellipse(box(520, 470, 1080, 1030), fill=tuple(min(255, c + 26) for c in (37, 99, 235)) + (90,))

    # 하얀 공고 카드
    d.rounded_rectangle(box(190, 236, 834, 788), radius=P(190 + 92) - P(190), fill=WHITE)

    # 카드 위쪽: 파란 제목 줄 + 코랄 마감 점
    d.rounded_rectangle(box(258, 318, 566, 372), radius=27, fill=BLUE_TOP)
    rr = P(724) - P(680)
    d.ellipse(box(680, 314, 724, 358), fill=CORAL)

    # 목록 줄 3개 (점 + 회색 선)
    for i, y in enumerate((462, 566, 670)):
        dot_col = EMERALD if i == 0 else BLUE_TOP
        d.ellipse(box(262, y - 22, 306, y + 22), fill=dot_col)
        x1 = 556 if i == 1 else (630 if i == 0 else 470)
        d.rounded_rectangle(box(340, y - 15, x1, y + 15), radius=15, fill=LINE if i else SOFT)
        if i == 0:
            d.rounded_rectangle(box(340, y - 15, x1, y + 15), radius=15, fill=BLUE_TOP)

    # 에메랄드 체크 배지 (오른쪽 아래에 살짝 걸치게)
    cx, cy, r = 760, 706, 138
    d.ellipse(box(cx - r - 16, cy - r - 16, cx + r + 16, cy + r + 16), fill=WHITE)
    d.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=EMERALD)
    _check(d, P(cx), P(cy), (P(cx + r * 0.56) - P(cx)), max(4, (P(cx + r * 0.16) - P(cx))))

    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    render(192).save(os.path.join(root, "icon-192.png"))
    render(512).save(os.path.join(root, "icon-512.png"))
    render(512, maskable=True).save(os.path.join(root, "icon-maskable-512.png"))
    render(180, apple=True).convert("RGB").save(os.path.join(root, "apple-touch-icon.png"))
    render(32).save(os.path.join(root, "favicon-32.png"))
    print("icons done")
