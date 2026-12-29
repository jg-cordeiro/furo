"""Checker: verifies in a separate call. Sees only the claim and the sources."""
from __future__ import annotations

from ..llm import LLM
from ..schemas import Check, Ruling, Source, Triage
from . import prompts


class Checker:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def check(self, claim: str, source: Source) -> Check:
        return await self.llm.structured("checker", prompts.CHECK,
                                          f"<claim>{claim}</claim>\n<sources>\n{source.as_text()}\n</sources>", Check, 500)

    async def triage(self, message: str) -> Triage:
        """The first step of every fact-check: is it worth it?"""
        return await self.llm.structured("checker", prompts.TRIAGE, f"<message>\n{message[:6000]}\n</message>", Triage, 500)

    async def judge(self, claim: str, sources: list[Source], today: str) -> Ruling:
        if not sources:
            return Ruling(reasoning="", verdict="unconfirmed", explanation="Ainda não achei uma fonte confiável que confirme ou desminta isso.")
        listing = "\n\n".join(f"[{i}] {f.as_text()}" for i, f in enumerate(sources))
        l = await self.llm.structured("checker", prompts.RULE, f"Today is {today}.\n<claim>{claim}</claim>\n<sources>\n{listing}\n</sources>", Ruling, 1200)
        l.evidence = [i for i in dict.fromkeys(l.evidence) if 0 <= i < len(sources)]
        # enforced in code: no evidence cited, no verdict
        if l.verdict != "unconfirmed" and not l.evidence:
            l.verdict, l.explanation = "unconfirmed", "Achei textos sobre o assunto, mas nenhum resolve a questão."
        return l
