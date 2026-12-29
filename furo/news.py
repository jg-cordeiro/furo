"""Searches and reads pages through Firecrawl, and rumors through Google's fact-check API."""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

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

    async def read(self, url: str) -> str | None:
        try:
            d = await self._firecrawl("scrape", {"url": url, "formats": ["markdown"], "onlyMainContent": True})
        except (httpx.HTTPError, RuntimeError) as ex:
            log.warning("reading failed (%s): %s", type(ex).__name__, url[:120])
            return None
        return (d.get("markdown") or "")[:24_000] or None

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
