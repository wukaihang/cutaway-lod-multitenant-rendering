"""Bundle both working trees and verified inputs, excluding lab results and venvs."""
import argparse
import csv
import hashlib
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
F3 = "f3-adasemseg-facies-z255-y512-x401-v1"


def checksum(path, method="sha256"):
    with path.open("rb") as f:
        return hashlib.file_digest(f, method).hexdigest()


def package(output, other, datasets):
    output.parent.mkdir(exist_ok=True, parents=True)
    if output.exists() or output.with_suffix(".tar.sha256").exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        temp = Path(tmp)
        stage = temp/"volume"
        subprocess.run([sys.executable,"-m","geosession.stage",str(stage)],cwd=other,check=True)
        with tarfile.open(temp/"release.tar","w",dereference=True) as tar:
            for name in ("Makefile","requirements.txt","requirements-figures.txt",
                         "scripts/rental.py","scripts/scale.py","docs/四卡租用服务器部署.md"):
                tar.add(ROOT/name, "mesh/"+name)
            for name in ("src","configs","tests"):
                for p in sorted((ROOT/name).rglob("*")):
                    if p.is_file() and p.suffix not in {".so",".pyc"} and "__pycache__" not in p.parts:
                        tar.add(p, "mesh/"+p.relative_to(ROOT).as_posix())
            for line in (ROOT/"configs/e3/sources.md5").read_text().splitlines():
                expected, name = line.split("  ",1)
                path = ROOT/"data"/name
                if checksum(path,"md5") != expected:
                    raise ValueError(f"Bad input: {name}")
                tar.add(path, "mesh/data/"+name)
            tar.add(stage,"volume")
            with (stage/"manifests/datasets.tsv").open() as f:
                row = next(r for r in csv.DictReader(f,delimiter="\t") if r["proposed_dataset_id"] == F3)
            path = Path(row["processed_artifact"])
            rel = Path(*path.parts[path.parts.index("datasets")+1:])
            if datasets:
                path = datasets/rel
            if checksum(path) != row["processed_sha256"]:
                raise ValueError("F3 checksum mismatch")
            tar.add(path,"volume/datasets/"+rel.as_posix())
        sha = checksum(temp/"release.tar")
        (temp/"release.tar").rename(output)
        output.with_suffix(".tar.sha256").write_text(f"{sha}  {output.name}\n")
        print(output,output.stat().st_size,sha)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"data/deploy/four-gpu.tar")
    parser.add_argument("--other",type=Path,default=ROOT.parent/"multi-gpu-geological-rendering")
    parser.add_argument("--datasets",type=Path,help="Directory containing processed/f3")
    args = parser.parse_args()
    package(args.out.resolve(),args.other.resolve(),args.datasets)
