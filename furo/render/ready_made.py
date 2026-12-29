"""The pieces of the brand book, with its measures. News covers always use them; games and fact-checks use them when the Writer's artwork is not approved."""
from __future__ import annotations

from html import escape as e

from ..language import tr
from ..schemas import Artwork

# (English, Portuguese)
GAP = ("Fill the gap", "Manchete furada")
FULL = ("The full headline", "Manchete completa")
FAKE = ("Spot the fake", "Qual é a falsa?")
CHECKED = ("Checked for you", "Apurado para você")
SENT = ("You sent:", "Você mandou:")
FALSE = ("False", "Falso")
PHOTO = ("Photo:", "Foto:")


def labels() -> list[str]:
    return [tr(*x) for x in (GAP, FULL, FAKE, CHECKED, SENT, FALSE, PHOTO)]


def was_fake(letter: str) -> str:
    return tr(f"{letter} was the fake.", f"A falsa era a {letter}.")


_BASE = """
.top{position:absolute;left:60px;right:60px;top:52px;display:flex;justify-content:space-between;align-items:center}
.logo{width:194px}.tag{font:600 40px/1 var(--text)}
.h{font-family:var(--headline);font-weight:600;letter-spacing:-.034em;word-spacing:.02em;line-height:1;text-wrap:balance}
.panel{background:rgba(255,255,255,.95);border-radius:44px;box-shadow:0 24px 60px -30px rgba(40,30,70,.35)}
.credit{font:500 34px/1.15 var(--mono);letter-spacing:-.04em}
.peek{position:absolute}
"""


def _fit(text: str, steps: list[tuple[int, int]], width: int = 0) -> int:
    """The size for this much text. With `width`, the longest word also has to fit in the column."""
    px = next((px for lim, px in steps if len(text) <= lim), steps[-1][1])
    return min(px, int(width / (.53 * max(map(len, text.split()), default=1)))) if width else px


def _lines(text: str, chars: float) -> int:
    lines, used = 1, 0
    for w in text.split():
        if used and used + 1 + len(w) > chars:
            lines, used = lines + 1, 0
        used += len(w) + (used > 0)
    return lines


def _beside(text: str, height: int, width: int, steps: tuple[int, ...] = (104, 84, 78, 72, 62)) -> int | None:
    """The largest size at which the headline fits in the column beside the photo. None when no size does."""
    return next((px for px in steps if max(map(len, text.split())) * .53 * px <= width and _lines(text, width / (.53 * px)) * px <= height), None)


def _top(label: str) -> str:
    return f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{label}</span></div>'


def _credit(credit: str, width: int) -> tuple[str, int]:
    """The line under the outlet, and how much height it takes from the headline. The outlet's own photo has no line: its name is already there."""
    if not credit:
        return "", -38
    text = f"{tr(*PHOTO)} {credit}"
    px = max(30, min(34, int(width / (.565 * len(text)))))
    return f'<p class="credit" style="font-size:{px}px">{e(text)}</p>', 0 if len(text) * .565 * px <= width else 38


def _signed(outlet: str, width: int) -> str:
    """The outlet under a photo. A long address gets smaller, so it never touches the hole."""
    return f'<p style="font-size:{max(28, min(44, int(width / (.5 * len(outlet)))))}px">{e(outlet)}</p>'


def gap(before: str, after: str) -> Artwork:
    px = _fit(before + after, [(34, 112), (76, 84), (200, 72)], 780)
    return Artwork(size="card", alt=f"{tr(*GAP)}: {before} (...) {after}", css=_BASE + f"""
#stage{{--halo:.86 .72 .36}}
.h{{position:absolute;left:60px;right:340px;top:172px;font-size:{px}px;line-height:1.08}}
.hole{{display:inline-block;width:2.1em;height:.8em;border-radius:99px;background:var(--milk);box-shadow:inset 0 0 0 7px var(--ink);vertical-align:-.1em}}
.peek{{right:60px;bottom:52px;width:250px}}
""", html=_top(tr(*GAP)) + f'<h1 class="h">{e(before)} <span class="hole"></span> {e(after)}</h1><div class="peek" data-peek="thinking"></div>')


def gap_reveal(sentence: str, source: str, credit: str | None = None) -> Artwork:
    """With `credit`, which is empty when the photo belongs to the outlet, there is a photo of the story. A long headline does not fit beside it."""
    alt = f"{tr(*FULL)}: {sentence}. {source}"
    if credit is not None and (px := _beside(sentence, 385 - _credit(credit, 530)[1], 530, (104, 84, 78, 72))):
        return _story_card(sentence, source, credit, alt, px)
    px = _fit(sentence, [(34, 112), (76, 84), (200, 72)], 780)
    return Artwork(size="card", alt=alt, css=_BASE + f"""
#stage{{--halo:.86 .72 .36}}
.h{{position:absolute;left:60px;right:340px;top:160px;font-size:{px}px}}
.f{{position:absolute;left:60px;bottom:50px;font:600 44px/1 var(--text)}}
.peek{{right:60px;bottom:52px;width:250px}}
""", html=_top(tr(*FULL)) + f'<h1 class="h">{e(sentence)}</h1><p class="f">{e(source)}</p><div class="peek" data-peek="you-called-it"></div>')


def _story_card(headline: str, outlet: str, credit: str, alt: str, px: int) -> Artwork:
    return Artwork(size="card", alt=alt, css=_BASE + f"""
#stage{{background:var(--from-photo);--photo:580}}
.h{{position:absolute;left:72px;width:530px;top:60px;font-size:{px}px}}
.f{{position:absolute;left:72px;width:530px;bottom:50px;font:600 44px/1.1 var(--text)}}.credit{{margin-top:8px}}
""", html=f'<h1 class="h">{e(headline)}</h1><div class="f">{_signed(outlet, 530)}{_credit(credit, 530)[0]}</div>')


def news(headline: str, outlet: str, light: str = "first-light", credit: str | None = None) -> Artwork:
    """Wide: the news cards have text, and then WhatsApp crops the picture to 17:10. Nothing important in the margin it cuts.
    With `credit`, which is empty when the photo belongs to the outlet, a real photo in the hole lights the page and goes all the way to the edges. Without one, Peek takes its place. Heavy news (`overcast`) has no Peek and no glow."""
    heavy, column = light == "overcast", 471
    if credit is None:
        width = 1010 if heavy else 600
        px = _beside(headline, 380, width, (120, 96, 84, 72) if heavy else (84, 72, 62)) or 54
        peek = "" if heavy else '<div class="peek" data-peek="reading"></div>'
        return Artwork(size="wide", alt=f"{headline} ({outlet})", css=_BASE + f"""
#stage{{background:var(--{light}){"" if heavy else ";--halo:.78 .52 .42"}}}
.logo{{position:absolute;left:76px;top:62px;width:170px}}
.h{{position:absolute;left:76px;width:{width}px;top:172px;font-size:{px}px}}
.f{{position:absolute;left:76px;bottom:64px;font:600 44px/1 var(--text)}}
.peek{{right:84px;top:142px;width:396px}}
""", html=f'<div class="logo" data-logo="color"></div><h1 class="h">{e(headline)}</h1><p class="f">{e(outlet)}</p>{peek}')
    line, extra = _credit(credit, column)
    return Artwork(size="wide", alt=f"{headline} ({outlet})", css=_BASE + f"""
#stage{{background:var(--{"overcast" if heavy else "from-photo"});--photo:640}}
.h{{position:absolute;left:76px;width:{column}px;top:72px;font-size:{_beside(headline, 420 - extra, column) or 54}px}}
.f{{position:absolute;left:76px;width:{column}px;bottom:64px;font:600 44px/1.1 var(--text)}}.credit{{margin-top:8px}}
""", html=f'<h1 class="h">{e(headline)}</h1><div class="f">{_signed(outlet, column)}{line}</div>')


def fake_template() -> Artwork:
    """Square: these cards have no text, and then WhatsApp shows the picture as a square."""
    return Artwork(size="square", alt=tr(*FAKE) + " {{letter}}: {{headline}}", css=_BASE + """
#stage{background:var(--clear);--halo:.84 .86 .2}
.box{position:absolute;left:44px;right:44px;top:184px;height:600px;padding:0 56px;display:flex;align-items:center}
.box .h{font-size:104px}
.letter{position:absolute;left:60px;bottom:52px;font-size:230px;line-height:.8}
.peek{right:60px;bottom:52px;width:200px}
""", html=_top(tr(*FAKE)) + '<div class="box panel"><h1 class="h">{{headline}}</h1></div><div class="letter h">{{letter}}</div><div class="peek" data-peek="not-sure"></div>')


def fake_reveal(letter: str, headline: str) -> Artwork:
    return Artwork(size="square", alt=f"{was_fake(letter)} {headline}", css=_BASE + f"""
#stage{{background:var(--clear);--halo:.83 .28 .2}}
.g{{position:absolute;left:60px;top:184px;width:680px;font-size:138px}}
.peek{{right:64px;top:186px;width:240px}}
.box{{position:absolute;left:44px;right:44px;bottom:44px;height:530px;padding:48px 56px;display:flex;flex-direction:column;justify-content:space-between}}
.said{{display:flex;align-items:center;gap:24px;font:700 60px/1 var(--text)}}.sign{{width:76px}}
.box .h{{font-size:{_fit(headline, [(60, 96), (200, 84)])}px}}
""", html=_top(tr(*FAKE)) + f'<h1 class="g h">{e(was_fake(letter))}</h1><div class="peek" data-peek="you-called-it"></div>'
          f'<div class="box panel"><div class="said"><div class="sign" data-sign="false"></div><p>{tr(*FALSE)}</p></div><p class="h">{e(headline)}</p></div>')


SIGNS = {"true": "true-or-settled", "false": "false", "missing_context": "waiting-or-missing-context",
          "unconfirmed": "cant-tell-yet"}
_LOOKS = {"true": "reading", "false": "not-sure", "missing_context": "thinking", "unconfirmed": "looking-up"}


def verdict(key: str, label: str, claim: str, source: str, reason: str = "", heavy: bool = False) -> Artwork:
    """The claim, one clear word, the reason, the source and the time. Peek stays out of heavy subjects."""
    peek = "" if heavy else f'<div class="peek" data-peek="{_LOOKS[key]}"></div>'
    return Artwork(size="square", alt=f"{label}: {claim}. {reason} {source}", css=_BASE + f"""
#stage{{background:var(--overcast)}}
.q{{position:absolute;left:60px;right:60px;top:180px;font-size:{_fit(claim, [(100, 48), (115, 44), (300, 40)])}px;line-height:1.2;font-weight:500}}
.box{{position:absolute;left:44px;right:44px;top:412px;height:318px;padding:0 46px;display:flex;align-items:center;gap:40px}}
.sign{{width:150px;flex:none}}.box .h{{font-size:{_fit(label, [(5, 230), (8, 178), (30, 116)])}px;line-height:.95}}
.f{{position:absolute;left:60px;right:{60 if heavy else 330}px;bottom:56px;font-size:44px;line-height:1.2;font-weight:500}}.f b{{display:block;font-size:40px;font-weight:650;margin-top:14px}}
.peek{{right:60px;bottom:56px;width:218px}}
""", html=_top(tr(*CHECKED)) + f'<p class="q">{tr(*SENT)} “{e(claim)}”</p><div class="box panel"><div class="sign" data-sign="{SIGNS[key]}"></div>'
          f'<h1 class="h">{e(label)}</h1></div><div class="f">{f"<p>{e(reason)}</p>" if reason else ""}<b>{e(source)}</b></div>{peek}')
