"""The API behind our pages. Only the site's server calls it, with a shared secret; the browser never does."""
from __future__ import annotations

import hmac
import json
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import stories
from .db import iso, now
from .flows import edition


class Visit(BaseModel):
    visit: str = Field(pattern=r"^[\w-]{8,64}$")
    active: int = Field(ge=0, le=7200)
    scroll: int = Field(ge=0, le=100)
    finished: bool = False
    source: bool = False
    back: bool = False


class Choice(BaseModel):
    choice: int = Field(ge=0, le=2)


class Feedback(BaseModel):
    value: Literal["more", "less"] | None


def _authorized(req: Request) -> None:
    given, secret = req.headers.get("authorization", "").removeprefix("Bearer "), req.app.state.cfg.site_secret
    if not secret or not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401)


def _story(token: str, req: Request) -> dict:
    s = stories.by_token(req.app.state.n.db, token)
    if not s:
        raise HTTPException(404)
    return s


router = APIRouter(prefix="/api/stories/{token}", dependencies=[Depends(_authorized)])


def _quiz_result(q: dict, choice: int) -> dict:
    return {"choice": choice, "correct": choice == q["correct_index"], "correct_index": q["correct_index"]}


def _score(n, reader: str) -> dict:
    right, played = n.db.score(reader)
    return {"right": right, "played": played}


@router.get("")
async def read(req: Request, s: dict = Depends(_story)):
    n, d = req.app.state.n, s["data"]
    q, played = d.get("quiz"), n.db.one("SELECT answer FROM games WHERE id=?", f"quiz-{s['id']}")
    others = n.db.all("SELECT token,data FROM stories WHERE edition=? AND id<>? ORDER BY position", s["edition"], s["id"])
    return {"headline": d["headline"], "summary": d["summary"], "article": d["article"], "outlet": d["outlet"], "url": d["url"], "day": s["day"],
            "topic": s["topic"], "feedback": s["feedback"], "whatsapp": "".join(c for c in n.cfg.whatsapp_number if c.isdigit()),
            # the answer leaves the server only after the reader plays
            "quiz": q and {"before": q["before"], "after": q["after"], "options": q["options"],
                           "result": _quiz_result(q, int(played["answer"])) if played else None},
            "others": [{"token": o["token"], "headline": json.loads(o["data"])["headline"]} for o in others]}


@router.post("/visit", status_code=204)
async def visit(v: Visit, req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    stories.record_visit(n.db, s["id"], v.visit, v.model_dump())
    edition.request_challenge(n, s["reader"], s["edition"])


@router.post("/quiz")
async def quiz(c: Choice, req: Request, s: dict = Depends(_story)):
    n, q, id_ = req.app.state.n, s["data"].get("quiz"), f"quiz-{s['id']}"
    if not q:
        raise HTTPException(404)
    n.db.run("INSERT OR IGNORE INTO games(id,reader,edition,kind,data,sent,answer,correct,created) VALUES(?,?,?,?,?,?,?,?,?)", id_, s["reader"], s["edition"],
             "quiz", "{}", iso(now()), str(c.choice), int(c.choice == q["correct_index"]), iso(now()))
    first = n.db.one("SELECT answer FROM games WHERE id=?", id_)  # the first answer counts
    return {**_quiz_result(q, int(first["answer"])), "score": _score(n, s["reader"])}


@router.post("/feedback", status_code=204)
async def feedback(f: Feedback, req: Request, s: dict = Depends(_story)):
    stories.set_feedback(req.app.state.n.db, s["reader"], s["id"], f.value)


def _challenge(n, s: dict) -> dict | None:
    return n.db.one("SELECT * FROM games WHERE reader=? AND edition=? AND kind='challenge'", s["reader"], s["edition"])


def _challenge_view(n, g: dict, reader: str) -> dict:
    d, answered = json.loads(g["data"]), g["answer"] is not None
    out = {"status": "ready", "headlines": [x["headline"] for x in d["items"]], "result": None}
    if answered:
        out["result"] = {"choice": int(g["answer"]), "correct": bool(g["correct"]), "correct_index": d["correct_index"], "score": _score(n, reader),
                         "items": [{k: x[k] for k in ("headline", "context", "outlet", "url", "fake")} for x in d["items"]]}
    return out


@router.get("/challenge")
async def challenge(req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    if g := _challenge(n, s):
        return _challenge_view(n, g, s["reader"])
    return {"status": "making" if edition.request_challenge(n, s["reader"], s["edition"]) else "unavailable"}


@router.post("/challenge")
async def answer_challenge(c: Choice, req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    g = _challenge(n, s)
    if not g:
        raise HTTPException(404)
    n.db.run("UPDATE games SET answer=?, correct=? WHERE id=? AND answer IS NULL", str(c.choice), int(c.choice == json.loads(g["data"])["correct_index"]), g["id"])
    return _challenge_view(n, _challenge(n, s), s["reader"])


def mount(app: FastAPI) -> None:
    app.include_router(router)
