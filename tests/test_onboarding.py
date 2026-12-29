import httpx
from PIL import Image, ImageChops, ImageSequence, ImageStat
from test_flows import reader, says

from furo import language
from furo import schemas as S
from furo.flows import onboarding
from furo.render import onboarding as art
from furo.render.photo import usable
from furo.render.stickers import STICKERS


def turn(**k):
    return S.HostTurn(**{"reason": "", "interests": [], "avoid": [], "message": "", "options": [], **k})


def test_every_picture_ships_with_the_code():
    for code in language.NAMES:
        with language.using(code):
            assert {f.stem for f in (art.FOLDER / code).glob("*.jpg")} == set(art.pictures())
            assert all(len(t.button) <= 20 for t in art.TOPICS.values())
    assert {f.stem for f in art.FOLDER.glob("*.webp")} == {f"sticker-{k}" for k in STICKERS}


def test_stickers_fit_whatsapp_and_loop():
    """WhatsApp takes 512×512, up to 500 KB and 10 seconds. The end meets the beginning."""
    for name, sticker in STICKERS.items():
        f = art.FOLDER / f"sticker-{name}.webp"
        with Image.open(f) as im:
            frames = [x.convert("RGBA").copy() for x in ImageSequence.Iterator(im)]
        assert frames[0].size == (512, 512) and f.stat().st_size <= 500_000 and sticker.seconds <= 10
        change = ImageStat.Stat(ImageChops.difference(frames[0], frames[-1])).mean
        assert max(change) < 1
        assert all(x.getchannel("A").getbbox()[k] >= 8 for x in frames for k in (0, 1)) and all(x.getchannel("A").getbbox()[k] <= 504 for x in frames for k in (2, 3))


def test_every_photo_has_its_credit_and_source():
    readme = (art.PHOTOS / "README.md").read_text()
    for f in art.PHOTOS.glob("*.jpg"):
        assert f"`{f.name}`" in readme and usable(f.read_bytes())
    assert all(t.credit for t in art.TOPICS.values())


async def test_typed_answer_and_double_tap(n, drain):
    says(n, "oi")
    await drain(n)
    says(n, "Abraços!")
    await drain(n)
    assert "Era *socos*" in n.whatsapp.sent[4][1][0] and n.whatsapp.kinds()[-1] == "carousel"
    says(n, "socos", "button", button="hi:demo:1")
    await drain(n)
    assert "Vale a primeira" in n.whatsapp.sent[-1][1][0]


async def test_side_question_is_answered_and_the_reader_stays(n, drain):
    asked = []

    async def converse(r):
        asked.append(r["id"])
    n.converse = converse
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="handoff", message="E o que você quer acompanhar?", options=["Esporte", "Ciência"])
    says(n, "oi")
    await drain(n)
    for i in (1, 2, 3):
        says(n, "quem ganhou a corrida?")
        await drain(n)
        assert len(asked) == i and reader(n)["onboarding_status"] == "pending"
        assert n.whatsapp.sent[-1][1][0] == "E o que você quer acompanhar?"
    assert not n.db.one("SELECT * FROM editions")
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="handoff", interests=["Fórmula 1"], avoid=["futebol"])
    says(n, "adoro F1, odeio futebol. quem ganhou?")
    await drain(n)
    profile = await n.memory.read(reader(n)["id"], "/profile.md")
    assert "Quer notícias sobre Fórmula 1." in profile and "Não quer notícias sobre futebol." in profile
    assert len(asked) == 4 and reader(n)["onboarding_status"] == "done"
    says(n, "e o segundo?")
    await drain(n)
    assert len(asked) == 5 and "HostTurn" not in str(n.llm.requests[-1])


async def test_questions_are_limited(n, drain):
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="ask", message="E mais?", options=["A", "B"])
    says(n, "oi")
    await drain(n)
    for t in ("ciência", "não sei", "sei lá"):
        says(n, t)
        await drain(n)
    asks = [s for s in n.whatsapp.sent if s[0] == "buttons" and s[1][0] == "E mais?"]
    assert len(asks) == onboarding.MAX_QUESTIONS
    assert reader(n)["onboarding_status"] == "done" and n.db.one("SELECT * FROM editions")


async def test_host_failure_does_not_block_the_reader(n, drain):
    def down(u):
        raise RuntimeError("down")
    n.llm.overrides[S.HostTurn] = down
    says(n, "oi")
    await drain(n)
    says(n, "ciência")
    await drain(n)
    assert reader(n)["onboarding_status"] == "done"


async def test_refused_carousel_becomes_buttons(n, drain):
    async def refuse(*a):
        raise httpx.HTTPStatusError("400", request=httpx.Request("POST", "https://x"), response=httpx.Response(400))
    n.whatsapp.carousel = refuse
    says(n, "oi")
    await drain(n)
    says(n, "socos", "button", button="hi:demo:1")
    await drain(n)
    assert n.whatsapp.kinds()[-1] == "buttons" and len(n.whatsapp.sent[-1][1][1]) == 3


async def test_forwarding_first_is_checked_then_welcomed(n, drain):
    says(n, "O WhatsApp vai cobrar", forwarded=True)
    await drain(n)
    assert "hello" not in str(n.whatsapp.sent)
    says(n, "oi")
    await drain(n)
    assert n.db.one("SELECT step FROM onboarding")["step"] == "demo"


async def test_abandoned_onboarding_stays_pending_without_editions(n, drain):
    says(n, "oi")
    await drain(n)
    n.db.run("UPDATE readers SET created='2020-01-01T00:00:00'")
    n.db.run("UPDATE onboarding SET started='2020-01-01T00:00:00'")
    n.tick()
    await drain(n)
    assert reader(n)["onboarding_status"] == "pending" and not n.db.one("SELECT * FROM editions")
    says(n, "ciência")  # days later, still the Host
    await drain(n)
    assert n.whatsapp.sent[-1][1][0] == "O que te puxa mais?"


def test_old_database_gets_the_column(tmp_path):
    import sqlite3

    from furo.db import Database
    c = sqlite3.connect(tmp_path / "old.db")
    c.execute("CREATE TABLE readers(phone TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, name TEXT, active INTEGER NOT NULL DEFAULT 1, last_incoming TEXT, created TEXT NOT NULL)")
    c.execute("INSERT INTO readers(phone,id,created) VALUES('1','a','2026')")
    c.commit()
    c.close()
    assert Database(tmp_path / "old.db").by_id("a")["onboarding_status"] == "pending"
