# Night Watch: real-time fraud rule engine

Byte City AI Hackathon, Mission 01. A single FastAPI service with `GET /health` and `POST /decide`.

## How it works

| Part | File | What it does |
|---|---|---|
| HTTP + validation | `app/main.py`, `app/validate.py` | Parses the body, returns `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE` before touching state. |
| Night state + ordering | `app/engine.py` | One `Session` per `session_id`: balances, holds, freezes, hold capacity per Dhaka hour, confirmed-fraud payees, history. A reorder buffer processes events strictly by `seq`, waits `gap_timeout_ms` for a missing seq, then gives it up (`STALE_SEQ` if it shows up later). Duplicates get the stored response; a different payload gets `PAYLOAD_MISMATCH`. All state changes run on one asyncio loop, so concurrent requests never race. |
| Decision pipeline | `app/engine.py` | Money in, frozen, funds, rules, hold capacity, freeze, apply. Exactly the 7 steps of §10.2. |
| Facts and features | `app/features.py` | Every keyword of the table: event fields, built-ins and all `f.*` features, computed from the night's history with the exact window, key and include-current rules. |
| Rule evaluation | `app/rules.py` | Strict typed operators, missing-fact semantics, priority then id order, stop flags. Several matches: strictest decision (DECLINE > HOLD > APPROVE), reasons in rule order. |
| Rule compiler | `app/parser.py`, `app/compiler.py` | A deterministic parser turns the desk's spoken English into rules, using the §1.7 conventions: outcome words, boundary words, both/either/all of these/not grouping, quoted values, plain-word enums, then maps each clause to one keyword. If a sentence can't be parsed, an optional LLM fallback is used. Compiled rules are cached by text. |

## Run locally

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000 --workers 1
python replay.py Night_Watch_Night_0.json        # replays Night 0, compares every graded field
python tests/scenario.py                          # ordering, duplicates, errors, holds, verdicts, freezes
python tests/test_parser.py && python tests/test_parser2.py
```

Keep `--workers 1`: night state lives in memory in one process.

## Optional AI fallback (env vars)

- `ANTHROPIC_API_KEY` (and optional `NW_MODEL`), or
- any OpenAI-compatible endpoint: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`.

`NW_LLM_TIMEOUT` (default 5.5 s) keeps compilation inside the 8 s limit.

## Deploy (Render)

`render.yaml` is included: New + Blueprint, pick this repo. Add an uptime monitor hitting `/health` every 5 minutes so the free instance never sleeps during the 48-hour window.

## Tech stack

- Python 3.12, FastAPI, Uvicorn (single process, single asyncio loop, so per-night state needs no locks and cannot double-spend)
- In-memory per-`session_id` state (balances, holds, freezes, history, compiled ruleset)
- Deterministic rule parser first; optional LLM fallback (Anthropic or any OpenAI-compatible API) only for sentences the parser cannot read
- Hosting: Render (free web service)

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000 --workers 1
```

## AI tools used

- Antigravity (Google DeepMind coding assistant) for repository setup, review and fixes
- AI coding assistants were used to help write and test parts of this code
- Optional runtime LLM fallback for rule compilation (disabled unless an API key env var is set)

Team: level9_MU
