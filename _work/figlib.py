# -*- coding: utf-8 -*-
"""Tiny drawing helper for flowchart figures (2x supersampled, output ~1500px wide)."""
import os
from PIL import Image, ImageDraw, ImageFont

S = 2
TS = 1.32   # global text scale: fonts are rendered larger relative to the layout
FONT_DIR = "C:/Windows/Fonts/"
FONTS = {
    "song": "simsun.ttc",
    "hei": "simhei.ttf",
    "kai": "simkai.ttf",
    "yahei": "msyh.ttc",
    "yaheib": "msyhbd.ttc",
}

INK = (32, 48, 68)
GRAY_TXT = (95, 105, 118)
WHITE = (255, 255, 255)

BLUE = (231, 240, 252)
BLUE_E = (74, 124, 184)
BLUE_D = (52, 92, 146)
ORANGE = (253, 238, 227)
ORANGE_E = (208, 124, 62)
GREEN = (232, 246, 236)
GREEN_E = (66, 148, 104)
PURPLE = (242, 238, 250)
PURPLE_E = (116, 94, 172)
GRAY = (243, 245, 248)
GRAY_E = (150, 160, 174)
RED = (252, 235, 235)
RED_E = (194, 78, 78)
YELLOW = (255, 248, 226)
YEL_E = (198, 162, 50)
TEAL = (230, 245, 245)
TEAL_E = (52, 140, 140)

_cache = {}


def font(name, size):
    key = (name, size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(FONT_DIR + FONTS[name], size)
    return _cache[key]


class Canvas:
    def __init__(self, w, h, bg=WHITE):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.img)

    # ---------- primitives ----------
    def rr(self, x, y, w, h, fill=WHITE, outline=GRAY_E, r=10, ow=2):
        self.d.rounded_rectangle(
            [x * S, y * S, (x + w) * S, (y + h) * S],
            radius=r * S, fill=fill, outline=outline, width=max(1, int(ow * S)),
        )

    def rect(self, x, y, w, h, fill=WHITE, outline=None, ow=2):
        self.d.rectangle(
            [x * S, y * S, (x + w) * S, (y + h) * S],
            fill=fill, outline=outline, width=max(1, int(ow * S)) if outline else 0,
        )

    def line(self, pts, color=GRAY_E, width=2, dash=None):
        w = max(1, int(width * S))
        if dash:
            self._dashed(pts, color, w, dash)
            return
        self.d.line([(p[0] * S, p[1] * S) for p in pts], fill=color, width=w, joint="curve")

    def _dashed(self, pts, color, w, dash):
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dx, dy = x2 - x1, y2 - y1
            dist = (dx * dx + dy * dy) ** 0.5
            if dist == 0:
                continue
            ux, uy = dx / dist, dy / dist
            t = 0.0
            on = True
            while t < dist:
                seg = dash if on else dash * 0.6
                t2 = min(t + seg, dist)
                if on:
                    self.d.line(
                        [(x1 + ux * t) * S, (y1 + uy * t) * S, (x1 + ux * t2) * S, (y1 + uy * t2) * S],
                        fill=color, width=w,
                    )
                t = t2
                on = not on

    def arrow(self, p1, p2, color=GRAY_E, width=2, head=9, dash=None):
        """Straight arrow p1 -> p2 with a filled triangular head."""
        import math
        x1, y1 = p1
        x2, y2 = p2
        ang = math.atan2(y2 - y1, x2 - x1)
        hx, hy = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
        self.line([p1, (hx, hy)], color, width, dash=dash)
        left = (hx - head * 0.55 * math.cos(ang - math.pi / 2),
                hy - head * 0.55 * math.sin(ang - math.pi / 2))
        right = (hx - head * 0.55 * math.cos(ang + math.pi / 2),
                 hy - head * 0.55 * math.sin(ang + math.pi / 2))
        self.d.polygon([(x2 * S, y2 * S), (left[0] * S, left[1] * S), (right[0] * S, right[1] * S)],
                       fill=color)

    def poly_arrow(self, pts, color=GRAY_E, width=2, head=9, dash=None):
        """Elbow arrow through pts; head at the last point."""
        body = pts[:-1] + [pts[-1]]
        self.line(body[:-1] + [pts[-1]], color, width, dash=dash)
        self.arrow(pts[-2], pts[-1], color, width, head)

    def text(self, x, y, s, size=16, fn="song", color=INK, anchor="mm"):
        self.d.text((x * S, y * S), s, font=font(fn, int(size * TS * S)), fill=color, anchor=anchor)

    def wrap(self, x, y, w, s, size=14, fn="song", color=INK, lh=None, align="center", anchor_top=True):
        """Draw wrapped text inside a box of width w; returns height used."""
        f = font(fn, int(size * TS * S))
        lines = []
        cur = ""
        for ch in s:
            if ch == "\n":
                lines.append(cur); cur = ""
                continue
            if f.getlength(cur + ch) / S > w:
                lines.append(cur); cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        lh = lh or size * TS * 1.42
        total = lh * len(lines)
        cy = y if anchor_top else y - total / 2 + lh / 2
        for i, ln in enumerate(lines):
            xx = x + w / 2 if align == "center" else x
            self.text(xx, cy + lh * (i + 0.5), ln, size=size, fn=fn, color=color,
                      anchor="mm" if align == "center" else "lm")
        return total

    def box(self, x, y, w, h, title, desc=None, fill=BLUE, edge=BLUE_E, tsize=16, dsize=12,
            r=10, fn="hei", dcolor=GRAY_TXT, ow=2):
        self.rr(x, y, w, h, fill, edge, r, ow)
        if desc:
            self.wrap(x + 10, y + h * 0.30, w - 20, title, tsize, fn, INK, anchor_top=False)
            self.wrap(x + 10, y + h * 0.66, w - 20, desc, dsize, "song", dcolor, anchor_top=False)
        else:
            self.wrap(x + 10, y + h / 2, w - 20, title, tsize, fn, INK, anchor_top=False)

    def badge(self, cx, cy, num, color=BLUE_D, r=13, size=14):
        self.d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=color)
        self.text(cx, cy + 0.5, str(num), size=size, fn="hei", color=WHITE)

    def save(self, path):
        img = self.img.resize((self.w, self.h), Image.LANCZOS)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img.save(path, dpi=(300, 300))
        return path
