"""Download a real Poseidon seismic crop for optional scale measurements.

The output contains amplitude only. It is not a geological facies ground-truth
dataset and must not be used for facies comparisons.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from numcodecs import Blosc

BASE = "https://tgs-opendata-poseidon.s3.amazonaws.com/near_stack.mdio"
SOURCE_SHAPE_XYZ = (3437, 5053, 1501)
SOURCE_CHUNK_XYZ = (128, 128, 128)
CROP_XYZ = ((512, 2560), (1024, 3072), (0, 1501))
DATASET_ID = "poseidon-near-z1501-y2048-x2048-v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(16 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_url(url: str) -> bytes:
    for attempt in range(6):
        try:
            with urlopen(url, timeout=90) as response:
                return response.read()
        except (OSError, HTTPException):
            if attempt == 5:
                raise
            time.sleep(min(2**attempt, 20))
    raise AssertionError("unreachable")


def _chunk_keys() -> list[tuple[int, int, int]]:
    starts = [range(lo // 128, (hi + 127) // 128) for lo, hi in CROP_XYZ]
    return [(x, y, z) for x in starts[0] for y in starts[1] for z in starts[2]]


def _valid_chunk(blob: bytes) -> bool:
    try:
        return len(Blosc().decode(blob)) == 128**3 * np.dtype("<f4").itemsize
    except (ValueError, RuntimeError, TypeError):
        return False


def _download_one(key: tuple[int, int, int], cache: Path) -> tuple[str, int, str]:
    name = "-".join(map(str, key)) + ".blosc"
    target = cache / name
    if target.is_file() and _valid_chunk(target.read_bytes()):
        return name, target.stat().st_size, sha256_file(target)
    url = f"{BASE}/seismic/{key[0]}/{key[1]}/{key[2]}"
    blob = _read_url(url)
    if not _valid_chunk(blob):
        raise ValueError(f"invalid compressed seismic chunk: {url}")
    temporary = cache / (name + f".{os.getpid()}.part")
    temporary.write_bytes(blob)
    temporary.replace(target)
    return name, len(blob), hashlib.sha256(blob).hexdigest()


def _verify_metadata() -> str:
    raw = _read_url(f"{BASE}/.zmetadata")
    metadata = json.loads(raw)["metadata"]["seismic/.zarray"]
    expected = {
        "shape": list(SOURCE_SHAPE_XYZ),
        "chunks": list(SOURCE_CHUNK_XYZ),
        "dtype": "<f4",
    }
    for field, value in expected.items():
        if metadata[field] != value:
            raise ValueError(f"source {field} changed: {metadata[field]!r}")
    if metadata["compressor"]["id"] != "blosc":
        raise ValueError("unsupported source compressor")
    return hashlib.sha256(raw).hexdigest()


def prepare(output_root: Path, workers: int) -> Path:
    if not 1 <= workers <= 32:
        raise ValueError("workers must be between 1 and 32")
    metadata_sha256 = _verify_metadata()
    output_root.mkdir(parents=True, exist_ok=True)
    cache = output_root / "source_chunks"
    cache.mkdir(exist_ok=True)
    output = output_root / "amplitude.npy"
    manifest_path = output_root / "manifest.json"
    if output.exists() and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("amplitude_sha256") == sha256_file(output):
            return output
        raise ValueError("existing amplitude does not match its manifest")
    if output.exists() or manifest_path.exists():
        raise ValueError("incomplete final output exists; inspect before retrying")

    keys = _chunk_keys()
    sources: dict[str, dict[str, object]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_download_one, key, cache): key for key in keys}
        for index, future in enumerate(as_completed(futures), 1):
            name, size, digest = future.result()
            sources[name] = {"size": size, "sha256": digest}
            if index % 100 == 0 or index == len(keys):
                print(
                    json.dumps(
                        {"action": "download", "complete": index, "total": len(keys)}
                    ),
                    flush=True,
                )

    shape_zyx = tuple(hi - lo for lo, hi in reversed(CROP_XYZ))
    pending = output_root / "amplitude.npy.incomplete"
    array = np.lib.format.open_memmap(pending, mode="w+", dtype="<f4", shape=shape_zyx)
    minimum = float("inf")
    maximum = float("-inf")
    nonzero = 0
    codec = Blosc()
    for index, key in enumerate(keys, 1):
        blob = (cache / ("-".join(map(str, key)) + ".blosc")).read_bytes()
        source = np.frombuffer(codec.decode(blob), dtype="<f4").reshape(
            SOURCE_CHUNK_XYZ
        )
        local = []
        target = []
        for axis, chunk_index in enumerate(key):
            lo, hi = CROP_XYZ[axis]
            source_lo = max(chunk_index * 128, lo)
            source_hi = min((chunk_index + 1) * 128, hi)
            local.append(
                slice(source_lo - chunk_index * 128, source_hi - chunk_index * 128)
            )
            target.append(slice(source_lo - lo, source_hi - lo))
        values = source[tuple(local)]
        if not np.isfinite(values).all():
            raise ValueError(f"nonfinite amplitude in source chunk {key}")
        minimum = min(minimum, float(values.min()))
        maximum = max(maximum, float(values.max()))
        nonzero += int(np.count_nonzero(values))
        array[tuple(reversed(target))] = values.transpose(2, 1, 0)
        if index % 100 == 0 or index == len(keys):
            array.flush()
            print(
                json.dumps(
                    {"action": "convert", "complete": index, "total": len(keys)}
                ),
                flush=True,
            )
    array.flush()
    del array
    nonzero_fraction = nonzero / int(np.prod(shape_zyx))
    if nonzero_fraction < 0.5:
        raise ValueError(
            f"selected Poseidon crop is mostly empty: {nonzero_fraction:.3f}"
        )
    amplitude_sha256 = sha256_file(pending)
    pending.replace(output)
    manifest = {
        "dataset_id": DATASET_ID,
        "source": BASE,
        "source_metadata_sha256": metadata_sha256,
        "source_shape_xyz": SOURCE_SHAPE_XYZ,
        "source_chunk_xyz": SOURCE_CHUNK_XYZ,
        "crop_xyz": CROP_XYZ,
        "output_shape_zyx": shape_zyx,
        "coordinate_unit": "sample_index",
        "attribute": "near_angle_stack_amplitude",
        "geological_labels_available": False,
        "minimum": minimum,
        "maximum": maximum,
        "nonzero_voxel_fraction": nonzero_fraction,
        "source_chunks": sources,
        "amplitude_sha256": amplitude_sha256,
        "created_utc": datetime.now(UTC).isoformat(),
    }
    temporary_manifest = output_root / "manifest.json.incomplete"
    temporary_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    temporary_manifest.replace(manifest_path)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(
            "/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets/processed/poseidon/"
            + DATASET_ID
        ),
    )
    parser.add_argument("--workers", type=int, default=8)
    options = parser.parse_args()
    print(prepare(options.output_root, options.workers))
