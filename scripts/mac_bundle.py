"""Pack only development measurements for Mac. Excludes GPU metadata and geometry."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from scripts.mac_tasks import audit


def package(root, dest):
    records = audit(root)
    with ZipFile(dest,"x",compression=ZIP_DEFLATED) as z:
        for name, result in records.items():
            if result is None:
                continue
            path = root/name
            fields = ("scene","seed","mode","divisor","frames","sha256","infeasible")
            for file in ("run.json","metrics.json"):
                info = json.loads((path/file).read_text())
                values = {k:info[k] for k in fields}
                if file == "metrics.json":
                    values.update(result["quality"],triangles=info["triangles"])
                z.writestr(f"formal/{name}/{file}",json.dumps(values,allow_nan=False))
            z.write(path/"frames.csv",f"formal/{name}/frames.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("formal",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    package(args.formal,args.output)
