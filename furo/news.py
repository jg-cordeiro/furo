"""Searches and reads pages through Firecrawl, and rumors through Google's fact-check API."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import unicodedata
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from . import language
from .config import Config

log = logging.getLogger(__name__)
FACT_CHECKERS = ["aosfatos.org", "lupa.uol.com.br", "projetocomprova.com.br", "boatos.org", "g1.globo.com", "estadao.com.br",
              "checamos.afp.com", "e-farsas.com"]
FACT_CHECKERS_EN = ["snopes.com", "politifact.com", "factcheck.org", "fullfact.org", "factcheck.afp.com", "leadstories.com"]

# Newsrooms with an editor who signs for the text, and primary sources. Edit freely: a subdomain counts as its parent.
KNOWN_OUTLETS = [
    # Brazil
    "g1.globo.com", "oglobo.globo.com", "ge.globo.com", "valor.globo.com", "revistagalileu.globo.com", "folha.uol.com.br", "estadao.com.br",
    "uol.com.br", "cnnbrasil.com.br", "agenciabrasil.ebc.com.br", "metropoles.com", "correiobraziliense.com.br", "em.com.br", "gzh.com.br",
    "veja.abril.com.br", "super.abril.com.br", "exame.com", "infomoney.com.br", "poder360.com.br", "nexojornal.com.br", "piaui.folha.uol.com.br",
    "apublica.org", "tecnoblog.net", "canaltech.com.br", "tecmundo.com.br", "olhardigital.com.br", "revistapesquisa.fapesp.br", "jornal.usp.br",
    # World
    "bbc.com", "bbc.co.uk", "reuters.com", "apnews.com", "afp.com", "dw.com", "elpais.com", "rfi.fr", "theguardian.com", "nytimes.com",
    "washingtonpost.com", "ft.com", "bloomberg.com", "economist.com", "cnn.com", "npr.org", "euronews.com", "espn.com", "espn.com.br",
    # Technology and science
    "theverge.com", "arstechnica.com", "wired.com", "techcrunch.com", "technologyreview.com", "nature.com", "science.org", "scientificamerican.com",
    "newscientist.com", "quantamagazine.org", "space.com", "livescience.com", "phys.org", "nationalgeographic.com", "smithsonianmag.com", "eurekalert.org",
    # Official
    "esa.int", "eso.org", "cern.ch", "who.int", "un.org", "europa.eu", "ibge.gov.br"]
_OFFICIAL = re.compile(r"(^|\.)(gov|edu|jus|leg|mil)(\.[a-z]{2})?$")


@dataclass
class Hit:
    url: str
    title: str
    summary: str
    date: str = ""


def printed(credit: str, page: str) -> bool:
    """A photo credit is short, so it only has to be there, whole, and fit under the photo."""
    c = _normal(credit)
    return bool(c) and len(credit.strip()) <= 40 and f" {c} " in f" {_normal(page)} "


@dataclass
class Page:
    text: str
    photo: str = ""  # the picture the outlet itself chose to represent the story when it is shared


def outlet(url: str) -> str:
    return re.sub(r"^www\d*\.", "", urlparse(url).hostname or "")


def known(url: str) -> bool:
    host = outlet(url).lower()
    return bool(_OFFICIAL.search(host)) or any(host == d or host.endswith("." + d) for d in (*KNOWN_OUTLETS, *FACT_CHECKERS, *FACT_CHECKERS_EN))


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).casefold()
    t = re.sub(r"\]\([^)]*\)", " ", t)  # Markdown link targets
    return " ".join(re.findall(r"\w+", t))


def quote_exists(quote: str, page: str) -> bool:
    c = _normal(quote)
    return len(c.split()) >= 4 and f" {c} " in f" {_normal(page)} "


def _share_picture(metadata: dict, url: str) -> str:
    v = metadata.get("ogImage") or metadata.get("og:image") or ""
    v = v[0] if isinstance(v, list) and v else v
    return urljoin(url, v) if isinstance(v, str) and v else ""


async def _public_address(host: str) -> str | None:
    """The address to connect to, or None when any of them is inside our own network. The page chooses the link, so it is not trusted."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None
    ips = [str(f[4][0]) for f in found]
    return min(ips, key=lambda i: ":" in i) if ips and all(ipaddress.ip_address(i).is_global for i in ips) else None  # IPv4 first


MAX_PHOTO = 12_000_000


class News:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http

    async def _firecrawl(self, route: str, body: dict) -> dict:
        base, headers = self.cfg.service("firecrawl")
        r = await self.http.post(f"{base}/v2/{route}", json=body, headers=headers, timeout=60)
        r.raise_for_status()
        d = r.json()
        if d.get("success") is False:
            raise RuntimeError(d.get("error") or "Firecrawl failed")
        return d.get("data") or {}

    async def search(self, query: str, *, period: str | None = "d", limit: int = 8, sources=("news",),
                     domains: list[str] | None = None) -> list[Hit]:
        body: dict = {"query": query, "limit": limit, "sources": list(sources), "location": language.COUNTRY[language.current()]}
        if period:
            body["tbs"] = f"qdr:{period}"
        if domains:
            body["includeDomains"] = domains
        try:
            d = await self._firecrawl("search", body)
        except (httpx.HTTPError, RuntimeError) as ex:
            log.warning("search failed (%s): %s", type(ex).__name__, query[:80])
            return []
        out = [Hit(i["url"], i.get("title") or "", i.get("snippet") or i.get("description") or "", i.get("date") or "")
               for f in sources for i in (d.get(f) or []) if i.get("url", "").startswith("http")]
        return list({a.url: a for a in out}.values())

    async def page(self, url: str) -> Page | None:
        try:
            d = await self._firecrawl("scrape", {"url": url, "formats": ["markdown"], "onlyMainContent": True})
        except (httpx.HTTPError, RuntimeError) as ex:
            log.warning("reading failed (%s): %s", type(ex).__name__, url[:120])
            return None
        text = (d.get("markdown") or "")[:24_000]
        return Page(text, _share_picture(d.get("metadata") or {}, url)) if text else None

    async def read(self, url: str) -> str | None:
        page = await self.page(url)
        return page.text if page else None

    async def photo(self, url: str) -> bytes | None:
        """Downloads a picture whose link came from a page: https only, public addresses only, checked again at every redirect."""
        try:
            async with asyncio.timeout(30):
                for _ in range(4):
                    u = httpx.URL(url)
                    if u.scheme != "https" or u.port or not (ip := await _public_address(u.host)):
                        return None
                    # connects to the address that was checked, so the name cannot point somewhere else in between
                    async with self.http.stream("GET", u.copy_with(host=ip), headers={"Host": u.host, "User-Agent": "Mozilla/5.0 (compatible; photo-reader/1.0)", "Accept": "image/jpeg,image/png,image/webp"},
                                                extensions={"sni_hostname": u.host}, follow_redirects=False, timeout=20) as r:
                        if r.is_redirect:
                            url = urljoin(url, r.headers.get("location", ""))
                            continue
                        r.raise_for_status()
                        content = b""
                        async for part in r.aiter_bytes():
                            content += part
                            if len(content) > MAX_PHOTO:
                                return None
                        return content
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError) as ex:
            log.warning("photo failed (%s): %s", type(ex).__name__, outlet(url))
        return None

    async def checks(self, query: str, limit: int = 5) -> list[Hit]:
        """Published fact-checks. Uses Google's API when there is a key, otherwise searches the fact checkers' sites."""
        if self.cfg.google_factcheck_key:
            try:
                r = await self.http.get("https://factchecktools.googleapis.com/v1alpha1/claims:search", timeout=20, params={
                    "query": query, "languageCode": language.current(), "pageSize": limit, "key": self.cfg.google_factcheck_key})
                r.raise_for_status()
                out = [Hit(v["url"], c.get("text", ""), f"{v.get('textualRating', '')} {v.get('title', '')}".strip(), v.get("reviewDate", ""))
                       for c in r.json().get("claims", []) for v in c.get("claimReview", [])[:1] if v.get("url")]
                if out:
                    return out
            except httpx.HTTPError as ex:
                log.warning("fact-check API failed: %s", type(ex).__name__)  # the URL carries the key: do not log it
        return await self.search(query, period=None, limit=limit, sources=("web",), domains=language.tr(FACT_CHECKERS_EN, FACT_CHECKERS))
