"""CLAUDE.md §18.3: all business numbers live in constants.py. The frontend may only display numbers it
receives from the backend. This guard fails on percentages or 0.x decimals written into frontend source
(Tailwind spacing such as `py-0.5` is ignored because it is preceded by a hyphen)."""
import re
from pathlib import Path

FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
PATTERN = re.compile(r"(?<![\w.-])0\.\d+\b|\b\d+\s?%")


def test_no_business_numbers_in_frontend_source():
    hits = []
    for f in sorted(FRONTEND_SRC.rglob("*.ts*")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip().startswith("//"):
                continue
            for m in PATTERN.finditer(line):
                hits.append(f"{f.relative_to(FRONTEND_SRC)}:{n}: {m.group(0)}")
    assert not hits, "hardcoded numbers in frontend (move to constants.py / API):\n" + "\n".join(hits)
