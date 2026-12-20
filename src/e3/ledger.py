"""Verify device, trial isolation, identical culling and trajectory provenance."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import numpy as np
from .statistics import RESULTS,TAB
from .batch import matrix
from .environment import revision
from .replay import digest, CACHE
from .prepare import require
from .device import evidence_device, has_pid, matches

def main(core_only=False):
    card=evidence_device()
    source=Path(__file__).parent
    records=defaultdict(list)
    batches={}
    fingerprints={}
    expected = matrix(["core"]) if core_only else matrix()
    commit = revision()
    for scene,seed,method,div in expected:
        d=RESULTS/scene/str(seed)/f"{method}-{div}"
        path=d/"run.json"
        run=json.loads(path.read_text())
        tag=(d/"batch").read_text().strip()
        batch=batches.setdefault(tag,json.loads((RESULTS/(tag+".json")).read_text()))
        key=[run[k] for k in ("scene","seed","mode","divisor")]
        require(key == [scene,seed,method,div] and key in batch["schedule"] and batch["git"] == commit,"Unscheduled trajectory")
        require(matches(run["gpu"],card) and has_pid((d/"gpu.txt").read_text(),run["pid"],card["index"]),"GPU evidence")
        require(run["telemetry"] and all(matches(r,card) for r in run["telemetry"]),"GPU changed")
        require(run["resolution"]==[1920,1080] and run["frames"]==900,"Invalid format")
        pick=np.load(d/"levels.npy")
        active=hashlib.sha256(np.packbits(pick>=0)).hexdigest()
        records[tuple(key[:2])].append((active,run["sha256"]))
        fingerprints[str(d.relative_to(RESULTS))]={f.name:digest(f) for f in sorted(d.iterdir())
            if f.suffix in (".csv",".json",".npy",".npz",".png",".txt")}
    require(len(fingerprints)==len(expected),"Trial count mismatch")
    require(all(len(set(pairs))==1 for pairs in records.values()),"Culling/trajectory mismatch")
    for batch in batches.values():
        for name,sha in batch["sources"].items():
            actual = {"select.so":CACHE/"select.so", "requirements.txt":source.parents[1]/"requirements.txt",
                      "sources.md5":source.parents[1]/"configs/e3/sources.md5"}.get(name,source/name)
            require(digest(actual)==sha,f"Code drift: {name}")
    TAB.mkdir(exist_ok=True,parents=True)
    (TAB/("core_evidence.json" if core_only else "evidence.json")).write_text(json.dumps(dict(gpu=card["uuid"],paired_groups=len(records),
        trials=len(fingerprints),batches=batches,sha256=fingerprints),indent=2)+"\n")
    print("Validated",len(fingerprints),"replays across",len(records),"paired groups")

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--core",action="store_true")
    main(parser.parse_args().core)
