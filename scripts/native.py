"""Build the native kernels into the current run's external cache."""
from pathlib import Path
import subprocess
import sys
import tempfile

from src.e3.environment import BASE, ROOT, require_run


def build(compiler, *, base=None):
    if base is None:
        require_run()
        base = BASE
    folder = base/"packed"
    folder.mkdir(parents=True,exist_ok=True)
    for name in ("select","quality"):
        source = ROOT/"src/e3"/(name+".cpp")
        target = folder/(name+".so")
        if target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns:
            continue
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            output = Path(tmp)/target.name
            subprocess.run([compiler,"-std=c++17","-O3","-ffp-contract=off","-fPIC","-shared",
                            "-Wall","-Wextra",str(source),"-o",str(output)],check=True)
            output.replace(target)


if __name__=="__main__":
    build(sys.argv[1])
