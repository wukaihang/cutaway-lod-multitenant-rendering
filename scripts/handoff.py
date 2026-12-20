"""Publish only the mesh inputs consumed by the next chapter, with hashes."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from scripts.rental import atomic
from src.e3.design import SEEDS
from src.e3.environment import BASE, WORK, RUN, ROOT, REPORT, bind, identifier, revision
from src.e3.replay import digest

INTERFACES = WORK/"interfaces"
LINKS = ("e3-0", "e3-1", "packed/D1", "packed/full")


def inputs(root):
    """Exclude binaries, trial outputs, visibility masks and quality tables."""
    for name in ("ref/build.npz","qem/build_error.npz"):
        yield Path("e3-0")/name
    traces = Path("e3-1/trajectories")
    yield traces/"manifest.json"
    for seed in (3001,*SEEDS):
        yield traces/f"{seed}.npz"
    for scene in ("D1","full"):
        folder = Path("packed")/scene
        desc = folder/"scene.json"
        yield desc
        layers = json.loads((root/desc).read_text())["names"]
        if len(set(layers)) != (4 if scene=="D1" else 41) or len(set(layers)) != len(layers):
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
        for rel in inputs(BASE):
            dest=folder/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(BASE/rel,dest)
            files[str(rel)]=digest(dest)
        manifest=dict(schema=1,run=RUN,commit=revision(),core_evidence=digest(evidence),
                      selector=digest(ROOT/"src/e3/select.cpp"),files=files)
        atomic(folder/"manifest.json",manifest)
        folder.rename(target)
    print(target, len(files), "files", digest(target/"manifest.json"))


def verify(folder):
    manifest = json.loads((folder/"manifest.json").read_text())
    if (manifest["schema"]!=1 or manifest["run"]!=folder.name
            or manifest["selector"]!=digest(ROOT/"src/e3/select.cpp")):
        raise ValueError("Incompatible input release or changed selector")
    expected = {str(rel) for rel in inputs(folder)}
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
    for rel in LINKS:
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
        (BASE/rel).resolve(strict=True)!=(folder/rel).resolve(strict=True) for rel in LINKS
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
