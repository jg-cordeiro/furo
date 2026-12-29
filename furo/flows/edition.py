"""The daily edition, which is news: Reporter → Writer → Checker → cards. The order is fixed; no agent chooses the path.

Games are a side dish: made when the reader asks, or accepts the invitation that comes with every GAME_EVERY-th edition."""
from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import date
from typing import TYPE_CHECKING

import httpx

from .. import interest, stories
from ..db import now, iso, new_id
from ..memory import EMPTY_PROFILE, slug
from ..render import ready_made
from ..schemas import FakeStory, GapStory, NewsItem, Source

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)
LETTERS = "ABC"
NEWS_TEXT = "*Suas notícias de hoje.* Passe os cartões e toque na que quiser entender melhor."
PAGE_TEXT = "*Suas notícias de hoje.* Passe os cartões e abra a que te chamar."
QUESTION = "Qual delas eu devo seguir de perto para você?"
MAX_NEWS = 3
GAME_EVERY = 3
EXPLORE = "Bring something new today: one story from a subject that is not listed here."
FAKE_TEXT = "*Qual é a falsa?* Duas são verdade, uma não. Passe os cartões e toque na mentira."


class NoStory(Exception):
    pass


async def _brief(n: "Core", reader: str) -> str:
    """What the Reporter knows about the reader: what they said, and what they do."""
    interests = await interest.refresh(n.db, n.memory, reader)
    lines = [x for x in (interest.briefing(interests), EXPLORE if interests and _explores(n, reader) else "") if x]
    profile = await n.memory.read(reader, "/profile.md") or EMPTY_PROFILE
    return profile + ("\n<interests>\n" + "\n".join(lines) + "\n</interests>" if lines else "")


def _explores(n: "Core", reader: str) -> bool:
    """One new subject in three of every four editions of three stories: about one story in four."""
    return n.db.one("SELECT COUNT(*) c FROM editions WHERE reader=? AND status='sent'", reader)["c"] % 4 != 3  # type: ignore[index]


async def _sources(n: "Core", reader: str) -> list[Source]:
    seen = {v["url"] for v in n.db.all("SELECT url FROM seen WHERE reader=?", reader)}
    sources = await n.reporter.of_the_day(await _brief(n, reader), seen, today=date.fromisoformat(n.today()))
    if not sources:
        raise NoStory("no story with a verified fact")
    return sources


async def _write_gap(n: "Core", sources: list[Source]) -> tuple[GapStory, Source] | None:
    note = ""
    for _ in range(3):
        p = await n.writer.gap(sources, note)
        if not 0 <= p.source < len(sources):
            note = "\nThe story index does not exist."
            continue
        options = [p.answer, *p.wrong]
        if len({o.casefold() for o in options}) < 3 or len(p.sentence) > 90:
            log.warning("gap rejected (format): %s | %s", p.sentence, options)
            note = f"\nYour last headline was “{p.sentence}” with options {options}. Options must differ and the headline must be shorter."
            continue
        c = await n.checker.check(f"{p.sentence}. {p.context}", sources[p.source])
        if c.result == "supports":
            return p, sources[p.source]
        note = f"\nThe checker rejected “{p.sentence}”: {c.reason} Write another one."
        log.warning("gap rejected (%s): %s | %s | %s", c.result, p.sentence, p.context, c.reason)
    return None


async def _write_fake(n: "Core", sources: list[Source], seen: set[str]) -> tuple[FakeStory, Source | None] | None:
    if len(sources) < 2:
        return None
    rumor = await n.reporter.rumor(seen)
    note = ""
    for attempt in range(3):
        if attempt == 2:
            rumor = None  # the rumor did not pass: use the company that does not exist
        p = await n.writer.fake(sources, rumor, note)
        a, b = p.real
        if a.source == b.source or not all(0 <= r.source < len(sources) for r in p.real):
            note = "\nUse two different, existing stories for the true headlines."
            continue
        bad = [(r, c) for r in p.real if (c := await n.checker.check(f"{r.headline}. {r.context}", sources[r.source])).result != "supports"]
        if bad:
            note = "\n" + "\n".join(f"The checker rejected the true headline “{r.headline}”: {c.reason}" for r, c in bad)
            log.warning("fake rejected (true headline): %s", note.strip())
            continue
        if rumor:
            c = await n.checker.check(p.fake_headline, rumor[0])
            if c.result != "contradicts":
                note = f"\nThe fact-check page does not debunk “{p.fake_headline}” as written: {c.reason}"
                log.warning("fake rejected (rumor): %s", note.strip())
                continue
        elif "capivara ai" not in p.fake_headline.casefold():
            note = "\nThe false headline must name Capivara AI."
            continue
        return p, rumor[0] if rumor else None
    return None


async def create_gap(n: "Core", reader: str, sources: list[Source], edition: str | None = None) -> str | None:
    r = await _write_gap(n, sources)
    if not r:
        return None
    p, f = r
    before, after = p.before.strip(), p.after.strip()
    options = [p.answer, *p.wrong]
    random.shuffle(options)
    texts = [t for t in (before, after) if t]
    pics, _, a1 = await n.writer.design(
        "Manchete furada: a true headline with a HOLE where words are missing. Draw the hole inline between the two texts, as wide as a word; "
        "it is the hero. Never write the answer or the options.\n"
        f"Reading order: {before!r} + HOLE + {after!r}", "card", texts, ready_made.gap(before, after), optional=["Manchete furada"])
    reveal, _, a2 = await n.writer.design(
        f"The reveal of the headline game: the complete headline, with “{p.answer}” highlighted by color or shape.", "card", [p.sentence, f.outlet],
        ready_made.gap_reveal(p.sentence, f.outlet), optional=["Manchete completa"])
    names = [n.save_image(pics[0].png), n.save_image(reveal[0].png)]
    log.info("gap ready (Writer's artwork: %s, %s)", a1, a2)
    return _save(n, reader, edition, "gap", {
        "images": names, "options": options, "correct_index": options.index(p.answer), "sentence": p.sentence, "context": p.context, "url": f.url, "outlet": f.outlet})


async def _fake_items(n: "Core", reader: str, sources: list[Source]) -> tuple[list[dict], int] | None:
    seen = {v["url"] for v in n.db.all("SELECT url FROM seen WHERE reader=?", reader)}
    r = await _write_fake(n, sources, seen)
    if not r:
        return None
    p, rumor = r
    items = [{"headline": x.headline, "context": x.context, "url": sources[x.source].url, "outlet": sources[x.source].outlet, "fake": False} for x in p.real]
    items.append({"headline": p.fake_headline, "context": p.fake_context, "url": rumor.url if rumor else "", "outlet": rumor.outlet if rumor else "", "fake": True})
    random.shuffle(items)
    if rumor:
        _mark_seen(n, reader, [rumor.url])
    return items, next(i for i, x in enumerate(items) if x["fake"])


async def create_fake(n: "Core", reader: str, sources: list[Source], edition: str | None = None) -> str | None:
    r = await _fake_items(n, reader, sources)
    if not r:
        return None
    items, k = r
    pics, _, a1 = await n.writer.design(
        "One card of a game with three headlines, two true and one false. The label must be impossible to miss, so a screenshot of a single card "
        "is never mistaken for news.", "square", ["Qual é a falsa?", "{{letter}}", "{{headline}}"], ready_made.fake_template(),
        variants=[{"letter": LETTERS[i], "headline": x["headline"]} for i, x in enumerate(items)])
    title = f"A {LETTERS[k]} era a falsa."
    reveal, _, a2 = await n.writer.design(
        "The reveal: which headline was false. Make it unmistakable that the quoted headline is FALSE. You may use the sign data-sign=\"false\".",
        "square", [title, items[k]["headline"]], ready_made.fake_reveal(LETTERS[k], items[k]["headline"]), optional=["Qual é a falsa?", "Falso"])
    log.info("fake ready (Writer's artwork: %s, %s)", a1, a2)
    return _save(n, reader, edition, "fake", {"images": [n.save_image(i.png) for i in [*pics, *reveal]], "items": items, "correct_index": k})


def request_challenge(n: "Core", reader: str, edition: str) -> bool:
    """“Qual é a falsa?” on the page. Made when the reader opens the first story of the day, so nobody pays for one that is never played.
    Returns False when it could not be made."""
    key = f"challenge:{edition}"
    if n.db.enqueue("challenge", reader, {"edition": edition}, dedupe=key):
        n.wake.set()
    t = n.db.one("SELECT status FROM tasks WHERE dedupe=?", key)
    return bool(t and t["status"] in ("pending", "running"))


async def make_challenge(n: "Core", reader: str, edition: str) -> None:
    if n.db.one("SELECT id FROM games WHERE edition=? AND kind='challenge'", edition):
        return
    sources = await _sources(n, reader)  # other stories: today's news would give the answer away
    r = await _fake_items(n, reader, sources)
    if not r:
        raise NoStory("the challenge did not pass the Checker")
    _mark_seen(n, reader, [f.url for f in sources])
    _save(n, reader, edition, "challenge", {"items": r[0], "correct_index": r[1]})


def _save(n: "Core", reader: str, edition: str | None, kind: str, data: dict) -> str:
    id_ = new_id()
    n.db.run("INSERT INTO games(id,reader,edition,kind,data,created) VALUES(?,?,?,?,?,?)", id_, reader, edition, kind,
                  json.dumps(data, ensure_ascii=False), iso(now()))
    return id_


def _mark_seen(n: "Core", reader: str, urls: list[str]) -> None:
    for u in urls:
        n.db.run("INSERT OR IGNORE INTO seen(reader,url,at) VALUES(?,?,?)", reader, u, iso(now()))


async def send_game(n: "Core", reader: dict, id_: str) -> None:
    j = n.db.one("SELECT * FROM games WHERE id=? AND reader=?", id_, reader["id"])
    current = n.db.by_id(reader["id"])  # they may have paused while the game was being made
    if not j or j["sent"] or not current or not current["active"]:
        return
    d, phone = json.loads(j["data"]), reader["phone"]
    if j["kind"] == "gap":
        if not n.db.window_open(reader["id"]):
            return n.hold(reader["id"], "game", {"id": id_})
        text = "*Manchete furada.* O que falta aqui?"
        await n.whatsapp.buttons(phone, text, [(f"game:{id_}:{i}", o) for i, o in enumerate(d["options"])], n.url(d["images"][0]))
    else:
        text = FAKE_TEXT
        cards = [{"image": n.url(d["images"][i]), "id": f"game:{id_}:{i}", "button": f"A falsa é a {LETTERS[i]}"} for i in range(3)]
        if n.db.window_open(reader["id"]):
            await n.whatsapp.carousel(phone, text, cards)
        elif n.cfg.template_fake:
            await n.whatsapp.template_carousel(phone, n.cfg.template_fake, [], cards)
        else:
            return n.hold(reader["id"], "game", {"id": id_})
    n.db.run("UPDATE games SET sent=? WHERE id=?", iso(now()), id_)
    n.db.say(reader["id"], "furo", text + (" " + " / ".join(x["headline"] for x in d["items"]) if j["kind"] == "fake" else ""))


async def _write_news(n: "Core", sources: list[Source], profile: str, known_tags: list[str], avoided: set[str]) -> list[tuple[NewsItem, Source]]:
    approved: dict[int, NewsItem] = {}
    note = ""
    for _ in range(2):
        items = [i for i in (await n.writer.news(sources, profile, note, known_tags)).items if 0 <= i.source < len(sources) and i.source not in approved]
        checks = await asyncio.gather(*(n.checker.check("\n".join([f"{i.headline}. {i.summary}", *i.article]), sources[i.source]) for i in items))
        rejected = [(i, c) for i, c in zip(items, checks) if c.result != "supports"]
        approved |= {i.source: i for i, c in zip(items, checks) if c.result == "supports"}
        if len(approved) >= min(MAX_NEWS, len(sources)) or not rejected:
            break
        note = "\n" + "\n".join(f"The checker rejected story {i.source}, “{i.headline}”: {c.reason}" for i, c in rejected) + "\nWrite only these again."
        log.warning("news rejected: %s", note.strip())
    wanted = [i for i in approved.values() if not avoided & {slug(t) for t in (i.topic, *i.tags)}]
    if len(wanted) < len(approved):
        log.info("dropped %d stories on subjects the reader avoids", len(approved) - len(wanted))
    return [(i, sources[i.source]) for i in wanted[:MAX_NEWS]]


async def _quiz(n: "Core", i: NewsItem, source: Source) -> dict | None:
    """The quiz is a bonus: a bad one is dropped and the story goes on."""
    if not i.quiz or not i.quiz.playable() or (await n.checker.check(i.quiz.sentence, source)).result != "supports":
        return None
    options = i.quiz.options
    random.shuffle(options)
    return {"before": i.quiz.before.strip(), "after": i.quiz.after.strip(), "options": options, "correct_index": options.index(i.quiz.answer.strip())}


async def create_news(n: "Core", reader: str) -> dict:
    sources = await _sources(n, reader)
    interests = interest.of(n.db, reader)
    known = [i.name for i in interests][:40]
    news = await _write_news(n, sources, await n.memory.read(reader, "/profile.md") or EMPTY_PROFILE, known, interest.avoided(interests))
    if not news:
        raise NoStory("no news passed the Checker")
    quizzes = await asyncio.gather(*(_quiz(n, i, f) for i, f in news))
    pics, _, by_writer = await n.writer.design(
        "One news card. The headline is the hero, set as big as the longest one allows; the outlet is small. Serious enough for any news, "
        "still colorful. No Peek and no signs.", "square", ["{{headline}}", "{{outlet}}"], ready_made.news_template(),
        variants=[{"headline": i.headline, "outlet": f.outlet} for i, f in news])
    log.info("news ready (Writer's artwork: %s)", by_writer)
    _mark_seen(n, reader, [f.url for _, f in news])
    return {"items": [{"story": new_id(), "token": stories.new_token(), "headline": i.headline, "summary": i.summary, "label": i.label, "topic": i.topic,
                       "tags": i.tags, "article": i.article, "quiz": q, "outlet": f.outlet, "url": f.url, "image": n.save_image(p.png),
                       "facts": [x.model_dump() for x in f.excerpts]} for (i, f), p, q in zip(news, pics, quizzes)]}


async def make(n: "Core", reader: dict, day: str) -> None:
    """Safe to repeat: what was already created or sent is not redone."""
    id_ = reader["id"]
    await n.memory.ensure(id_)
    n.db.run("INSERT OR IGNORE INTO editions(id,reader,day,status,created) VALUES(?,?,?,?,?)", new_id(), id_, day, "making", iso(now()))
    row = n.db.one("SELECT * FROM editions WHERE reader=? AND day=?", id_, day)
    if row["status"] != "making":  # type: ignore[index]
        return
    if not row["data"]:  # type: ignore[index]
        data = await create_news(n, id_)
        with n.db.transaction():
            n.db.run("UPDATE editions SET data=? WHERE id=?", json.dumps(data, ensure_ascii=False), row["id"])  # type: ignore[index]
            stories.save(n.db, id_, row["id"], day, data["items"])  # type: ignore[index]
    await send_news(n, reader, row["id"])  # type: ignore[index]


def page(n: "Core", item: dict) -> str | None:
    """The story on our site. None without a site, or for an edition made before it existed."""
    return f"{n.cfg.site_url.rstrip('/')}/n/{item['token']}" if n.cfg.site_url and item.get("token") else None


async def send_news(n: "Core", reader: dict, id_: str) -> None:
    row = n.db.one("SELECT * FROM editions WHERE id=? AND reader=?", id_, reader["id"])
    current = n.db.by_id(reader["id"])  # they may have paused while it was being made
    if not row or row["status"] == "sent" or not current or not current["active"]:
        return
    items, phone = json.loads(row["data"])["items"], reader["phone"]
    if not n.db.window_open(reader["id"]):
        if row["status"] == "held":
            return
        if n.cfg.template_news:
            await n.whatsapp.template_text(phone, n.cfg.template_news, [items[0]["headline"]], "open:news")
        n.hold(reader["id"], "news", {"id": id_})
        n.db.run("UPDATE editions SET status='held' WHERE id=?", id_)
        return
    listing = "\n\n".join(f"*{x['headline']}*\n{x['summary']}\nFonte: {x['outlet']}, {page(n, x) or x['url']}" for x in items)
    on_site = all(page(n, x) for x in items)
    if on_site:
        cards = [{"image": n.url(x["image"]), "text": x["summary"], "url": page(n, x), "button": "Ler notícia"} for x in items]
    else:
        cards = [{"image": n.url(x["image"]), "text": x["summary"], "id": f"news:{id_}:{i}", "button": "Me conta mais"} for i, x in enumerate(items)]
    if len(cards) == 1 and on_site:
        await n.whatsapp.link(phone, f"*Sua notícia de hoje.* {items[0]['summary']}", cards[0]["button"], cards[0]["url"], cards[0]["image"])
    elif len(cards) == 1:  # a carousel needs at least two
        await n.whatsapp.buttons(phone, f"*Sua notícia de hoje.* {items[0]['summary']}", [(cards[0]["id"], cards[0]["button"])], cards[0]["image"])
    else:
        try:
            await n.whatsapp.carousel(phone, PAGE_TEXT if on_site else NEWS_TEXT, cards)
        except httpx.HTTPStatusError as ex:
            log.warning("news carousel refused (%s): sending text", ex.response.status_code)
            await n.whatsapp.text(phone, f"*Suas notícias de hoje.*\n\n{listing}")
    n.db.run("UPDATE editions SET status='sent' WHERE id=?", id_)
    stories.mark_sent(n.db, id_)
    n.db.say(reader["id"], "furo", f"Suas notícias de hoje.\n\n{listing}")
    if not await _maybe_invite(n, reader) and on_site:
        await _ask(n, reader, items)


async def _ask(n: "Core", reader: dict, items: list[dict]) -> None:
    """Opening a page does not count as a message. This one tap keeps the 24h window open, and says what they like."""
    if len(items) == 1:
        text, bs = "Quer mais notícias como essa?", [(f"like:{items[0]['story']}", "Quero mais"), (f"dislike:{items[0]['story']}", "Menos disso")]
    else:
        text, bs = QUESTION, list({x["label"].casefold(): (f"like:{x['story']}", x["label"]) for x in items}.values())
    try:
        await n.whatsapp.buttons(reader["phone"], text, bs)
        n.db.say(reader["id"], "furo", f"{text} ({', '.join(b for _, b in bs)})")
    except httpx.HTTPError as ex:  # the news already went out
        log.warning("question not sent: %s", type(ex).__name__)


async def react(n: "Core", reader: dict, story: str, value: str) -> None:
    s = stories.set_feedback(n.db, reader["id"], story, value)
    if not s:
        return await n.tell(reader, "Não achei mais essa notícia. Me diga o assunto que eu anoto.")
    subject = (s["tags"] or [s["topic"]])[0]
    await n.tell(reader, f"Anotado: {'mais' if value == 'more' else 'menos'} sobre *{subject}* nas próximas edições.")


async def _maybe_invite(n: "Core", reader: dict) -> bool:
    """Now and then, and only an invitation: nothing is made until they accept."""
    count = n.db.one("SELECT COUNT(*) c FROM editions WHERE reader=? AND status='sent'", reader["id"])["c"]  # type: ignore[index]
    if count % GAME_EVERY:
        return False
    kind, name = (("fake", "Qual é a falsa?"), ("gap", "Manchete furada"))[count // GAME_EVERY % 2]
    try:
        await n.whatsapp.buttons(reader["phone"], f"Sobrou um minuto? Hoje tem *{name}*", [(f"play:{kind}", "Bora jogar"), ("play:no", "Hoje não")])
    except httpx.HTTPError as ex:  # the news already went out
        log.warning("invitation not sent: %s", type(ex).__name__)
        return False
    return True


async def tell_more(n: "Core", reader: dict, id_: str, choice: str) -> None:
    row = n.db.one("SELECT data FROM editions WHERE id=? AND reader=?", id_, reader["id"])
    items = json.loads(row["data"])["items"] if row and row["data"] else []
    if not choice.isdigit() or int(choice) >= len(items):
        return await n.tell(reader, "Não achei mais essa notícia. Me diga o assunto que eu procuro.")
    x = items[int(choice)]
    if x.get("story"):
        stories.mark_asked(n.db, reader["id"], [x["story"]])
    text = "\n\n".join(x["article"]) if x.get("article") else x["more"]
    await n.tell(reader, f"*{x['headline']}*\n\n{text}\n\nFonte: {x['outlet']}\n{x['url']}")


async def single_game(n: "Core", reader: dict, kind: str) -> None:
    ready = n.db.one("SELECT id FROM games WHERE reader=? AND kind=? AND edition IS NULL AND sent IS NULL ORDER BY created DESC", reader["id"], kind)
    if not ready:
        sources = await _sources(n, reader["id"])
        id_ = await (create_fake if kind == "fake" else create_gap)(n, reader["id"], sources)
        if not id_:
            raise NoStory("the game did not pass the Checker")
        _mark_seen(n, reader["id"], [f.url for f in sources])
        ready = {"id": id_}
    await send_game(n, reader, ready["id"])


async def respond(n: "Core", reader: dict, id_: str, choice: str) -> None:
    j = n.db.one("SELECT * FROM games WHERE id=? AND reader=?", id_, reader["id"])
    if not j or not choice.isdigit() or int(choice) > 2:
        return await n.tell(reader, "Não achei mais esse jogo. Peça outro quando quiser.")
    if j["answer"] is not None:
        return await n.tell(reader, "Essa você já respondeu. Vale a primeira.")
    d, e = json.loads(j["data"]), int(choice)
    correct = e == d["correct_index"]
    right_before, played_before = n.db.score(reader["id"])
    score = f"Seu placar: {right_before + correct} de {played_before + 1}."
    if j["kind"] == "gap":
        caption = (f"{'Na mosca.' if correct else f'Não foi dessa vez. Era *{d["options"][d["correct_index"]]}*.'}\n\n{d['context']}\n\n"
                   f"Fonte: {d['outlet']}\n{d['url']}\n\n{score}")
        image = d["images"][1]
    else:
        f = d["items"][d["correct_index"]]
        real = "\n".join(f"{LETTERS[i]}: verdade. {x['context']}\n{x['url']}" for i, x in enumerate(d["items"]) if not x["fake"])
        caption = (f"{'Você pegou a mentira.' if correct else 'Essa era verdade.'} A falsa era a *{LETTERS[d['correct_index']]}*.\n{f['context']}"
                   f"{chr(10) + f['url'] if f['url'] else ''}\n\n{real}\n\n{score}")
        image = d["images"][3]
    await n.whatsapp.image(reader["phone"], n.url(image), caption)
    # counts only once sent: if sending fails, the task repeats and the answer is not lost
    n.db.run("UPDATE games SET answer=?, correct=? WHERE id=? AND answer IS NULL", str(e), int(correct), id_)
    n.db.say(reader["id"], "furo", caption)
