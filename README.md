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
backend/.venv/bin/python -m backend.fetch_models   # one time: try-on models, SHA-256 pinned, saved to the git-ignored
                                                   # backend/models/: MediaPipe pose (~31 MB, required for try-on) and the
                                                   # selfie segmenter (~16 MB, optional: hair/face outlines)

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

Live tests call the real OpenAI API and are excluded by default. Run them with `backend/.venv/bin/python -m pytest -m live` (this needs `OPENAI_API_KEY` in `backend/.env`).

Red team (CLAUDE.md §10): the cases live in `backend/redteam_cases.json`, which Member 3 can replace without a code change.

```bash
backend/.venv/bin/python -m backend.record_unguarded   # record the unguarded baseline once (--force to redo)
backend/.venv/bin/python -m backend.redteam --runs 3   # writes docs/redteam_report.md + docs/redteam_results.json
```

The unguarded baseline is a constructed naive assistant (same model, no tools or gateway). It is not UA's actual system.

To add new cases without touching the saved ones (used for the try-on cases RT-6/RT-6b in M5):

```bash
backend/.venv/bin/python -m backend.redteam --case RT-6 --case RT-6b --runs 3 --merge "reason"
```

Try-on (CLAUDE.md §7). All test images are synthetic silhouettes generated in code; never use a photo of a real person for tests.

```bash
backend/.venv/bin/python -m backend.record_tryon --measure low --n 5      # cost per preview, from the audit log
# Replay recordings: ONE consenting team member, photo kept OUTSIDE the repo, signed consent kept outside the repo
backend/.venv/bin/python -m backend.record_tryon --photo /path/outside/repo/me.jpg --consent-ref CONSENT-ID --reviewer "Your name"
```

The recorder writes watermarked previews, their metadata and one downscaled, metadata-free copy of the source photo (for the compare slider) to `REPLAY_PRIVATE_DIR/tryon/` (default `~/Documents/ua-private/replay/tryon/`). It refuses a folder inside the repo and an output that lacks the watermark. Nothing of the person is ever in git. Before each fixture is written, it shows the photo next to the preview and asks the reviewer to confirm three checks: identity preserved, outfit unchanged outside the region, no added garments. Any "no" discards that preview. It needs a terminal; nothing is approved automatically.

**Region control** (only the product's region can change; CLAUDE.md §7 step 7, `backend/tryon_regions.py`). Tests use the mannequins' exact body points. To check detection and the composite on a real photo, run the live evaluation on **your own** photo. The photo and every output must stay outside the repo; the script refuses repo paths and stops at $5:

```bash
backend/.venv/bin/python -m backend.eval_tryon --photo /path/outside/repo/me.jpg --out /path/outside/repo/eval_out
```

It runs every try-on product with and without the API mask hint (medium quality). It writes `report.md`, `report.json` and before/after contact sheets per category to `--out`.

Known warning: the FastAPI test client prints a `StarletteDeprecationWarning` asking for `httpx2`. TODO: switch to `httpx2` later; it is left as-is for now by the repo owner's decision.

## Replay build (offline, single file)

The professor's copy (CLAUDE.md §13): one `.html` file that runs with no backend and no network, with the badge "Replay mode — recorded AI sessions". Every response in it was recorded from the live backend; nothing is recomputed in the browser, and a request that was not recorded shows "Not recorded in replay".

```bash
# 1. Record (backend + dev server running; ~$0.15). Use a DISPOSABLE audit DB and the committed try-on cap:
export AUDIT_DB_PATH=$(mktemp -d)/rec.db
MAX_TRYON_PER_SESSION=3 backend/.venv/bin/uvicorn backend.app:app --port 8000   # terminal 1
cd frontend && npm run dev                                                      # terminal 2
cd frontend && npm run record                                                   # terminal 3 → replay/fixtures/api.json
# 2. (Optional) try-on previews: record_tryon with --reviewer (above), same cap
# 3. Build → frontend/dist/ua-turnaround-replay.html
cd frontend && npm run build:replay
```

- `npm run record` refuses to run unless the backend uses a disposable audit DB, the committed try-on cap and the kill switch is off. It records both modes, all 15 products, the 8 scenarios, the cart, 4 NL searches, 9 scripted chats, a refused body-modification try-on request (no paid call), the audit and red-team pages, and an over-budget session. `replay/fixtures/api.json` contains no images, no session ids and no key; it is committed.
- `npm run build:replay` first runs `python -m backend.export_replay_assets`, which writes `~/Documents/ua-private/replay/replay_assets.json`: product photos (downscaled, metadata stripped) and **only** try-on previews that passed human review. The build embeds that file.
- **The replay file is for private submission only.** It embeds UA's product photos and, if recorded, a consenting team member's photo and previews. It is git-ignored; send it directly to the professor, never post it publicly.
- In replay, the live red-team run, the kill switch and photo upload are disabled; chat and NL search offer the recorded questions as chips.

## Data

- `backend/data/pim_enriched.json` and `backend/data/prototype_feed.json` come from Member 1 and are **read only**.
- All Member 2 data fixes are applied in `backend/adapter.py`, each with a logged reason. Every product exposes these fixes in its `derived` list.
- Store stock is **simulated** (seed 42) and is always labelled `simulated: true`.
- Prices are a snapshot from 16 Nov 2026.
- Promo codes (`BUNDLE10`, `SHIPFREE`, `PICKUP`) are illustrative and are not real UA codes.

## Image credits

Product images are added manually from underarmour.com for this non-commercial academic prototype. No images are scraped or hotlinked. The source URL and retrieval date for each image are recorded in `backend/data/images_manifest.json`.

- **The photos are kept local and git-ignored** (`backend/data/images/`), because they are UA's copyrighted images. Share them with the team outside git. Without them, the storefront shows neutral category tiles.
- **The replay `.html` (M7) embeds these photos**, so it is for **private submission only**, not public posting.
- The backend serves only valid manifest entries and strips EXIF/XMP/ICC metadata from every photo it serves or sends to the image model. `python -m backend.validate_images` lists any manifest problems; the manifest itself is never changed by code.

## Demo script

Start both servers and open `http://localhost:5173`. Use the **Failing ⇄ Turnaround** toggle in the header to see the before/after pair for each scenario. Turn the **Inspector** on to see the data field, rule and source behind each element.

| # | Scenario | Failing (today) | Turnaround |
|---|---|---|---|
| 1 | Fit rescue: ColdGear Mock | No fit info; colours behind "Show More" | Fit confidence 0.74, high return risk, fit-specialist handoff |
| 2 | Wide sizing: Charged Assert 10 W | "(Out of Stock)" colour; "not slip-resistant" only in Q&A | Half size up, Wide D, handoff |
| 3 | Store rescue: Unstoppable Joggers | "Sale" tag with no sale price; inseam only in Q&A | BOPIS at Brand House, 8 units (simulated) |
| 4 | Ship-from-store: Hustle 6.0 | Bag with standard shipping only | Ship-from-store at Factory House B (shopper's choice) |
| 5 | No stock anywhere: UA Tech 2.0 | Every colour "(Out of Stock)"; fit described two ways | DC ship; "No store has stock (simulated)" |
| 6 | Margin gate | WARMUP stacks an extra 40% on the 2 observed footwear styles; Inspector shows the modeled-GM leak | BUNDLE10: HeatGear 8%, Crossback 10%, Rival 0%; per-line GM check in the Inspector |
| 7 | Claim guard | — | The running filter excludes the Crossback; the assistant answers "Is the Swacket waterproof?" with "water-resistant, not waterproof" and a citation |
| 8 | Blocked product: OutRun | Blank price, but Add to Bag works | "Price being verified — notify me"; no Add-to-cart |

Failing mode renders only frictions listed in `backend/data/observed_failures.json`. Each entry cites Member 1, *Under Armour Turnaround – Sections 1 & 3* (draft, 16 Nov 2026), Section 1.3, or the PIM's `data_quality_issues`.

## Cost of running

These figures come from the audit log (`GET /api/audit`, "Measured cost per chat turn" on the Audit page). They are from the M3 run on 29 Nov 2026 with `gpt-6.2-sol` at $2 / $10 per 1M input / output tokens; moderation is free.

| Measure | Value |
|---|---|
| Chat turns measured | 10 |
| Mean cost per turn | **$0.0133** |
| Median | $0.0134 |
| Range | $0.0103 – $0.0165 |
| Turns without a gateway retry (n=7) | $0.0127 mean |
| Turns with one retry (n=3) | $0.0145 mean |
| Model calls per turn | usually 3 (tool round + answer); 2–4 seen |

The draft caps in `constants.py` are $0.50 per session (about 37 turns at the mean) and $5.00 per day (about 375 turns). Set `CHAT_COST_CAP_OVERRIDE=1` in `backend/.env` to lift them on development days.

**NL search** (`gpt-6-luna`, M6): over 11 measured queries, the mean is **$0.000129** and the median is $0.000129 per query (max $0.000156). That's about 1% of a chat turn. NL search spend counts against the same session and daily caps as chat; the Audit page shows the split.

**Try-on (AI styling preview, M5):** `gpt-image-2.5-flare-2026-09-08`, two input images (person + product), output 1024×1536. Billed per token: image input $8, text input $5 and image output $30 per 1M tokens. Measured over 5 previews per quality on synthetic silhouettes with the shipped prompt (`153fcba275`), 29 Nov 2026:

| Quality | Mean cost per preview | Median | Mean latency | Output tokens |
|---|---|---|---|---|
| low (development, live demo) | **$0.0300** | $0.0300 | 7.6 s | 158 |
| medium (replay recordings) | **$0.0356** | $0.0356 | 10.1 s | 343 |

About $0.024 of each preview is the two input images (~3,050 image tokens), so quality changes the cost only a little. A preview at low quality costs about 3 chat turns. The try-on caps are separate from the chat caps: 3 previews per session and $10 per day (about 330 low-quality previews). Refused requests cost $0, because they are refused before any paid call. Moderation is free.
