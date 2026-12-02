# Try-on replay fixtures (CLAUDE.md §7, §13)

**Nothing of a real person is stored here** (repo owner decision 2 Dec 2026). Reviewed try-on fixtures live
outside the repo, in `~/Documents/ua-private/replay/tryon` (`REPLAY_PRIVATE_DIR`), and everything in this folder
except this README is git-ignored as a second line of defence.

- Recorded with `python -m backend.record_tryon --photo ~/Documents/ua-private/<photo> --consent-ref <id> --reviewer "<name>"`.
  Each preview is shown next to the photo and written only after the reviewer confirms: identity preserved,
  outfit unchanged outside the region, no added garments.
- `python -m backend.export_replay_assets` bundles the reviewed previews and the downscaled product photos for
  `npm run build:replay`. The replay file is for private submission only and is never committed.
