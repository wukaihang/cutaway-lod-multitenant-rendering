"""One output tree per rental. Unset means historical, offline reads only."""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = os.getenv("CUTAWAY_RUN")
if RUN is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", RUN):
    raise ValueError("CUTAWAY_RUN must be a short campaign name without path separators")
BASE = ROOT / "data" / "rental" / RUN if RUN else ROOT / "data" / "runs"
REPORT = BASE / "chapter3" if RUN else ROOT / "docs" / "chapter3"


def revision():
    if not (ROOT/".git").exists():
        return "source-bundle"
    git = subprocess.run(["git","rev-parse","HEAD"], cwd=ROOT, capture_output=True, text=True)
    return git.stdout.strip() if not git.returncode else "source-bundle"
