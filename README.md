# UA Turnaround Storefront Prototype

> **Academic prototype — not affiliated with Under Armour. Store stock is simulated.**
> MIS Case Study 6 ("AI E-Commerce Turnaround"), Member 2: replatforming and UX.

The prototype runs the same 15 real Under Armour products in two modes:

- **Failing mode** rebuilds the site frictions observed on 16 Nov 2026.
- **Turnaround mode** runs the products on a governed PIM, a deterministic rules engine and AI behind a guardrail gateway.

The guiding rule: *the AI talks and proposes; deterministic code decides anything involving money, stock or liability.*

The build spec is [CLAUDE.md](CLAUDE.md).

## Prerequisites

- Python 3.11+ (developed on 3.12)
- Node 20+ (developed on Node 24)
- Optional: [uv](https://docs.astral.sh/uv/) for creating the venv

## Setup

```bash
# Backend (run from the repo root)
uv venv --python 3.12 backend/.venv        # or: python3.12 -m venv backend/.venv
uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
cp backend/.env.example backend/.env       # add your OpenAI key here only; .env is git-ignored

# Frontend
cd frontend && npm install
```

## Run

Use two terminals, both started from the repo root.

```bash
# 1. API on http://127.0.0.1:8000
backend/.venv/bin/uvicorn backend.app:app --reload --port 8000

# 2. Storefront on http://localhost:5173 (proxies /api to the backend)
cd frontend && npm run dev
```

To check the API is up, open `http://127.0.0.1:8000/api/health`.

## Test and generate docs

```bash
backend/.venv/bin/python -m pytest backend/tests -q
backend/.venv/bin/python -m backend.gen_docs     # writes docs/business_rules.md from constants.py
```

`docs/business_rules.md` is generated, so don't edit it by hand. A test fails if it drifts from `constants.py`.

## Data

- `backend/data/pim_enriched.json` and `backend/data/prototype_feed.json` come from Member 1 and are **read only**.
- All Member 2 data fixes are applied in `backend/adapter.py`, each with a logged reason. Every product exposes these fixes in its `derived` list.
- Store stock is **simulated** (seed 42) and is always labelled `simulated: true`.
- Prices are a snapshot from 16 Nov 2026.
- Promo codes (`BUNDLE10`, `SHIPFREE`, `PICKUP`) are illustrative and are not real UA codes.

## Image credits

Product images are added manually from underarmour.com for this non-commercial academic prototype. No images are scraped or hotlinked. The source URL and retrieval date for each image are recorded in `backend/data/images_manifest.json`. TODO(images): the team still needs to supply the images and the manifest.

## Demo script

TODO(M2): add one-click scenarios 1–8 from the scenario bar.

## Cost of running

TODO(M3): add the measured API cost per chat turn and per try-on, taken from the audit log.
