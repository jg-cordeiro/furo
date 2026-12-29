import re

import pytest

from furo.agents.writer import Writer
from furo.render import ArtworkRejected, Renderer, ready_made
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
    assert Image.open(BytesIO(pic.png)).size == (1200, 628)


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
