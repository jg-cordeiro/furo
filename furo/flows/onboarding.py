"""The first minutes with a new reader: play first, choose a subject, then the first edition.

  start → demo game → subject cards → the Host narrows it (at most MAX_QUESTIONS) → done

`readers.onboarding_status` decides who talks to the reader. While it is 'pending', every message comes here, for as long as
it takes; only `_finish` sets it to 'done'. The `onboarding` table keeps the step inside the welcome.

The pictures are made ahead of time (`furo render-onboarding`), so the first steps answer at once and cost nothing.
Code owns the steps; the Host only decides what to say and where to go next.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from ..db import iso, now
from ..memory import EMPTY_PROFILE
from ..render import onboarding as art
from ..whatsapp import Incoming

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)

MAX_QUESTIONS = 2
PAUSE = 1.5  # seconds between two messages: WhatsApp may swap messages sent together

HELLO = "Oi, eu sou o *furo*, seu jornaleiro no WhatsApp. Todo dia trago as notícias que importam para você, e apuro o que me encaminhar.\n\nPara quebrar o gelo, adivinha essa."
DEMO = "*Manchete furada.* A notícia é real, só falta um pedaço. O que os polvos dão em peixes?"
DEMO_OPTIONS = ["carona", "socos", "abraços"]
DEMO_ANSWER = 1
DEMO_FACT = ("Pesquisadores filmaram polvos socando peixes que caçavam junto com eles, no Mar Vermelho. "
             "O estudo saiu na revista Ecology.\n\nFonte: Live Science\nhttps://www.livescience.com/amp/octopuses-punch-fish.html")
SUBJECTS = "Agora é com você. Que assunto faria você abrir a minha mensagem?\n\nToque em um cartão ou escreva do seu jeito. Guardo sua resposta para acertar a pauta."
BACK = "Voltando à sua pauta: que assunto faria você abrir a minha mensagem?"
ASK = "O que você quer ver mais?"
FINISH = "Fechado, já sei por onde começar."
BAKING = "Estou montando sua primeira edição. Leva um ou dois minutos."
CHECKS = ("Enquanto isso, um truque: recebeu algo estranho? Me encaminhe o texto, o print ou o áudio, que eu apuro.\n\n"
          "Se quiser um tempo, escreva *parar*. Para retomar, *voltar*.")


@lru_cache(maxsize=8)
def _pack(media: Path) -> dict[str, str]:
    """Copies the pictures to the public folder. The hash in the name keeps WhatsApp from showing an old version."""
    media.mkdir(parents=True, exist_ok=True)
    names = {}
    for f in sorted(f for f in art.FOLDER.iterdir() if f.suffix in (".png", ".webp")):
        name = f"onboarding-{f.stem}-{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}{f.suffix}"
        if not (media / name).is_file():
            shutil.copyfile(f, media / name)
        names[f.stem] = name
    return names


def picture(n: "Core", name: str) -> str:
    return n.url(_pack(n.cfg.media)[name])


async def _sticker(n: "Core", reader: dict, name: str) -> bool:
    """A sticker is a bonus: if it fails, the welcome goes on."""
    try:
        await n.whatsapp.sticker(reader["phone"], picture(n, f"sticker-{name}"))
        await asyncio.sleep(PAUSE)
        return True
    except httpx.HTTPError as ex:
        log.warning("sticker not sent: %s", type(ex).__name__)
        return False


def _row(n: "Core", reader: str) -> dict | None:
    return n.db.one("SELECT * FROM onboarding WHERE reader=?", reader)


def _go(n: "Core", reader: str, step: str) -> None:
    n.db.run("UPDATE onboarding SET step=? WHERE reader=?", step, reader)


def pending(n: "Core", reader: str) -> bool:
    r = n.db.by_id(reader)
    return bool(r and r["onboarding_status"] == "pending")


def waiting(n: "Core", reader: str) -> bool:
    """The welcome has not started yet."""
    return pending(n, reader) and not _row(n, reader)


async def start(n: "Core", reader: dict) -> None:
    if await _sticker(n, reader, "hello"):
        await n.whatsapp.text(reader["phone"], HELLO)
    else:
        await n.whatsapp.image(reader["phone"], picture(n, "hello"), HELLO)
    await asyncio.sleep(PAUSE)
    await n.whatsapp.buttons(reader["phone"], DEMO, [(f"hi:demo:{i}", o) for i, o in enumerate(DEMO_OPTIONS)], picture(n, "demo"))
    n.db.run("INSERT OR IGNORE INTO onboarding(reader,step,started) VALUES(?,?,?)", reader["id"], "demo", iso(now()))
    n.db.say(reader["id"], "furo", f"{HELLO}\n\n{DEMO} ({', '.join(DEMO_OPTIONS)})")


async def message(n: "Core", reader: dict, text: str) -> None:
    """A typed message, already stored in the conversation."""
    r = _row(n, reader["id"])
    if not r:
        return await start(n, reader)
    answer = text.strip().casefold().rstrip(".!?")
    if r["step"] == "demo" and answer in DEMO_OPTIONS:
        return await _demo(n, reader, DEMO_OPTIONS.index(answer))
    await _host(n, reader)


async def button(n: "Core", reader: dict, e: Incoming) -> None:
    _, kind, value = (e.button.split(":", 2) + ["", ""])[:3]
    r = _row(n, reader["id"])
    if kind == "no":  # someone typed this number on the site by mistake
        n.db.run("UPDATE readers SET active=0 WHERE id=?", reader["id"])
        return await n.tell(reader, "Desculpe o engano. Não mando mais nada.")
    if kind == "start":
        return await (start(n, reader) if waiting(n, reader["id"]) else n.tell(reader, "Já começamos. Me diga por texto o que você quer."))
    if kind == "demo" and value.isdigit():
        if not r or r["step"] != "demo":
            return await n.tell(reader, "Essa você já respondeu. Vale a primeira.")
        return await _demo(n, reader, int(value))
    if kind == "topic" and value in art.TOPICS:
        subject = art.TOPICS[value].subject
        await n.memory.note_interest(reader["id"], subject)
        if not pending(n, reader["id"]):
            return await n.tell(reader, f"Anotado: {subject}. Vale a partir da próxima edição.")
    elif not pending(n, reader["id"]):
        # an old answer to the Host's question: the title still says what they want
        await n.memory.note_interest(reader["id"], e.text)
        return await n.tell(reader, f"Anotado: {e.text}. Vale a partir da próxima edição.")
    await _host(n, reader)


async def _demo(n: "Core", reader: dict, choice: int) -> None:
    await _sticker(n, reader, "correct" if choice == DEMO_ANSWER else "wrong")
    caption = ("Na mosca." if choice == DEMO_ANSWER else f"Não foi dessa vez. Era *{DEMO_OPTIONS[DEMO_ANSWER]}*.") + f" {DEMO_FACT}"
    await n.whatsapp.image(reader["phone"], picture(n, "demo-reveal"), caption)
    n.db.say(reader["id"], "furo", caption)
    _go(n, reader["id"], "topics")  # from here on a retry must not play the game again
    await asyncio.sleep(PAUSE)
    await _subjects(n, reader)


async def _subjects(n: "Core", reader: dict) -> None:
    cards = [{"image": picture(n, f"topic-{k}"), "id": f"hi:topic:{k}", "button": f"Quero {t.label}"} for k, t in art.TOPICS.items()]
    try:
        await n.whatsapp.carousel(reader["phone"], SUBJECTS, cards)
    except httpx.HTTPStatusError as ex:
        log.warning("subject carousel refused (%s): sending buttons", ex.response.status_code)
        await n.whatsapp.buttons(reader["phone"], SUBJECTS, [(c["id"], c["button"]) for c in cards[:3]], picture(n, "question"))
    n.db.say(reader["id"], "furo", SUBJECTS)
    _go(n, reader["id"], "topics")


async def _host(n: "Core", reader: dict) -> None:
    id_ = reader["id"]
    r = _row(n, id_)
    left = MAX_QUESTIONS - r["questions"] if r else 0
    try:
        t = await n.host.turn(await n.memory.read(id_, "/profile.md") or EMPTY_PROFILE, n.db.conversation(id_, 10), left)
    except Exception as ex:  # a new reader never gets stuck because the model failed
        log.warning("host failed: %s", type(ex).__name__)
        return await _finish(n, reader, FINISH)
    for s in t.interests:
        await n.memory.note_interest(id_, s)
    for s in t.avoid:
        await n.memory.note_avoid(id_, s)
    if t.next == "handoff":
        await n.converse(reader)  # Furo answers this one message; the reader stays in onboarding
        if t.interests or left <= 0:
            return await _finish(n, reader, FINISH)
        try:
            await _ask(n, reader, t.message.strip() or BACK, t.options)
        except httpx.HTTPError as ex:  # already answered: a retry would answer twice
            log.warning("could not resume the welcome: %s", type(ex).__name__)
        return
    if t.next in ("ask", "show_topics") and left <= 0:
        return await _finish(n, reader, FINISH)
    if t.next == "show_topics":
        await _subjects(n, reader)
    elif t.next == "ask":
        await _ask(n, reader, t.message.strip() or ASK, t.options)
    else:
        return await _finish(n, reader, t.message.strip() or FINISH)
    n.db.run("UPDATE onboarding SET questions=questions+1 WHERE reader=?", id_)


async def _ask(n: "Core", reader: dict, text: str, options: list[str]) -> None:
    if len(options) >= 2:
        await n.whatsapp.buttons(reader["phone"], text, [(f"hi:pick:{i}", o) for i, o in enumerate(options)], picture(n, "question"))
    else:
        await n.whatsapp.image(reader["phone"], picture(n, "question"), text)
    n.db.say(reader["id"], "furo", text + (f" ({', '.join(options)})" if options else ""))
    _go(n, reader["id"], "host")


async def _finish(n: "Core", reader: dict, text: str) -> None:
    caption = f"{text}\n\n{BAKING}"
    await n.whatsapp.image(reader["phone"], picture(n, "ready"), caption)
    n.db.say(reader["id"], "furo", caption)
    n.request_edition(reader["id"])
    n.db.run("UPDATE readers SET onboarding_status='done' WHERE id=?", reader["id"])
    await asyncio.sleep(PAUSE)
    try:
        await n.whatsapp.image(reader["phone"], picture(n, "checks"), CHECKS)
        n.db.say(reader["id"], "furo", CHECKS)
    except httpx.HTTPError as ex:  # the edition is on its way: a retry here would only repeat messages
        log.warning("could not send the tip: %s", type(ex).__name__)
