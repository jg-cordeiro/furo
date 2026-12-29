"""Ready-made artwork. Used when the Writer cannot get one approved in three attempts."""
from __future__ import annotations

from html import escape as e

from ..language import tr
from ..schemas import Artwork

# (English, Portuguese)
GAP = ("Fill the gap", "Manchete furada")
FULL = ("The full headline", "Manchete completa")
FAKE = ("Spot the fake", "Qual é a falsa?")
CHECKED = ("Checked for you", "Apurado para você")
FALSE = ("False", "Falso")


def labels() -> list[str]:
    return [tr(*x) for x in (GAP, FULL, FAKE, CHECKED, FALSE)]


def was_fake(letter: str) -> str:
    return tr(f"{letter} was the fake.", f"A {letter} era a falsa.")

_BASE = """
.top{position:absolute;left:56px;right:56px;top:42px;display:flex;justify-content:space-between;align-items:center}
.logo{width:170px}.tag{font:600 34px/1 var(--text)}
.h{font-family:var(--headline);font-weight:600;letter-spacing:-.034em;line-height:1.06;text-wrap:balance}
"""


def _fit(text: str, steps: list[tuple[int, int]]) -> int:
    return next((px for lim, px in steps if len(text) <= lim), steps[-1][1])


def gap(before: str, after: str) -> Artwork:
    px = _fit(before + after, [(38, 100), (58, 84), (200, 68)])
    return Artwork(size="card", alt=f"{tr(*GAP)}: {before} (...) {after}", css=_BASE + f"""
.h{{position:absolute;left:56px;right:300px;top:150px;font-size:{px}px;line-height:1.16}}
.hole{{display:inline-block;width:2.1em;height:.86em;border-radius:99px;background:var(--milk);box-shadow:inset 0 0 0 7px var(--ink);vertical-align:-.12em}}
.peek{{position:absolute;right:40px;bottom:40px;width:230px}}
""", html=f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{tr(*GAP)}</span></div>'
          f'<h1 class="h">{e(before)} <span class="hole"></span> {e(after)}</h1><div class="peek" data-peek="thinking"></div>')


def gap_reveal(sentence: str, source: str) -> Artwork:
    px = _fit(sentence, [(40, 96), (62, 80), (200, 62)])
    return Artwork(size="card", alt=f"{tr(*FULL)}: {sentence}. {source}", css=_BASE + f"""
.h{{position:absolute;left:56px;right:300px;top:150px;font-size:{px}px}}
.f{{position:absolute;left:56px;bottom:52px;font:600 38px/1.1 var(--text)}}
.peek{{position:absolute;right:40px;bottom:40px;width:230px}}
""", html=f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{tr(*FULL)}</span></div>'
          f'<h1 class="h">{e(sentence)}</h1><p class="f">{e(source)}</p><div class="peek" data-peek="you-called-it"></div>')


def news(headline: str, outlet: str, light: str = "first-light") -> Artwork:
    """Wide: the news cards have text, and then WhatsApp crops the picture to 17:10."""
    return Artwork(size="wide", alt=f"{headline} ({outlet})", css=_BASE + f"#stage{{background:var(--{light})}}.h{{font-size:{_fit(headline, [(40, 112), (80, 100), (200, 80)])}px}}" + """
.disc{position:absolute;width:900px;height:900px;border-radius:50%;right:-330px;bottom:-420px;background:var(--glow)}
.logo{position:absolute;left:76px;top:62px;width:170px}
.h{position:absolute;left:76px;right:76px;top:180px}
.f{position:absolute;left:76px;bottom:66px;font:600 42px/1.1 var(--text)}
""", html=f'<div class="disc"></div><div class="logo" data-logo="color"></div><h1 class="h">{e(headline)}</h1><p class="f">{e(outlet)}</p>')


def fake_template() -> Artwork:
    """Square: these cards have no text, and then WhatsApp shows the picture as a square."""
    return Artwork(size="square", alt=tr(*FAKE) + " {{letter}}: {{headline}}", css=_BASE + """
#stage{background:var(--clear)}
.top{left:72px;right:72px;top:68px}.logo{width:200px}.tag{font-size:46px}
.box{position:absolute;left:60px;right:60px;top:210px;height:570px;background:var(--milk);border-radius:56px;padding:0 60px;display:flex;align-items:center}
.box .h{font-size:92px}
.letter{position:absolute;left:72px;bottom:64px;width:190px;height:190px;border-radius:50%;background:var(--ink);color:var(--air);display:grid;place-items:center;font:800 116px/1 var(--display)}
.peek{position:absolute;right:72px;bottom:58px;width:200px}
""", html=f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{tr(*FAKE)}</span></div>'
          '<div class="box"><h1 class="h">{{headline}}</h1></div><div class="letter">{{letter}}</div><div class="peek" data-peek="thinking"></div>')


def fake_reveal(letter: str, headline: str) -> Artwork:
    return Artwork(size="square", alt=f"{was_fake(letter)} {headline}", css=_BASE + """
#stage{background:var(--clear)}
.top{left:72px;right:72px;top:68px}.logo{width:200px}.tag{font-size:46px}
.g{position:absolute;left:72px;top:220px;font:800 118px/1 var(--display);letter-spacing:-.03em}
.box{position:absolute;left:60px;right:60px;bottom:60px;height:600px;background:var(--milk);border-radius:56px;padding:56px 60px;display:flex;flex-direction:column;justify-content:space-between}
.stamp{align-self:flex-start;padding:16px 38px;border-radius:99px;background:var(--ink);color:var(--air);font:800 62px/1 var(--display)}.box .h{font-size:86px}
""", html=f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{tr(*FAKE)}</span></div>'
          f'<p class="g">{e(was_fake(letter))}</p><div class="box"><p class="stamp">{tr(*FALSE)}</p><h1 class="h">{e(headline)}</h1></div>')


SIGNS = {"true": "true-or-settled", "false": "false", "missing_context": "waiting-or-missing-context",
          "unconfirmed": "cant-tell-yet"}


def verdict(key: str, label: str, claim: str, source: str) -> Artwork:
    return Artwork(size="square", alt=f"{label}: {claim}. {source}", css=_BASE + f"""
#stage{{background:var(--overcast)}}
.q{{position:absolute;left:60px;right:60px;top:190px;font-size:{_fit(claim, [(70, 60), (110, 52), (300, 44)])}px;line-height:1.16;font-weight:550}}
.box{{position:absolute;left:44px;right:44px;top:530px;height:270px;background:var(--milk);border-radius:44px;padding:0 48px;display:flex;align-items:center;gap:40px}}
.sign{{width:130px;flex:none}}.box .h{{font-size:{_fit(label, [(8, 170), (12, 120), (30, 88)])}px}}
.f{{position:absolute;left:60px;right:330px;bottom:70px;font-weight:600;font-size:42px}}
.peek{{position:absolute;right:56px;bottom:56px;width:190px}}
""", html=f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{tr(*CHECKED)}</span></div>'
          f'<p class="q">“{e(claim)}”</p><div class="box"><div class="sign" data-sign="{SIGNS[key]}"></div>'
          f'<h1 class="h">{e(label)}</h1></div><p class="f">{e(source)}</p>'
          f'<div class="peek" data-peek="{"looking-up" if key == "unconfirmed" else "reading"}"></div>')
