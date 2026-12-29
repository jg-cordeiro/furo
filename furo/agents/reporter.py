"""Reporter: searches, reads and returns only facts whose quote was found in the page."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta

from ..language import tr
from ..llm import LLM
from ..news import KNOWN_OUTLETS, Hit, News, known, outlet, printed, quote_exists
from ..schemas import Selection, Source, Reading, SearchPlan
from . import prompts

log = logging.getLogger(__name__)


MAX_AGE = timedelta(days=7)


def _age(happened: str, today: date) -> timedelta | None:
    try:
        return today - date.fromisoformat(happened.strip()[:10])
    except ValueError:
        return None


class Reporter:
    def __init__(self, llm: LLM, web: News):
        self.llm, self.web = llm, web

    async def plan(self, subject: str) -> list[str]:
        p = await self.llm.structured("agent", prompts.PLAN_SEARCH, subject, SearchPlan, 600)
        return p.queries[:4]

    async def read(self, a: Hit, subject: str) -> Source | None:
        found = await self.web.page(a.url)
        if not found:
            return None
        page = found.text
        l = await self.llm.structured("agent", prompts.READ, f"Subject: {subject}\nURL: {a.url}\n<page>\n{page}\n</page>", Reading, 2800)
        good = [t for t in l.excerpts if quote_exists(t.quote, page)]
        if len(good) < len(l.excerpts):
            log.info("%s: dropped %d of %d facts, quote not found", outlet(a.url), len(l.excerpts) - len(good), len(l.excerpts))
        if not l.useful or not good:
            return None
        return Source(url=a.url, outlet=outlet(a.url), title=l.title or a.title, date=l.date or a.date, happened=l.happened, excerpts=good,
                      photo=found.photo, photo_credit=l.photo_credit.strip() if printed(l.photo_credit, page) else "")

    async def _read_many(self, hits: list[Hit], subject: str) -> list[Source]:
        r = await asyncio.gather(*(self.read(a, subject) for a in hits), return_exceptions=True)
        for e in r:
            if isinstance(e, Exception):
                log.warning("reading lost: %s", type(e).__name__)
        return [f for f in r if isinstance(f, Source)]

    async def _merge(self, *lists) -> list[Hit]:
        r = await asyncio.gather(*lists)
        unique: dict[str, Hit] = {}
        for group in zip(*(l + [None] * (12 - len(l)) for l in (x[:12] for x in r))):  # interleave the searches
            for a in group:
                if a:
                    unique.setdefault(a.url, a)
        return list(unique.values())

    async def of_the_day(self, profile: str, seen: set[str], n: int = 4, today: date | None = None) -> list[Source]:
        """The stories of the edition. Search engines call an old page new when it changes, so code checks when the event happened."""
        today = today or date.today()
        subject = f"Today is {today}. Today's most interesting news for this reader. If the profile is empty, cover technology and science.\n<profile>\n{profile}\n</profile>"
        queries = await self.plan(subject)
        day, week = await asyncio.gather(*(self._merge(*(self.web.search(q, period=p) for q in queries)) for p in ("d", "w")))
        week += await self._merge(*(self.web.search(q, period="w", domains=KNOWN_OUTLETS) for q in queries[:2]))
        hits = list({a.url: a for a in [*day, *week] if a.url not in seen}.values())
        from_today = {a.url for a in day}
        sources: list[Source] = []
        # known outlets first; the others only when an edition would have fewer than two stories
        for group in ([a for a in hits if known(a.url)], [a for a in hits if not known(a.url)]):
            if len(sources) >= 2 or not group:
                continue
            listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}, {a.date}) {a.summary[:160]}" for i, a in enumerate(group[:40]))
            e = await self.llm.structured("agent", prompts.SELECT, f"Today is {today}. Pick up to {n + 4}. Leave out anything that is not from the last 7 days, photo of the day pages and lists.\n<profile>\n{profile}\n</profile>\n<sources>\n{listing}\n</sources>", Selection, 400)
            idx = [i for i in dict.fromkeys(e.indexes) if 0 <= i < min(40, len(group))][: n + 4]
            for f in await self._read_many([group[i] for i in idx], f"the main news event of the page. Today is {today}"):
                age = _age(f.happened, today)
                if age is None and f.url not in from_today or age is not None and age > MAX_AGE:
                    log.info("dropped, not recent (%s): %s", f.happened or "no date", f.title)
                else:
                    sources.append(f)
        return sources[:n]

    async def about(self, query: str, n: int = 3) -> list[Source]:
        """For questions in the conversation."""
        hits = await self.web.search(query, period="w", limit=6) or await self.web.search(query, period=None, limit=6, sources=("web",))
        return await self._read_many(sorted(hits, key=lambda a: not known(a.url))[:n], query)

    async def background(self, story: Source, n: int = 5) -> list[Source]:
        """For a debate: other pages on the subject behind the story, not only on the event."""
        queries = await self.plan("Find background for a debate on the subject behind this story: data, studies, rules, and people for and against. "
                                  f"At most one query about the event itself.\n<sources>\n{story.as_text()}\n</sources>")
        hits = [a for a in await self._merge(*(self.web.search(q, period=None, limit=5, sources=("news", "web")) for q in queries[:3])) if a.url != story.url]
        if not hits:
            return []
        listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}, {a.date}) {a.summary[:160]}" for i, a in enumerate(hits))
        e = await self.llm.structured("agent", prompts.SELECT, f"Pick up to {n + 1} pages that give a debate on the subject behind this story its facts: data, studies, rules, "
                                      "documented risks and benefits. Different angles, from outlets, official bodies and research. They do not need to be recent or to mention the story. "
                                      f"No company selling the product, no social network.\n<sources>\n{story.as_text()}\n\n{listing}\n</sources>", Selection, 400)
        chosen = [hits[i] for i in dict.fromkeys(e.indexes) if 0 <= i < len(hits)][: n + 1]
        return (await self._read_many(chosen, "facts for a debate on a wider subject: data, study results, rules, risks and benefits. The page is useful when it has any of "
                                      f"these, even if it never mentions the story that started the debate, which is: {story.title}"))[:n]

    async def evidence(self, claim: str, n: int = 6) -> list[Source]:
        """For a fact-check: published checks, news and official pages."""
        queries = await self.plan(f"Find evidence for or against this claim, including official sources.\n<claim>{claim}</claim>")
        hits = await self._merge(
            self.web.checks(claim),
            *(self.web.search(b, period=None, limit=5, sources=("news", "web")) for b in queries[:3]))
        return await self._read_many(sorted(hits, key=lambda a: not known(a.url))[:n], f"the claim: {claim}")

    async def rumor(self, seen: set[str]) -> tuple[Source, str] | None:
        """A light technology or science rumor that was already debunked."""
        hits = [a for a in await self._merge(
            self.web.checks(tr("false claim technology phone WhatsApp artificial intelligence", "é falso tecnologia celular WhatsApp inteligência artificial")),
            self.web.checks(tr("fake viral science space animals", "boato falso ciência espaço animais"))) if a.url not in seen]
        if not hits:
            return None
        listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}) {a.summary[:160]}" for i, a in enumerate(hits))
        e = await self.llm.structured("agent", prompts.SELECT, "Pick up to 2 debunked rumors that are light and harmless: technology, "
                                       f"science, animals, everyday oddities. No politics, health, disasters, crimes, private lives or real people. Return an empty list if none fits.\n<sources>\n{listing}\n</sources>", Selection, 300)
        for i in e.indexes[:2]:
            if 0 <= i < len(hits):
                f = await self.read(hits[i], "the rumor that this fact-check page debunks, and what is true")
                if f:
                    return f, hits[i].title
        return None
