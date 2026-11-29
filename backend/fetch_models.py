"""One-time download of the local try-on model (MediaPipe Pose Landmarker) into backend/models/ (git-ignored).

    python -m backend.fetch_models          # download (if missing) and verify the pinned SHA-256
    python -m backend.fetch_models --check  # verify only

The file is pinned to a versioned URL and checksum in constants.TRYON_POSE_MODEL; a mismatch deletes the download
and fails. Without the model, try-on is off ("Preview unavailable") and the rest of the app works as before.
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="verify the existing file only")
    a = ap.parse_args()
    spec = C.TRYON_POSE_MODEL
    path = MODELS_DIR / spec["file"]
    if not path.exists():
        if a.check:
            print(f"missing: {path}")
            return 1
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
        if not a.check:
            path.unlink()
        return 1
    print(f"ok: {path.relative_to(MODELS_DIR.parent.parent)} sha256 {got[:16]}… ({spec['licence']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
