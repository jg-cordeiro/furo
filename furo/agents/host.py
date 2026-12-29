"""Host: receives a new reader. Works only during onboarding, then hands the reader over to Furo."""
from __future__ import annotations

from ..llm import LLM
from ..schemas import HostTurn
from . import prompts


class Host:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def turn(self, profile: str, conversation: list[dict], questions_left: int) -> HostTurn:
        lines = "\n".join(f"{m['role']}: {m['text'][:800]}" for m in conversation)
        return await self.llm.structured(
            "agent", prompts.HOST,
            f"questions_left: {questions_left}\n<profile>\n{profile}\n</profile>\n<conversation>\n{lines}\n</conversation>", HostTurn, 700)
