import json

from furo import schemas as S
from furo.whatsapp import Incoming

PHONE = "5583999990000"


def says(n, text="", kind="text", **k):
    says.i = getattr(says, "i", 0) + 1
    e = Incoming(phone=PHONE, id=f"m{says.i}", kind=kind, text=text, **k)
    return n.receive(e, f"k{says.i}")


def reader(n):
    return n.db.one("SELECT * FROM readers WHERE phone=?", PHONE)


async def onboard(n, drain):
    """Goes through the whole welcome, then forgets the messages so each test sees only its own."""
    says(n, "oi")
    await drain(n)
    says(n, "socos", "button", button="hi:demo:1")
    await drain(n)
    says(n, "Quero Ciência", "button", button="hi:topic:science")
    await drain(n)
    says(n, "Espaço", "button", button="hi:pick:0")
    await drain(n)


async def test_welcome_interest_and_edition(n, drain):
    await onboard(n, drain)
    kinds = n.whatsapp.kinds()
    assert kinds == ["sticker", "text", "buttons", "sticker", "image", "carousel", "buttons", "image", "image", "carousel"]
    assert "Na mosca" in n.whatsapp.sent[4][1][1]
    profile = await n.memory.read(reader(n)["id"], "/profile.md")
    assert "ciência" in profile and "espaço" in profile
    subjects, cards = n.whatsapp.sent[5][1][1], n.whatsapp.sent[9][1][1]
    assert len(subjects) == 6 and len(cards) == 2
    for c in subjects + cards:
        assert len(c["button"]) <= 20 and (n.cfg.media / c["image"].rsplit("/", 1)[1]).is_file()
    assert n.db.one("SELECT status FROM editions")["status"] == "sent"
    n.tick()
    await drain(n)
    assert len(n.whatsapp.sent) == 10  # the same edition never goes out twice


async def play(n, drain):
    await onboard(n, drain)
    n.db.run("DELETE FROM seen")
    for kind in ("fake", "gap"):
        says(n, "Bora jogar", "button", button=f"play:{kind}")
        await drain(n)
        n.db.run("DELETE FROM seen")


async def test_news_first_and_games_now_and_then(n, drain):
    await onboard(n, drain)
    r = reader(n)
    e = n.db.one("SELECT * FROM editions")
    says(n, "Me conta mais", "button", button=f"news:{e['id']}:0")
    await drain(n)
    assert "A Lumen vai abrir o código." in n.whatsapp.sent[-1][1][0] and "https://a.com/1" in n.whatsapp.sent[-1][1][0]
    invited = []
    for day in ("d2", "d3", "d4"):
        n.whatsapp.sent.clear()
        n.db.run("DELETE FROM seen")
        n.db.enqueue("edition", r["id"], {"day": day})
        await drain(n)
        assert n.whatsapp.kinds()[0] == "carousel"
        invited.append(n.whatsapp.kinds()[1:] == ["buttons"])
    assert invited == [False, True, False] and not n.db.one("SELECT * FROM games")


async def test_answer_games_and_score(n, drain):
    await play(n, drain)
    for kind, win in (("fake", True), ("gap", False)):
        j = n.db.one("SELECT * FROM games WHERE kind=?", kind)
        correct_index = json.loads(j["data"])["correct_index"]
        says(n, "x", "button", button=f"game:{j['id']}:{correct_index if win else (correct_index + 1) % 3}")
        says(n, "x", "button", button=f"game:{j['id']}:{correct_index}")  # a second tap does not count
    await drain(n)
    assert n.db.score(reader(n)["id"]) == (1, 2)
    captions = [s[1][1] for s in n.whatsapp.sent if s[0] == "image"][3:]  # after the welcome
    assert "Você pegou a mentira" in captions[0] and "aosfatos.org" in captions[0]
    assert "Era *o código*" in captions[1] and "Seu placar: 1 de 2" in captions[1]


async def test_answer_survives_failed_send(n, drain):
    await play(n, drain)
    j = n.db.one("SELECT * FROM games WHERE kind='gap'")
    says(n, "x", "button", button=f"game:{j['id']}:0")
    n.whatsapp.break_next = 1
    await drain(n)
    assert n.db.score(reader(n)["id"])[1] == 1
    assert n.whatsapp.kinds()[-1] == "image"


async def test_forwarded_message_is_checked(n, drain):
    says(n, "WhatsApp vai cobrar!!", forwarded=True)
    await drain(n)
    assert n.whatsapp.kinds() == ["text", "image"]
    assert n.whatsapp.sent[1][1][1].startswith("*Falso.*") and "aosfatos.org" in n.whatsapp.sent[1][1][1]
    assert n.db.one("SELECT status FROM fact_checks")["status"] == "closed"
    assert "Falso: O WhatsApp vai cobrar" in await n.memory.read(reader(n)["id"], "/index.md")


async def test_not_worth_checking_becomes_conversation(n, drain):
    asked = []

    async def converse(r):
        asked.append(r["id"])
    n.converse = converse
    r, _ = n.db.reader(PHONE)
    n.db.run("UPDATE readers SET onboarding_status='done'")
    says(n, "bom dia família", forwarded=True)
    says(n, "bom dia " + "com muita paz e alegria " * 20)
    await drain(n)
    assert len(asked) == 2 and n.whatsapp.sent == [] and not n.db.one("SELECT * FROM fact_checks")
    n.db.enqueue("check_claim", r["id"], {"text": "bom dia", "asked": True})  # requested by Furo: no going around in circles
    await drain(n)
    assert len(asked) == 2 and n.whatsapp.kinds() == ["text"]


async def test_unconfirmed_stays_open_then_returns(n, drain):
    n.web.no_evidence = True
    says(n, "WhatsApp vai cobrar!!", forwarded=True)
    await drain(n)
    assert n.whatsapp.kinds() == ["text", "image", "buttons"]
    assert "Sem confirmação" in n.whatsapp.sent[1][1][1]
    n.db.run("UPDATE fact_checks SET next_check='2000'")
    n.db.run("UPDATE readers SET created='2999'")  # no edition in the middle of the test
    assert n.tick()["fact_checks"] == 1 and n.tick()["fact_checks"] == 0
    await drain(n)
    assert len(n.whatsapp.sent) == 3  # nothing changed: silence
    n.web.no_evidence = False
    n.db.run("UPDATE fact_checks SET next_check='2000'")
    n.tick()
    await drain(n)
    assert n.whatsapp.kinds()[3:] == ["image"] and "Lembra que você me perguntou" in n.whatsapp.sent[3][1][1]
    assert n.db.one("SELECT status FROM fact_checks")["status"] == "closed"


async def test_outside_window_holds_and_delivers_later(n, drain):
    await onboard(n, drain)
    n.whatsapp.sent.clear()
    n.db.run("DELETE FROM editions"), n.db.run("DELETE FROM games"), n.db.run("DELETE FROM seen"), n.db.run("DELETE FROM tasks")
    n.db.run("UPDATE readers SET last_incoming='2000'")
    n.request_edition(reader(n)["id"])
    await drain(n)
    assert n.whatsapp.sent == []
    says(n, "x", "button", button="open:x")
    await drain(n)
    assert n.whatsapp.kinds() == ["carousel"]


async def test_template_opens_the_day_outside_window(n, drain):
    n.cfg.template_news = "furo_news"
    await onboard(n, drain)
    n.whatsapp.sent.clear()
    n.db.run("UPDATE editions SET status='making'"), n.db.run("DELETE FROM tasks"), n.db.run("UPDATE readers SET last_incoming='2000'")
    n.request_edition(reader(n)["id"])
    await drain(n)
    assert n.whatsapp.kinds() == ["template_text"]
    says(n, "Ler agora", "button", button="open:news")
    await drain(n)
    assert n.whatsapp.kinds() == ["template_text", "carousel"]


async def test_long_text_and_links_are_checked_without_asking(n, drain):
    await onboard(n, drain)
    for text in ("URGENTE " + "repassem para todos os grupos " * 12, "https://a.com/1"):
        n.whatsapp.sent.clear()
        says(n, text)
        await drain(n)
        assert n.whatsapp.kinds() == ["text", "image"]
    assert any("robô de cozinha" in str(q[2]) for q in n.llm.requests if q[1] == "Triage")  # the page was read


async def test_game_is_not_sent_when_checker_rejects(n, drain):
    n.llm.overrides[S.Check] = lambda h: S.Check(reason="the source does not say that", result="silent")
    await onboard(n, drain)
    assert n.whatsapp.kinds().count("carousel") == 1  # only the subjects
    assert n.db.one("SELECT COUNT(*) c FROM games")["c"] == 0
    assert "não saiu" in n.whatsapp.sent[-1][1][0]


async def test_invented_quote_is_dropped(n):
    sources = await n.reporter.about("robôs")
    assert sources and all(len(f.excerpts) == 1 and "Inventado" not in f.as_text() for f in sources)


async def test_pause_and_resume(n, drain):
    await onboard(n, drain)
    says(n, "Parar")
    await drain(n)
    n.db.run("DELETE FROM tasks"), n.db.run("UPDATE readers SET created='2000'")
    assert n.tick()["editions"] == 0
    says(n, "voltar")
    await drain(n)
    assert reader(n)["active"] == 1


async def test_only_allowed_and_no_duplicates(n):
    assert says(n, "hi")
    e = Incoming(phone=PHONE, id="igual", kind="text", text="hi")
    assert n.receive(e, "z1") and not n.receive(e, "z2") and not n.receive(Incoming(phone=PHONE, id="other", kind="text"), "z1")
    n.cfg.__dict__["allowed_phones"] = {"5511"}
    assert not says(n, "hi")


async def test_old_events_never_become_news(n):
    from datetime import date
    read = n.llm.structured

    async def dated(role, system, user, kind, max_tokens=0):
        r = await read(role, system, user, kind, max_tokens)
        if kind is S.Reading:
            r.happened = "2026-11-21" if "Lumen" in r.title else "2026-12-27"
        return r
    n.llm.structured = dated
    found = await n.reporter.of_the_day("", set(), today=date(2026, 12, 29))
    assert {f.url for f in found} == {"https://b.com/2"}


async def test_known_outlets_come_first(n):
    from conftest import PAGE, PAGE2

    from furo.news import Hit, known
    assert known("https://www.gov.br/x") and known("https://science.nasa.gov/x") and known("https://www1.folha.uol.com.br/x") and known("https://web.mit.edu/x")
    assert not known("https://karlobag.eu/x") and not known("https://fakeg1.globo.com.evil.net/x") and not known("https://notbbc.com/x")
    pages = {"https://obscure.net/1": PAGE, "https://bbc.com/1": PAGE, "https://reuters.com/2": PAGE2}
    n.web.pages = pages

    async def search(q, **k):
        return [Hit(u, u, "") for u in pages]
    n.web.search = search
    assert {f.outlet for f in await n.reporter.of_the_day("", set())} == {"bbc.com", "reuters.com"}
    del pages["https://reuters.com/2"], pages["https://bbc.com/1"]
    assert {f.outlet for f in await n.reporter.of_the_day("", set())} == {"obscure.net"}
