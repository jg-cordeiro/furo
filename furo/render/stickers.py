"""Animated Peek stickers for the welcome. Drawn once with `furo render-onboarding`: WebP, 512×512, under 500 KB (WhatsApp's limits)."""
from __future__ import annotations

import io
import re
from math import cos, pi, sin
from pathlib import Path

from PIL import Image

from .engine import Renderer, svgs

SIZE, FPS, SECONDS, MAX_BYTES = 512, 15, 2.4, 500_000
_COLORS = ["#FF9277", "#FFE394", "#A9D2FF", "#BFECD6", "#FFB9CB", "#CBBBFF"]


def _ease(t: float, a: float, b: float) -> float:
    """0 before a, 1 after b, smooth in between."""
    x = min(1.0, max(0.0, (t - a) / (b - a)))
    return x * x * (3 - 2 * x)


def _bump(t: float, a: float, b: float) -> float:
    return sin(pi * (t - a) / (b - a)) if a < t < b else 0.0


def _bar(cx: float, h: float, cy: float = -3) -> str:
    return f'<rect x="{cx - 5.25:.2f}" y="{cy - h / 2:.2f}" width="10.5" height="{h:.2f}" rx="{min(5.25, h / 2):.2f}" fill="#fff"/>'


def _smile(cx: float) -> str:
    return f'<path d="M{cx - 6.8} .6Q{cx} -12 {cx + 6.8} .6" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'


def _eyes(dx: float = 0, open_l: float = 1, open_r: float = 1, dy: float = 0) -> str:
    return _bar(-10.5 + dx, max(5, 24 * open_l), -3 + dy) + _bar(14.5 + dx, max(5, 24 * open_r), -3 + dy)


def _peek(eyes: str, x: float = 0, y: float = 0, rot: float = 0, squash: float = 0) -> str:
    body = re.search(r"<path[^>]*/>", svgs()["peek-hello"])[0]  # type: ignore[index]
    body = body.replace("/>", ' stroke="#fff" stroke-width="7" stroke-linejoin="round" paint-order="stroke"/>')  # Ink vanishes on dark mode
    return (f'<g transform="translate({x:.2f} {y:.2f}) translate(0 44) rotate({rot:.2f}) scale({1 + squash:.3f} {1 - squash:.3f}) translate(0 -44)">'
            f"{body}{eyes}</g>")


def hello(t: float) -> str:
    """Hops in place, sways like a wave, and winks."""
    sway = sin(2 * pi * 3 * _ease(t, .15, .72)) * 13
    hop = _bump(t, .02, .15)
    wink = _bump(t, .76, .92)
    return _peek(_eyes(sway * .25, 1, 1 - wink), y=-15 * hop, rot=sway + 7 * wink, squash=.09 * _bump(t, .15, .21))


def correct(t: float) -> str:
    """Three jumps with confetti."""
    p = (t * 3) % 1
    jump, land = _bump(p, .12, .82), _bump(p, .82, 1) + _bump(p, 0, .12)
    bits = ""
    for i in range(14):
        a, q = 2 * pi * i / 14 + .2, (t + i * .071) % 1
        r, fade = 34 + 40 * _ease(q, 0, .8), sin(pi * q)
        cx, cy = 2 + r * cos(a), -4 + r * sin(a) + 14 * q * q
        bits += f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{4.6 * fade:.2f}" fill="{_COLORS[i % 6]}" stroke="#fff" stroke-width="{1.6 * fade:.2f}"/>'
    return bits + _peek(_smile(-10.5) + _smile(14.5), y=-17 * jump, rot=7 * sin(2 * pi * t * 1.5) * jump, squash=.11 * land - .05 * jump)


def wrong(t: float) -> str:
    """Shakes its head, looks aside a little embarrassed, and perks up."""
    shake = sin(2 * pi * 3 * _ease(t, .02, .4)) * 7
    shy = _ease(t, .42, .54) * (1 - _ease(t, .84, .96))
    blink = _bump(t, .64, .72)
    return _peek(_eyes(shake * .6 + 6 * shy, 1 - .25 * shy - .7 * blink, 1 - .45 * shy - .5 * blink, 3 * shy), x=shake, rot=-9 * shy, squash=.07 * shy)


STICKERS = {"hello": hello, "correct": correct, "wrong": wrong}


async def build(folder: Path) -> list[Path]:
    r = Renderer()
    done = []
    try:
        page = await (await r._get_browser()).new_page(viewport={"width": SIZE, "height": SIZE})
        await page.set_content('<style>*{margin:0}svg{display:block}</style><body></body>')
        total = round(FPS * SECONDS)
        for name, draw in STICKERS.items():
            frames = []
            for i in range(total):
                await page.evaluate("s => { document.body.innerHTML = s }",
                                    f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="-70 -76 144 144">{draw(i / total)}</svg>')
                frames.append(Image.open(io.BytesIO(await page.screenshot(omit_background=True))).convert("RGBA"))
            f = folder / f"sticker-{name}.webp"
            frames[0].save(f, save_all=True, append_images=frames[1:], duration=round(1000 / FPS), loop=0, quality=80, method=4)
            if f.stat().st_size > MAX_BYTES:
                raise RuntimeError(f"{f.name} has {f.stat().st_size // 1000} KB; WhatsApp accepts {MAX_BYTES // 1000}")
            done.append(f)
    finally:
        await r.close()
    return done
