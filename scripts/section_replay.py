"""Replay the CPU section selector on development traces. Requires only NumPy."""
import argparse
import json
from pathlib import Path

import numpy as np


def cost(count, levels):
    active = np.flatnonzero(levels >= 0)
    chosen = count[active, levels[active]]
    if np.any(chosen <= 0):
        raise ValueError("Selected an absent level")
    return int(chosen.sum()), int(count[active, 0].sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    with np.load(args.input, allow_pickle=False) as data:
        count = data["count"]
        print(json.dumps(dict(scene=str(data["scene"]), b32_triangles=[
            sum(cost(count, row)[0] for row in trace) for trace in data["levels"]])))


if __name__ == "__main__":
    main()
