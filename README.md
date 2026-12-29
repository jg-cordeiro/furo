# furo

A personal newspaper boy that lives on WhatsApp. It brings the day's news, checks what you forward, and comes back when a story has an answer. It speaks Brazilian Portuguese.

Made by João and Gervásio for Fly.io's [Hack-mas 2026](https://fly.io/hackmas). It runs on a Sprite and uses the Firecrawl connector.

## What it does

| You see | What happens |
|---|---|
| **Welcome** | A first game right away, picture cards to choose a subject, one or two questions, and the first edition |
| **Today's news** | Up to three stories in a carousel, chosen for the reader. Each card has a short text and opens the story on our page, followed by a one-tap question |
| **The page** | The whole story with its source, a “Manchete furada” about it, “Quero mais disso” / “Menos disso”, and “Qual é a falsa?” |
| **Qual é a falsa?** (which one is fake?) | A carousel with three headlines, two true and one false. The false one is a debunked rumor or a company that does not exist |
| **Manchete furada** (headline with a hole) | A real headline with a hole in it and three buttons |
| **Forward it, furo checks it** | Text, a screenshot or audio becomes a sourced verdict: true, false, missing context or unconfirmed. Unconfirmed claims are checked again for about a week, and furo returns when it knows |
| **Conversation** | It answers questions about the news and remembers what you like |

Games are occasional: the reader asks for one, or accepts the invitation that comes with every third edition.

Readers can write `parar` to pause and `voltar` to resume.

## How it works

```text
WhatsApp ⇄ Kapso ⇄ server ─→ queue (SQLite)
                                │
     edition, fixed order:  Reporter → Writer → Checker → artwork → send
     fact-check:   triage → Reporter → Checker → artwork → send
     conversation:          Furo (deepagents) → Archivist
```

| Agent | Role | File |
|---|---|---|
| Furo | Talks and calls the others | `furo/agents/furo.py` |
| Host | Welcomes a new reader and learns what they want | `furo/agents/host.py` |
| Reporter | Searches, reads and notes facts with literal quotes | `furo/agents/reporter.py` |
| Checker | Sees only the claim and the source, and gives the verdict | `furo/agents/checker.py` |
| Writer | Writes the news and the games, and designs the images in HTML/CSS | `furo/agents/writer.py` |
| Archivist | Decides what is worth remembering | `furo/agents/archivist.py` |

All prompts are in `furo/agents/prompts.py`.

**Against making things up.** Code looks for each of the Reporter's quotes in the page and drops the ones it cannot find. The Checker rejects what the source does not support. An image can only show words that were already approved.

**The images.** The Writer returns HTML and CSS. Code cleans it, opens it without network or JavaScript, measures size, contrast, cuts and overlaps, and sends the problems back to be fixed. After three attempts, a ready-made design is used.

**The welcome.** Code owns the steps (`furo/flows/onboarding.py`) and the Host only decides what to ask. The pictures are ready-made; after editing `furo/render/onboarding.py`, run `uv run furo render-onboarding`.

**The memory.** The agent sees files under `/memories`, stored in SQLite and separated by reader. The profile and the index stay in context; it opens the rest when needed. Only the Archivist's notes are saved.

**The page and what it learns.** `web/` is a Next.js site. It has no database: its server calls the Python API in `furo/site.py` with a shared secret. The page measures reading (active time, scroll, finished, games, source) and sends running totals. `furo/interest.py` turns that into a level per subject, by code: more, keep, less or avoid. An explicit request always wins, a level needs at least three stories, and opening nothing in a day counts as nothing. The Reporter uses the levels to choose stories. The agent sees them in `/memories/interests.md`, and every story the reader received is a file in `/memories/stories/` that it can open or grep.

**The model.** Every role uses `gpt-6.2-sol`, directly at OpenAI. The model and the reasoning effort of each role can be changed in `.env`.

## Run it locally

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run playwright install chromium
cp .env.example .env      # fill in OPENAI_API_KEY and FIRECRAWL_API_KEY
uv run furo doctor
uv run furo simulate      # talk in the terminal, without WhatsApp
uv run pytest
```

In the simulator, a number taps the matching button and `fwd: text` forwards a message.

## Connect WhatsApp

1. Create an account at [Kapso](https://kapso.ai) and activate the sandbox with your number. Sandbox messages use the project's credits.
2. Fill in `KAPSO_API_KEY` and `KAPSO_PHONE_NUMBER_ID`.
3. Create `KAPSO_WEBHOOK_SECRET` and `TICK_SECRET`, each with `openssl rand -hex 32`.
4. List only your own phones in `ALLOWED_READERS`. Without it, anyone who writes spends your credits.
5. Deploy to the Sprite, as below, and fill in `PUBLIC_URL`.
6. Run `uv run furo register-webhook`.
7. Say "oi" on WhatsApp.

To test the carousel alone, run `furo test-carousel 5583999990000` on the server behind `PUBLIC_URL`.

## Deploy to a Sprite

You need `fly` installed and logged in.

1. In the Fly.io dashboard, connect **Firecrawl** and allow it for this Sprite. Leave `FIRECRAWL_API_KEY` empty in `.env`: the connector keeps the key off the machine. `OPENAI_API_KEY` goes in `.env`.
2. Run `deploy/sprite.sh YOUR_ORG furo`.
3. Copy the URL it prints to `PUBLIC_URL`, run the script again and register the webhook.

**Alarm clock.** A Sprite sleeps when idle. The workflow in `.github/workflows/alarm.yml` wakes it every hour. On GitHub, create the secrets `FURO_URL` and `TICK_SECRET`. GitHub's schedule can run a few minutes late.

## The site

```bash
cd web && npm install
cp .env.example .env.local   # FURO_API_URL, SITE_SECRET and WHATSAPP_NUMBER
npm run dev
```

On Vercel, set the root directory to `web` and fill in `FURO_API_URL` (the Sprite's URL), `SITE_SECRET` and `WHATSAPP_NUMBER`. The landing page is `/`: people leave their phone number and furo writes first. That needs `TEMPLATE_WELCOME` (see Templates). Without it, the page asks them to write to `WHATSAPP_NUMBER`. Then set `SITE_URL`, the same `SITE_SECRET` and `WHATSAPP_NUMBER` in the server's `.env` and deploy it again.

Opening a link does not reopen WhatsApp's 24-hour window. That is why the edition ends with a question answered in one tap.

## Templates

After 24 hours of silence, Meta only lets furo start a conversation with an approved template, which requires your own number. Without one, furo holds the edition and delivers it when you write.

```bash
uv run furo create-templates                  # creates furo_followup, furo_news and furo_welcome
uv run furo create-templates --handle "4::…"  # also creates furo_spot_the_fake, the carousel
```

`--handle` is the sample image, obtained from [Meta's upload API](https://developers.facebook.com/docs/graph-api/guides/upload). You can also create `furo_spot_the_fake` in the dashboard: marketing category, a body without variables, and three cards, each with an image and one quick-reply button.

Once approved, fill in `TEMPLATE_FOLLOWUP`, `TEMPLATE_NEWS`, `TEMPLATE_WELCOME` and `TEMPLATE_FAKE`.

## Look

The **Morning** combination. The standard is in [`design.md`](design.md) and [`furo-brand-book-light.html`](furo-brand-book-light.html), with sample images in [`examples/`](examples). Fonts are under the SIL Open Font License, in `furo/render/assets/`.
