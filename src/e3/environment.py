"""Git supplies code. Inputs, intermediates and measurements live outside it."""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def identifier(value):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", value):
        raise ValueError("Use a short identifier without path separators")
    return value


WORK = Path(os.getenv("CUTAWAY_WORK", Path.home()/"cutaway-work")).expanduser().resolve()
if WORK.is_relative_to(ROOT):
    raise ValueError("Choose CUTAWAY_WORK outside the checkout")
RUN = os.getenv("CUTAWAY_RUN")
BASE = WORK/"runs"/(identifier(RUN) if RUN is not None else ".offline")
REPORT = BASE/"chapter3"


def revision():
    return subprocess.check_output(["git","rev-parse","HEAD"], cwd=ROOT, text=True).strip()


def require_run():
    if not RUN:
        raise RuntimeError("Set CUTAWAY_RUN to a new run name")


def bind(chapter):
    """Keep chapter outputs separate. A resumed run retains its source commit."""
    import json
    require_run()
    if subprocess.check_output(["git","status","--porcelain"], cwd=ROOT):
        raise RuntimeError("Commit or remove local code changes before collecting measurements")
    record = dict(chapter=chapter, commit=revision())
    BASE.mkdir(parents=True, exist_ok=True)
    path = BASE/"chapter.json"
    if path.exists():
        if json.loads(path.read_text()) != record:
            raise RuntimeError("Chapter or Git revision changed. Select a new CUTAWAY_RUN.")
    else:
        with path.open("x") as f:
            json.dump(record, f, indent=2)
