# Try-on replay fixtures (CLAUDE.md §7)

Only **watermarked previews** of **one team member who gave written consent** live here, each with a
`<name>.json` metadata file (SKU, colour, caption, quality, consent reference, recorded date).

- Recorded with `python -m backend.record_tryon --photo <path outside the repo> --consent-ref <id>`.
- The **source photo is never written here or anywhere in the repo**: the recorder reads it from outside the repo,
  processes it in memory and writes only the watermarked output. It refuses to write an image without the watermark.
- The signed consent form is kept outside the repo; only its reference id is recorded.
- `backend/tests/test_tryon.py::test_replay_fixtures_are_watermarked_previews_only` checks every image here.

Status: TODO(team) — no consented recording yet.
