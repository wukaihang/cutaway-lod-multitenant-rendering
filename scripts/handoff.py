"""Publish only the mesh inputs consumed by the next chapter, with hashes."""
import argparse
import hashlib
import numpy as np
import json
from pathlib import Path
import shutil
import tempfile

from scripts.rental import atomic
from src.e3.design import SEEDS
from src.workload import QUALITY
from src.e3.environment import BASE, WORK, RUN, ROOT, REPORT, bind, identifier, revision
from src.e3.replay import digest

INTERFACES = WORK/"interfaces"
LINKS = ("e3-0", "e3-1", "packed/D1", "packed/full")


def links(manifest):
    extra = tuple("packed/"+s for s in manifest.get("external", []))
    return (LINKS + extra + (("calibration",) if manifest.get("profiles") else ())
            + (("quality",) if manifest.get("proofs") else ()))


def inputs(root, external=(), profiles=()):
    """Exclude binaries, trial outputs, visibility masks and quality tables."""
    for name in ("ref/build.npz","qem/build_error.npz"):
        yield Path("e3-0")/name
    traces = Path("e3-1/trajectories")
    yield traces/"manifest.json"
    for seed in (3001,*SEEDS):
        yield traces/f"{seed}.npz"
    for profile in profiles:
        yield Path("calibration")/identifier(profile)/"costs.json"
    for scene in ("D1","full",*external):
        if scene in ("D2","D3"):
            traces = Path("packed")/scene/"trajectories"
            yield traces/"manifest.json"
            for seed in (3001,*SEEDS):
                yield traces/f"{seed}.npz"
        folder = Path("packed")/scene
        desc = folder/"scene.json"
        yield desc
        layers = json.loads((root/desc).read_text())["names"]
        if len(set(layers)) != (41 if scene=="full" else 4) or len(set(layers)) != len(layers):
            raise ValueError(f"Bad layer inventory for {scene}")
        for layer in layers:
            identifier(layer)
            directory = folder/layer
            for name in ("vertices.npy","samples.npy","meta.npy"):
                yield directory/name
            kinds = ["qem","b33"] if (root/directory/"qem-levels.npy").exists() else ["fch","b33"]
            if layer=="Mi_10Trenton":
                kinds.append("fch")
            for kind in kinds:
                for suffix in ("faces","levels"):
                    yield directory/f"{kind}-{suffix}.npy"


def proof_name(scene, seed, mode, divisor):
    return f"{scene}-{seed}-{mode}-{divisor}.json"


def publish_proofs(folder, scenes, files):
    """Keep only hashes of frame decisions. Never pass measured test times to the scheduler."""
    names = []
    for scene in scenes:
        for seed in SEEDS:
            for mode in ("B32","B33","FCH_CAFE","FLAT"):
                for divisor in QUALITY.values():
                    trial = BASE/"formal"/scene/str(seed)/f"{mode}-{divisor}"
                    if not (trial/"run.json").exists():
                        continue
                    run = json.loads((trial/"run.json").read_text())
                    if [run[k] for k in ("scene","seed","mode","divisor","frames")] != [scene,seed,mode,divisor,900]:
                        raise ValueError(f"Incorrect trial {trial}")
                    levels = np.load(trial/"levels.npy",mmap_mode="r")
                    if levels.dtype != np.int8 or levels.ndim != 2 or len(levels)!=900:
                        raise ValueError(f"Invalid levels {trial}")
                    name = proof_name(scene,seed,mode,divisor)
                    path = folder/"quality"/name
                    path.parent.mkdir(exist_ok=True)
                    atomic(path,dict(trajectory=run["sha256"],levels=[
                        hashlib.sha256(row.tobytes()).hexdigest() for row in levels]))
                    files[str(path.relative_to(folder))] = digest(path)
                    names.append(name)
    return names


def export():
    bind(3)
    evidence = REPORT/"tables/core_evidence.json"
    if not evidence.is_file():
        raise RuntimeError("Run make e3-core-evaluate before publishing inputs")
    INTERFACES.mkdir(parents=True,exist_ok=True)
    target=INTERFACES/RUN
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=INTERFACES) as tmp:
        folder=Path(tmp)/"inputs"
        files={}
        external = [s for s in ("D2","D3") if (BASE/"packed"/s/"scene.json").exists()]
        profiles = sorted(f.parent.name for f in (REPORT/"calibration").glob("*/costs.json"))
        for rel in inputs(BASE,external,profiles):
            source = (REPORT if rel.parts[0]=="calibration" else BASE)/rel
            dest=folder/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,dest)
            files[str(rel)]=digest(dest)
        proofs = publish_proofs(folder,["D1","full",*external],files)
        manifest=dict(schema=2,proofs=proofs,external=external,profiles=profiles,quality=QUALITY,run=RUN,commit=revision(),core_evidence=digest(evidence),
                      selector=digest(ROOT/"src/e3/select.cpp"),files=files)
        atomic(folder/"manifest.json",manifest)
        folder.rename(target)
    print(target, len(files), "files", digest(target/"manifest.json"))


def verify(folder):
    manifest = json.loads((folder/"manifest.json").read_text())
    if (manifest["schema"] not in (1,2) or manifest["run"]!=folder.name
            or manifest["selector"]!=digest(ROOT/"src/e3/select.cpp")):
        raise ValueError("Incompatible input release or changed selector")
    external = manifest.get("external",[])
    if not set(external) <= {"D2","D3"} or (manifest["schema"]==2 and manifest["quality"]!=QUALITY):
        raise ValueError("Unsupported scene or quality contract")
    expected = {str(rel) for rel in inputs(folder,external,manifest.get("profiles",[]))}
    for name in manifest.get("proofs",[]):
        if Path(name).name != name or not name.endswith(".json"):
            raise ValueError("Invalid quality record")
        expected.add("quality/"+name)
    if expected != manifest["files"].keys():
        raise ValueError("Incomplete mesh interface")
    for rel,sha in manifest["files"].items():
        if digest(folder/rel)!=sha:
            raise ValueError(f"Changed input {rel}")
    return dict(run=manifest["run"],commit=manifest["commit"],sha256=digest(folder/"manifest.json"))


def attach(name):
    bind(4)
    folder=INTERFACES/identifier(name)
    receipt=verify(folder)
    path=BASE/"inputs.json"
    if path.exists() and json.loads(path.read_text())!=receipt:
        raise ValueError("This run already uses different inputs")
    for rel in links(json.loads((folder/"manifest.json").read_text())):
        dest=BASE/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.is_symlink() and dest.resolve()==(folder/rel).resolve():
            continue
        dest.symlink_to(folder/rel,target_is_directory=True)
    atomic(path,receipt)
    print("Verified", receipt)


def check():
    bind(4)
    receipt=json.loads((BASE/"inputs.json").read_text())
    folder=INTERFACES/identifier(receipt["run"])
    if digest(folder/"manifest.json") != receipt["sha256"] or any(
        (BASE/rel).resolve(strict=True)!=(folder/rel).resolve(strict=True) for rel in links(json.loads((folder/"manifest.json").read_text()))
    ):
        raise ValueError("Input release changed. Recheck with make e4-import")
    return receipt


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("export","import"))
    parser.add_argument("--from-run")
    args=parser.parse_args()
    if args.action=="export":
        export()
    elif args.from_run:
        attach(args.from_run)
    else:
        parser.error("Provide the frozen chapter 3 run with --from-run")
