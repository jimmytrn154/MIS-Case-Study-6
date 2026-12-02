"""One-time download of the local try-on models into backend/models/ (git-ignored): MediaPipe Pose Landmarker
(required for try-on) and the Selfie Multiclass Segmenter (optional: hair and face outlines; E-33).

    python -m backend.fetch_models          # download (if missing) and verify the pinned SHA-256
    python -m backend.fetch_models --check  # verify only

Each file is pinned to a versioned URL and checksum in constants.py; a mismatch deletes the download and fails.
Without the pose model, try-on is off ("Preview unavailable") and the rest of the app works as before.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request

from backend import constants as C
from backend.tryon_regions import MODELS_DIR


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(spec: dict, check_only: bool) -> bool:
    path = MODELS_DIR / spec["file"]
    if not path.exists():
        if check_only:
            print(f"missing: {path}")
            return False
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        print(f"downloading {spec['url']}")
        req = urllib.request.Request(spec["url"], headers={"User-Agent": "ua-turnaround-prototype"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.replace(path)
    got = sha256(path)
    if got != spec["sha256"]:
        print(f"checksum mismatch for {path.name}: {got} != {spec['sha256']}")
        if not check_only:
            path.unlink()
        return False
    print(f"ok: {path.relative_to(MODELS_DIR.parent.parent)} sha256 {got[:16]}… ({spec['licence']})")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="verify the existing files only")
    a = ap.parse_args()
    results = [fetch(spec, a.check) for spec in (C.TRYON_POSE_MODEL, C.TRYON_SEGMENT_MODEL)]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
