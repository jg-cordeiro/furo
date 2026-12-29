import re

import pytest

from furo.agents.writer import Writer
from furo.render import ArtworkRejected, Renderer, ready_made
from furo.render.onboarding import PHOTOS
from furo.render.photo import Photo, usable
from furo.schemas import Artwork

GOOD = '<div data-logo="color" style="position:absolute;left:60px;top:50px;width:170px"></div>'


@pytest.fixture
async def r():
    x = Renderer()
    yield x
    await x.close()


async def problems(r, html, css="", required=("Olá",), allowed=()):
    try:
        await r.render(html, css, "card", allowed=list(allowed), required=list(required))
        return ""
    except ArtworkRejected as e:
        return " ".join(e.problems)


def p(css, t="Olá"):
    return f'{GOOD}<p style="position:absolute;left:100px;top:300px;font-size:90px;{css}">{t}</p>'


async def test_approves_and_measures(r):
    assert await problems(r, p("")) == ""
    pic = await r.render(p(""), "", "card", allowed=[], required=["Olá"])
    from io import BytesIO
    from PIL import Image
    assert Image.open(BytesIO(pic.jpg)).size == (1200, 628)


@pytest.mark.parametrize("html,expected", [
    (p("left:1100px;white-space:nowrap", "Olá Olá"), "leaves the image"),
    (p("font-size:18px"), "minimum is 30"),
    (p("color:#A9D2FF"), "contrast"),
    (p("opacity:.2"), "invisible"),
    (p("left:70px;top:70px"), "on top of"),
    (p("", "Olá") + '<p style="position:absolute;left:100px;top:310px;font-size:90px">Olá</p>', "overlap"),
    (p("", "Olá, a bolsa caiu 40%"), "Unapproved"),
    (p("", "Tchau"), "Missing exact text"),
    ('<p style="font-size:90px;margin:200px">Olá</p>', "logo is missing"),
    (GOOD + '<div data-peek="rindo"></div>', "does not exist"),
    (f'{GOOD}<div style="position:absolute;left:100px;top:300px;width:60px;height:80px;overflow:hidden"><p style="font-size:90px">Olá</p></div>', "is cut"),
    (p("") + '<div style="position:absolute;left:90px;top:300px;width:60px;height:120px;background:#FF9277;pointer-events:none"></div>', "is covered"),
    (p("") + '<svg viewBox="0 0 10 10" style="position:absolute;left:90px;top:290px;width:120px"><circle cx="5" cy="5" r="5" fill="#FF9277"/></svg>', "is covered"),
])
async def test_rejects(r, html, expected):
    assert expected in await problems(r, html)


@pytest.mark.parametrize("css", ["p{background:url(https://x.com/a.png)}", "@import 'x';", "p{background:u\\72l(x)}",
                                 "p::after{content:'mentira'}", "p::before{content:'“'}", "p::before{content:open-quote}", "p{}</style><script>1</script>"])
async def test_dangerous_css(r, css):
    assert re.search(r"cannot use|No text or quotes|Invalid CSS", await problems(r, p(""), css))


async def test_empty_content_and_background_decoration_pass(r):
    assert await problems(r, '<div style="position:absolute;left:90px;top:280px;width:200px;height:150px;background:#FFCB45"></div>' + p(""),
                           '.x::before{content:""} .y{justify-content:center;align-content:start}') == ""


async def test_checked_claim_requires_quotes(r):
    assert "quotation marks" in await problems(r, p("", "O céu caiu"), required=["“O céu caiu”"])
    assert await problems(r, p("", "“O céu caiu”"), required=["“O céu caiu”"]) == ""


async def test_dangerous_html_is_removed(r):
    from furo.render.engine import clean_html
    s = clean_html('<img src=x onerror=a()><script>a()</script><iframe src=x></iframe><a href="javascript:a()">t</a><p onclick="a()" class="q">oi</p><svg viewBox="0 0 1 1"><image href="http://x"/><path d="M0 0"/></svg>')
    assert not any(x in s for x in ("img", "script", "iframe", "href", "onclick", "<image")) and 'class="q"' in s and "viewBox" in s


async def test_writer_fixes_reported_problems(r):
    bad, good = Artwork(html=p("font-size:12px"), css="", alt="x"), Artwork(html=p(""), css="", alt="correct_index")

    class L:
        times, last = 0, ""

        async def structured(self, role, system, user, kind, m):
            L.times += 1
            L.last = user
            return bad if L.times == 1 else good
    pics, alt, by_writer = await Writer(L(), r).design("x", "card", ["Olá"], ready_made.fake_template())
    assert by_writer and alt == "correct_index" and L.times == 2 and "minimum is 30" in L.last


async def test_falls_back_to_ready_made_art(r):
    class L:
        async def structured(self, *a):
            return Artwork(html="<p>nada</p>", css="", alt="")
    pics, _, by_writer = await Writer(L(), r).design("x", "card", ["{{letter}}", "{{headline}}"], ready_made.fake_template(),
                                                  variants=[{"letter": "A", "headline": "Um <b>teste</b> & tal"}, {"letter": "B", "headline": "Outro"}])
    assert not by_writer and len(pics) == 2


async def test_news_cover_survives_the_whatsapp_crop(r):
    """A card with text shows the picture at about 17:10, and the ratio changes with the phone."""
    logo = '<div data-logo="color" style="position:absolute;left:{}px;top:{}px;width:170px"></div>'
    text = '<p style="position:absolute;left:100px;top:{}px;font-size:90px">Olá</p>'
    svg = '<svg viewBox="0 0 100 100" style="position:absolute;left:{}px;top:100px;width:500px"><circle cx="50" cy="50" r="50" fill="#FF9277"/></svg>'

    async def wide(html):
        try:
            return await r.render(html, "", "wide", allowed=[], required=["Olá"])
        except ArtworkRejected as e:
            return " ".join(e.problems)
    good = await wide(logo.format(80, 70) + text.format(300) + svg.format(600))
    assert (good.width, good.height) == (1190, 700) and good.width / good.height == 1.7
    assert "margin that WhatsApp crops" in await wide(logo.format(80, 10) + text.format(300))
    assert "touches the edge" in await wide(logo.format(80, 70) + text.format(600))
    assert "drawing is cut" in await wide(logo.format(80, 70) + text.format(300) + svg.format(900))
    long = "Patients pushed AI chatbots to drop their urgent-care advice today"
    a = ready_made.news(long, "medicaleconomics.com")
    await r.render(a.html, a.css, a.size, allowed=[], required=[long, "medicaleconomics.com"])


HEADLINES = ["Polvos dão socos", "Quatro pessoas vão dar a volta na Lua", "O que muda para você com a alta dos juros nos EUA", "Desenvolvedores brasileiros abrem inteligência artificial toda agora"]


@pytest.mark.parametrize("headline", HEADLINES)
@pytest.mark.parametrize("light", ["clear", "overcast"])
async def test_every_cover_passes_its_own_rules(r, headline, light):
    credit = "V. Platonow/Ag. Brasil, CC BY 3.0 BR"
    photo = Photo((PHOTOS / "culture.jpg").read_bytes(), credit)
    for p_ in (photo, None):
        a = ready_made.news(headline, "agenciabrasil.ebc.com.br", light, p_ and p_.credit)
        assert ("data-peek" in a.html) == (light != "overcast" and p_ is None)  # Peek stays out of heavy news, and takes the place of the photo
        await r.render(a.html, a.css, a.size, allowed=["Foto", credit] if p_ else [], required=[headline, "agenciabrasil.ebc.com.br"], photo=p_)
    reveal = ready_made.gap_reveal(headline, "agenciabrasil.ebc.com.br", credit)
    await r.render(reveal.html, reveal.css, reveal.size, allowed=[*ready_made.labels(), credit], required=[headline, "agenciabrasil.ebc.com.br"], photo=photo)


async def test_the_photo_reaches_the_edge_untouched(r):
    """It goes to the top and the right edges, corner included, and its colors are the ones of the file."""
    from io import BytesIO
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (900, 900), (10, 120, 60)).save(out, "PNG")
    a = ready_made.news("Um teste", "a.com", "clear", "Fulano")
    pic = await r.render(a.html, a.css, a.size, allowed=["Foto", "Fulano"], required=["Um teste", "a.com"], photo=Photo(out.getvalue(), "Fulano"))
    im = Image.open(BytesIO(pic.jpg)).convert("RGB")
    for at in ((905, 5), (1187, 3), (1187, 250), (900, 350)):
        assert all(abs(x - y) <= 3 for x, y in zip(im.getpixel(at), (10, 120, 60))), (at, im.getpixel(at))
    assert all(min(im.getpixel((x, 690))) > 150 for x in (650, 900, 1180))  # and there is room under it


def test_a_large_photo_is_opened_smaller_and_keeps_its_shape():
    from io import BytesIO
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (6000, 4000), (10, 120, 60)).save(out, "JPEG")
    im = Photo(out.getvalue(), "").crop(1.5)
    assert 2000 <= im.height <= 2100 and abs(im.width / im.height - 1.5) < .01


async def test_long_texts_stay_clear_of_the_photo_and_of_each_other(r):
    """Both came from real stories: the address touched the hole, and six lines of headline ran into the address."""
    import re
    a = ready_made.news("Inmet prevê janeiro mais quente no Brasil", "agenciabrasil.ebc.com.br", "clear", "")
    assert int(re.search(r"\.h\{position.*?font-size:(\d+)px", a.css)[1]) == 78
    assert 28 <= int(re.search(r'<p style="font-size:(\d+)px', a.html)[1]) <= 471 / (.49 * 24)
    await r.render(a.html, a.css, a.size, allowed=[], required=["Inmet prevê janeiro mais quente no Brasil", "agenciabrasil.ebc.com.br"], photo=Photo((PHOTOS / "culture.jpg").read_bytes(), ""))


def test_which_photos_are_usable():
    from io import BytesIO
    from PIL import Image

    def made(w, h):
        out = BytesIO()
        Image.new("RGB", (w, h)).save(out, "JPEG")
        return out.getvalue()
    assert usable(made(1200, 630)) and usable(made(615, 300)) and usable(made(8640, 5760)) and not usable(made(300, 200)) and not usable(made(2000, 400)) and not usable(b"<svg/>") and not usable(b"")


@pytest.mark.parametrize("key,label", [("true", "Verdade"), ("false", "Falso"), ("missing_context", "Fora de contexto"), ("unconfirmed", "Sem confirmação")])
async def test_verdict_shows_the_reason_and_the_time(r, key, label):
    claim, short, line = "O WhatsApp vai cobrar de quem não encaminhar esta mensagem para dez contatos", "É boato antigo, e a empresa já negou mais de uma vez.", "agenciabrasil.ebc.com.br, 29 dez, 9:14"
    for heavy in (False, True):
        a = ready_made.verdict(key, label, claim, line, short, heavy)
        assert ("data-peek" in a.html) != heavy
        await r.render(a.html, a.css, a.size, allowed=ready_made.labels(), required=[f"“{claim}”", label, short, line])
