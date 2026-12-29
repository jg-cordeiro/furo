"""The pictures a new reader gets. They are drawn once with `furo render-onboarding` and shipped with the code."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import NamedTuple

from .. import language
from ..language import tr
from ..schemas import Artwork
from . import ready_made
from .engine import Renderer

FOLDER = Path(__file__).parent / "assets" / "onboarding"


class Topic(NamedTuple):
    name: tuple[str, str]     # on the card and on the button, in (English, Portuguese)
    subject: tuple[str, str]  # how it reads in the profile
    light: str    # the light on the page
    drawing: str  # inside a 400×400 viewBox

    @property
    def label(self) -> str:
        return tr(*self.name)

    @property
    def button(self) -> str:
        return tr(f"I want {self.label}", f"Quero {self.label}")  # 20 characters at most


TOPICS: dict[str, Topic] = {
    "tech": Topic(("Tech", "Tecnologia"), ("technology", "tecnologia"), "clear", """
<g transform="rotate(10 200 200)"><rect x="112" y="40" width="176" height="320" rx="38" fill="#16141F" stroke="#fff" stroke-width="14"/>
<rect x="132" y="62" width="136" height="276" rx="20" fill="#FFE394"/><circle cx="200" cy="92" r="11" fill="#16141F"/>
<rect x="152" y="136" width="96" height="62" rx="14" fill="#fff"/><rect x="152" y="214" width="96" height="18" rx="9" fill="#FF9277"/>
<rect x="152" y="246" width="62" height="18" rx="9" fill="#FF9277"/><circle cx="230" cy="302" r="16" fill="#CBBBFF"/></g>"""),
    "ai": Topic(("AI", "IA"), ("artificial intelligence", "inteligência artificial"), "blossom", """
<path d="M178 60 C190 150 214 176 306 190 C214 204 190 230 178 320 C166 230 142 204 50 190 C142 176 166 150 178 60Z" fill="#16141F" stroke="#fff" stroke-width="16" stroke-linejoin="round"/>
<path d="M306 40 C311 78 321 88 358 94 C321 100 311 110 306 148 C301 110 291 100 254 94 C291 88 301 78 306 40Z" fill="#FFE394" stroke="#fff" stroke-width="12" stroke-linejoin="round"/>
<path d="M300 256 C304 288 313 297 346 302 C313 307 304 316 300 348 C296 316 287 307 254 302 C287 297 296 288 300 256Z" fill="#FF9277" stroke="#fff" stroke-width="12" stroke-linejoin="round"/>"""),
    "science": Topic(("Science", "Ciência"), ("science", "ciência"), "first-light", """
<g transform="rotate(-18 200 200)"><circle cx="200" cy="200" r="112" fill="#FF9277" stroke="#fff" stroke-width="14"/>
<circle cx="166" cy="158" r="20" fill="#FFB9CB"/><circle cx="238" cy="140" r="12" fill="#FFB9CB"/><circle cx="176" cy="270" r="14" fill="#FFB9CB"/>
<path d="M92 176 C20 204 8 232 34 244 C90 268 310 236 366 188 C390 166 370 150 308 162" fill="none" stroke="#fff" stroke-width="42" stroke-linecap="round"/>
<path d="M92 176 C20 204 8 232 34 244 C90 268 310 236 366 188 C390 166 370 150 308 162" fill="none" stroke="#CBBBFF" stroke-width="20" stroke-linecap="round"/></g>
<circle cx="336" cy="62" r="13" fill="#16141F"/><circle cx="62" cy="86" r="9" fill="#16141F"/>"""),
    "brazil": Topic(("Brazil", "Brasil"), ("Brazil", "Brasil"), "clear", """
<g transform="rotate(-7 200 200)"><rect x="34" y="82" width="332" height="236" rx="40" fill="#16141F" stroke="#fff" stroke-width="14"/>
<path d="M200 108 L336 200 L200 292 L64 200Z" fill="#FFE394" stroke="#FFE394" stroke-width="14" stroke-linejoin="round"/>
<circle cx="200" cy="200" r="58" fill="#A9D2FF"/><path d="M146 190 C178 176 226 188 254 216" fill="none" stroke="#fff" stroke-width="13"/></g>"""),
    "culture": Topic(("Culture", "Cultura"), ("culture", "cultura"), "blossom", """
<circle cx="200" cy="200" r="158" fill="#16141F" stroke="#fff" stroke-width="14"/>
<circle cx="200" cy="200" r="126" fill="none" stroke="#CBBBFF" stroke-width="5"/><circle cx="200" cy="200" r="100" fill="none" stroke="#CBBBFF" stroke-width="5"/>
<circle cx="200" cy="200" r="70" fill="#FFE394"/><circle cx="200" cy="200" r="17" fill="#fff"/>
<path d="M286 96 C304 112 316 130 322 152" fill="none" stroke="#fff" stroke-width="13" stroke-linecap="round"/>"""),
    "sports": Topic(("Sports", "Esporte"), ("sports", "esporte"), "first-light", """
<g transform="rotate(16 200 200)"><circle cx="200" cy="200" r="150" fill="#FF9277" stroke="#fff" stroke-width="14"/>
<path d="M200 54 L200 346 M54 200 L346 200 M98 96 C152 156 152 244 98 304 M302 96 C248 156 248 244 302 304" fill="none" stroke="#16141F" stroke-width="12" stroke-linecap="round"/></g>"""),
}

_BASE = """
.logo{position:absolute;width:170px;left:60px;top:52px}
.t{position:absolute;font-family:var(--display);font-weight:800;letter-spacing:-.035em;line-height:.98}
.disc{position:absolute;border-radius:50%}.draw,.peek{position:absolute}
"""


def _topic(t: Topic) -> Artwork:
    """Square: these cards have no text, and then WhatsApp shows the picture as a square."""
    return Artwork(size="square", alt=t.label, css=_BASE + f"""
#stage{{background:var(--{t.light})}}
.logo{{width:210px;left:80px;top:76px}}
.disc{{width:1060px;height:1060px;right:-190px;top:-150px;background:var(--glow)}}
.t{{left:80px;bottom:84px;font-size:{240 if len(t.label) < 4 else 158}px}}
.draw{{width:570px;right:90px;top:190px}}
""", html=f'<div class="disc"></div><div class="logo" data-logo="color"></div><div class="draw"><svg viewBox="0 0 400 400">{t.drawing}</svg></div>'
          f'<h1 class="t">{t.label}</h1>')


_READY = ("Your first edition is in the oven.", "Sua primeira edição está no forno.")


def _hello() -> Artwork:
    return Artwork(size="square", alt=tr("Hi, I am furo.", "Oi, eu sou o furo."), css=_BASE + """
#stage{background:var(--clear)}
.disc{width:1120px;height:1120px;left:185px;top:210px;background:var(--glow)}
.t{left:60px;top:176px;font-size:178px}
.peek{width:510px;right:80px;bottom:44px}
""", html='<div class="disc"></div><div class="logo" data-logo="color"></div><h1 class="t">' + tr("Hi, I am<br>furo.", "Oi, eu sou<br>o furo.") + '</h1><div class="peek" data-peek="hello"></div>')


def _question() -> Artwork:
    return Artwork(size="card", alt=tr("Tell me more.", "Me conta mais."), css=_BASE + """
.disc{width:700px;height:700px;right:-90px;top:70px;background:var(--glow)}
.t{left:60px;bottom:64px;font-size:150px}
.peek{width:380px;right:80px;bottom:52px}
""", html='<div class="disc"></div><div class="logo" data-logo="color"></div><h1 class="t">' + tr("Tell me<br>more.", "Me conta<br>mais.") + '</h1><div class="peek" data-peek="looking-up"></div>')


def _ready() -> Artwork:
    return Artwork(size="square", alt=tr(*_READY), css=_BASE + """
.disc{width:1000px;height:1000px;left:270px;top:290px;background:var(--glow)}
.t{left:60px;right:60px;top:176px;font-size:134px}
.peek{width:460px;right:80px;bottom:50px}
""", html='<div class="disc"></div><div class="logo" data-logo="color"></div><h1 class="t">' + tr(*_READY) + '</h1><div class="peek" data-peek="reading"></div>')


def _checks() -> Artwork:
    return Artwork(size="square", alt=tr("Suspicious? Forward it. A chain message with the sign False.", "Desconfiou? Me encaminha. Exemplo de corrente: Urgente, repassem, com o sinal de falso."), css=_BASE + """
.t{left:60px;top:176px;font-size:142px}
.msg{position:absolute;left:60px;top:560px;width:680px;height:330px;padding:52px 52px;background:var(--milk);border-radius:56px 56px 56px 14px}
.msg p{font:700 62px/1.1 var(--text)}
.bar{height:26px;border-radius:13px;background:var(--sky);margin-top:30px}.short{width:58%}
.stamp{position:absolute;left:560px;top:500px;padding:20px 40px;border-radius:99px;background:var(--ink);color:var(--air);transform:rotate(-6deg);font:800 72px/1 var(--display)}
.peek{width:330px;right:50px;bottom:50px}
""", html='<div class="logo" data-logo="color"></div><h1 class="t">' + tr("Suspicious?<br>Forward it.", "Desconfiou?<br>Me encaminha.") + '</h1>'
          '<div class="msg"><p>' + tr("URGENT!<br>Share now!", "URGENTE!<br>Repassem!") + '</p><div class="bar"></div><div class="bar short"></div></div>'
          '<p class="stamp">' + tr(*ready_made.FALSE) + '</p><div class="peek" data-peek="thinking"></div>')


def pictures() -> dict[str, tuple[Artwork, list[str]]]:
    """Every picture with words, in the current language."""
    gap = tr(("Octopuses", "fish"), ("Polvos dão", "em peixes"))
    reveal = (tr("Octopuses punch fish", "Polvos dão socos em peixes"), "Live Science")
    return {
        "hello": (_hello(), [tr("Hi, I am furo.", "Oi, eu sou o furo.")]),
        "demo": (ready_made.gap(*gap), [tr(*ready_made.GAP), *gap]),
        "demo-reveal": (ready_made.gap_reveal(*reveal), [tr(*ready_made.FULL), *reveal]),
        "question": (_question(), [tr("Tell me more.", "Me conta mais.")]),
        "ready": (_ready(), [tr(*_READY)]),
        "checks": (_checks(), [tr("Suspicious? Forward it.", "Desconfiou? Me encaminha."), tr("URGENT! Share now!", "URGENTE! Repassem!"), tr(*ready_made.FALSE)]),
        **{f"topic-{k}": (_topic(t), [t.label]) for k, t in TOPICS.items()},
    }


async def build(folder: Path = FOLDER) -> list[Path]:
    """Renders everything under the same rules the Writer's artwork has to pass."""
    r = Renderer()

    async def one(code: str, name: str) -> Path:
        with language.using(code):
            art, texts = pictures()[name]
        try:
            p = await r.render(art.html, art.css, art.size, allowed=texts, required=texts)
        except Exception as ex:
            raise RuntimeError(f"{code}/{name}: {ex}") from ex
        (folder / code).mkdir(parents=True, exist_ok=True)
        (folder / code / f"{name}.png").write_bytes(p.png)
        return folder / code / f"{name}.png"

    try:
        done = await asyncio.gather(*(one(c, x) for c in language.NAMES for x in pictures()), return_exceptions=True)
    finally:
        await r.close()
    if bad := [str(d) for d in done if isinstance(d, BaseException)]:
        raise RuntimeError("\n".join(bad))
    return done  # type: ignore[return-value]
