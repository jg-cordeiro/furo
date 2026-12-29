"""Ties everything together and runs the tasks. Button taps are resolved here, without an LLM."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import shutil
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from langchain_core.messages import HumanMessage

from ..agents.archivist import Archivist
from ..agents.checker import Checker
from ..agents.furo import Context, converse, create_furo
from ..agents.host import Host
from ..agents.writer import Writer
from ..agents import prompts
from ..agents.reporter import Reporter
from .. import interest, stories
from ..config import Config
from ..db import Database, now, iso, new_id
from ..llm import LLM
from ..memory import Memory
from ..news import News
from ..render import Renderer
from ..whatsapp import Incoming, WhatsApp
from . import edition, fact_check, onboarding

log = logging.getLogger(__name__)

class Core:
    def __init__(self, cfg: Config, db: Database, memory: Memory, llm: LLM, web: News, whatsapp: WhatsApp, render: Renderer):
        self.cfg, self.db, self.memory, self.llm, self.whatsapp, self.render = cfg, db, memory, llm, whatsapp, render
        self.reporter, self.checker = Reporter(llm, web), Checker(llm)
        self.writer, self.archivist = Writer(llm, render), Archivist(llm, memory, db)
        self.host = Host(llm)
        self.wake = asyncio.Event()
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._agent = None

    # ── helpers ──
    def lock(self, reader: str) -> asyncio.Lock:
        return self._locks[reader]

    def today(self) -> str:
        return now().astimezone(ZoneInfo(self.cfg.timezone)).date().isoformat()

    def save_image(self, png: bytes) -> str:
        """Unguessable name: the folder is public so that WhatsApp can download from it."""
        self.cfg.media.mkdir(parents=True, exist_ok=True)
        name = f"{new_id()}{new_id()}.png"
        (self.cfg.media / name).write_bytes(png)
        return name

    def url(self, name: str) -> str:
        return f"{self.cfg.public_url.rstrip('/')}/media/{name}"

    def request_edition(self, reader: str) -> bool:
        ok = self.db.enqueue("edition", reader, {"day": self.today()}, dedupe=f"edition:{reader}:{self.today()}")
        self.wake.set()
        return ok

    async def tell(self, reader: dict, text: str) -> None:
        await self.whatsapp.text(reader["phone"], text)
        self.db.say(reader["id"], "furo", text)

    # ── incoming ──
    def receive(self, e: Incoming, key: str) -> bool:
        """Records and returns at once. The work waits in the queue, which survives a restart."""
        if self.cfg.allowed_phones and e.phone not in self.cfg.allowed_phones:
            return False
        with self.db.transaction():
            added = [self.db.run("INSERT OR IGNORE INTO events(key,at) VALUES(?,?)", c, iso(now())).rowcount for c in {key, e.id}]
            if not all(added):
                return False
            reader, _ = self.db.reader(e.phone, e.name)
            self.db.run("UPDATE readers SET last_incoming=? WHERE phone=?", iso(now()), e.phone)
            self.db.enqueue("incoming", reader["id"], {"e": e.__dict__})
        self.wake.set()
        return True

    # ── clock ──
    def tick(self) -> dict:
        """Called by the external alarm clock and by an internal loop. Safe to repeat: nothing is duplicated."""
        local = now().astimezone(ZoneInfo(self.cfg.timezone))
        n = {"editions": 0, "fact_checks": 0}
        if local.hour >= self.cfg.edition_hour:
            for l in self.db.all("SELECT id FROM readers WHERE active=1 AND onboarding_status='done'"):
                n["editions"] += self.request_edition(l["id"])
        for a in self.db.all("SELECT a.id,a.reader,a.checks FROM fact_checks a JOIN readers l ON l.id=a.reader "
                                  "WHERE a.status='open' AND l.active=1 AND a.next_check<=?", iso(now())):
            n["fact_checks"] += self.db.enqueue("recheck", a["reader"], {"id": a["id"]}, dedupe=f"recheck:{a['id']}:{a['checks']}")
        self.db.cleanup()
        self.wake.set()
        return n

    # ── execution ──
    async def execute(self, t: dict) -> None:
        reader = self.db.by_id(t["reader"]) if t["reader"] else None
        if not reader:
            return
        if not reader["active"] and t["kind"] != "incoming":
            return
        d = t["data"]
        if t["kind"] == "incoming":
            async with self._locks[reader["id"]]:
                await self._incoming(reader, Incoming(**d["e"]))
        elif t["kind"] == "archive":
            await self.archivist.archive(reader["id"])
        elif t["kind"] == "edition":
            await edition.make(self, reader, d["day"])
        elif t["kind"] == "game":
            await edition.single_game(self, reader, d["kind"])
        elif t["kind"] == "challenge":
            await edition.make_challenge(self, reader["id"], d["edition"])
        elif t["kind"] == "check_claim":
            await fact_check.start(self, reader, d["text"], t["id"], asked=d.get("asked", False))
        elif t["kind"] == "recheck":
            await fact_check.recheck(self, reader, d["id"])

    async def report_failure(self, t: dict) -> None:
        """After the last attempt, tells the person who asked."""
        texts = {"incoming": "Tropecei aqui e não consegui responder. Pode mandar de novo?",
                  "check_claim": "Não consegui apurar essa agora. Me encaminhe de novo daqui a pouco.",
                  "game": "O jogo não saiu desta vez. Tente de novo daqui a pouco.",
                  "edition": "A edição de hoje não saiu: não achei notícia que passasse na checagem. Amanhã eu volto."}
        reader = self.db.by_id(t["reader"]) if t["reader"] else None
        if reader and t["kind"] in texts and self.db.window_open(reader["id"]):
            try:
                await self.tell(reader, texts[t["kind"]])
            except Exception as ex:
                log.warning("could not send the failure notice either: %s", type(ex).__name__)

    async def _incoming(self, reader: dict, e: Incoming) -> None:
        command = e.text.strip().casefold().rstrip(".!") if e.kind == "text" else ""
        if command in ("parar", "sair", "cancelar"):
            self.db.run("UPDATE readers SET active=0 WHERE id=?", reader["id"])
            return await self.tell(reader, "Pausado. Não mando mais nada. Escreva *voltar* quando sentir falta.")
        if not reader["active"]:
            if command != "voltar":
                return await self.tell(reader, "Estou em pausa por aqui. Escreva *voltar* para eu voltar a mandar notícia.")
            self.db.run("UPDATE readers SET active=1 WHERE id=?", reader["id"])
            return await self.tell(reader, "Voltei. A próxima edição sai de manhã, ou peça uma agora.")
        await self.whatsapp.mark_read(e.id)
        await self.memory.ensure(reader["id"])
        # whatever was held while the window was closed
        await self.deliver_held(reader)
        if e.kind == "button":
            return await self._button(reader, e)
        if e.kind == "image" and e.media:
            e.text = (await self._read_image(e)) or e.text
            if e.text:
                e.forwarded = True
        if not e.text.strip():
            return await self.tell(reader, "Não consegui entender esse formato. Me mande em texto, áudio curto ou um print legível.")
        self.db.say(reader["id"], "reader", ("[forwarded] " if e.forwarded else "") + e.text)
        if e.forwarded or self._looks_forwarded(e.text):
            self.db.enqueue("check_claim", reader["id"], {"text": e.text})  # starts with triage: what is not worth checking comes back as conversation
            self.wake.set()
            return
        if onboarding.pending(self, reader["id"]):
            return await onboarding.message(self, reader, e.text)
        await self.converse(reader)

    @staticmethod
    def _looks_forwarded(t: str) -> bool:
        """Kapso does not document the forwarded flag. A long text or a bare link goes through triage too."""
        s = t.strip()
        return len(s) > 280 or (s.startswith("http") and len(s.split()) == 1)

    async def converse(self, reader: dict) -> None:
        if self._agent is None:
            self._agent = create_furo(self.llm.chat("agent"), self.memory.store)
        await interest.refresh(self.db, self.memory, reader["id"])
        r, opened = await converse(self._agent, Context(reader["id"], self), self.db.conversation(reader["id"]))
        if any(p.startswith("/stories/") for p in opened):  # they talked about a story: that is interest too
            stories.mark_asked(self.db, reader["id"], [s["id"] for s in stories.activity(self.db, reader["id"]) if interest.path(s) in opened])
        await self.tell(reader, r or "Me perdi aqui. Pode dizer de outro jeito?")
        self.db.enqueue("archive", reader["id"])
        self.wake.set()

    async def _read_image(self, e: Incoming) -> str:
        try:
            b, kind = await self.whatsapp.download(e.media)
            r = await self.llm.chat("agent").ainvoke([HumanMessage([
                {"type": "text", "text": prompts.TRANSCRIBE + (f"\n<message>\nCaption: {e.text}\n</message>" if e.text else "")},
                {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{base64.b64encode(b).decode()}"}}])])
            return str(r.text).strip()
        except Exception as ex:
            log.warning("image not read: %s", type(ex).__name__)
            return ""

    async def _button(self, reader: dict, e: Incoming) -> None:
        self.db.say(reader["id"], "reader", f"[tapped “{e.text}”]")
        p = e.button.split(":")
        if p[0] == "hi":
            return await onboarding.button(self, reader, e)
        elif p[0] == "game" and len(p) == 3:
            return await edition.respond(self, reader, p[1], p[2])
        elif p[0] == "news" and len(p) == 3:
            return await edition.tell_more(self, reader, p[1], p[2])
        elif p[0] in ("like", "dislike") and len(p) == 2:
            return await edition.react(self, reader, p[1], "more" if p[0] == "like" else "less")
        elif p[0] == "play" and p[-1] in ("fake", "gap", "no"):
            if p[-1] == "no":
                return await self.tell(reader, "Fechado. Fico nas notícias.")
            self.db.enqueue("game", reader["id"], {"kind": p[-1]})
            self.wake.set()
            return await self.tell(reader, "Fazendo o jogo. Leva um minuto.")
        elif p[0] == "check" and len(p) == 3:
            return await fact_check.button(self, reader, p[1], p[2])
        elif p[0] == "open":  # template button: the window opened and held items already went out
            return
        await self.tell(reader, "Esse botão já passou da validade. Me diga por texto o que você quer.")

    # ── outside the 24h window ──
    def hold(self, reader: str, kind: str, data: dict) -> None:
        self.db.run("INSERT INTO held(reader,kind,data,at) VALUES(?,?,?,?)", reader, kind, json.dumps(data), iso(now()))

    async def deliver_held(self, reader: dict) -> None:
        for g in self.db.all("SELECT * FROM held WHERE reader=? ORDER BY id", reader["id"]):
            stale = g["at"] < iso(now() - timedelta(hours=30))
            if g["kind"] == "followup":
                await fact_check.report(self, reader, json.loads(g["data"])["id"])
            elif not stale:  # yesterday's news and games no longer count
                await (edition.send_news if g["kind"] == "news" else edition.send_game)(self, reader, json.loads(g["data"])["id"])
            self.db.run("DELETE FROM held WHERE id=?", g["id"])


async def keep_sprite_awake(minutes: int = 15) -> None:
    """Without this the Sprite suspends 30 s after the last request, in the middle of the work."""
    if shutil.which("sprite-env"):
        p = await asyncio.create_subprocess_exec("sprite-env", "keep-awake", "--for", f"{minutes}m",
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await p.wait()


async def work(n: Core, concurrency: int = 4) -> None:
    n.db.resume()
    slots, running = asyncio.Semaphore(concurrency), set()

    async def run_one(t: dict) -> None:
        try:
            await n.execute(t)
            n.db.finish(t["id"])
        except Exception as ex:
            log.exception("task %s (%s) failed", t["id"], t["kind"])
            if n.db.fail(t, f"{type(ex).__name__}: {ex}"):
                await n.report_failure(t)
        finally:
            slots.release()
            n.wake.set()

    last = 0.0
    while True:
        await slots.acquire()
        t = n.db.take()
        if t:
            if (now_s := asyncio.get_running_loop().time()) - last > 300 or not last:
                last = now_s
                await keep_sprite_awake()
            k = asyncio.create_task(run_one(t))
            running.add(k)
            k.add_done_callback(running.discard)
            continue
        slots.release()
        n.wake.clear()
        try:
            await asyncio.wait_for(n.wake.wait(), 5)
        except TimeoutError:
            pass
