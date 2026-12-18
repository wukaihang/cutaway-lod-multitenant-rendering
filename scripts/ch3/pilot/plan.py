"""Generate reproducible pilot inputs without opening any volume or GPU."""
import argparse
import json
import math
from dataclasses import asdict, replace
from pathlib import Path

from src.data import get_dataset, load_scene_config, sha256_bytes, sha256_file, validate_scenes
from src.protocol import SceneState, canonical_json
from src.render import Camera

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "configs/ch3/pilot"
SCENES = ROOT / "configs/scenes/scenes.json"
DEFAULT_TF = "legacy-amplitude"
ALTERNATE_TF = "legacy-amplitude-half-density"


def digest(value):
    return sha256_bytes(canonical_json(value).encode())


def scene_at(asset, field, degrees, transfer=DEFAULT_TF):
    """XYZ voxel-centre coordinates, Z-up. Radius fits the bounding sphere."""
    target = tuple((n - 1) / 2 for n in reversed(asset.shape_zyx))
    radius = math.hypot(*target) / math.sin(math.radians(15)) * 1.05
    az, el = math.radians(degrees), math.radians(15)
    direction = (math.cos(az)*math.cos(el), math.sin(az)*math.cos(el), math.sin(el))
    eye = tuple(c + radius*d for c, d in zip(target, direction))
    camera = Camera(eye, target, (0, 0, 1), 30)
    camera.basis()
    return SceneState(asset.dataset_id, field, asdict(camera), None, transfer, "L0")


def timeline(config, asset, trajectory, seed):
    if trajectory not in ("A1", "A3"):
        raise ValueError("unsupported pilot trajectory")
    motion = config[trajectory]
    n = config["moving_inputs"]
    rows = []
    for i in range(n + 1):
        angle = seed % 360 + motion["sweep_deg"] * i / n
        tf = DEFAULT_TF
        changes = []
        if trajectory == "A3":
            if i >= motion["jump_index"]:
                angle += motion["jump_deg"]
            if i == motion["jump_index"]:
                changes.append("view_jump")
            if i >= motion["transfer_index"]:
                tf = ALTERNATE_TF
            if i == motion["transfer_index"]:
                changes.append("opacity_transfer_change")
        state = scene_at(asset, config["field"], angle, tf)
        rows.append(dict(input_seq=i+1, offset_ms=i*config["input_interval_ms"],
                         phase="static" if i == n else "active", changes=changes,
                         scene=state.to_dict()))
    return rows


def manifest(stage):
    if stage not in ("S0", "S1"):
        raise ValueError("unknown stage")
    path = CONFIG / (stage.lower()+".json")
    config = json.loads(path.read_text(encoding="utf-8"))
    asset = get_dataset(config.get("asset_id", "D4"))
    if (config["stage"] != stage or config["physical_gpu"] != 1
            or asset.asset_id != {"S0": "D3", "S1": "D4"}[stage]
            or config["field"] not in asset.fields or config["format"] != "PNG"):
        raise ValueError("invalid pilot configuration")
    result = dict(config=config, config_sha256=sha256_file(path)[0],
                  generator_sha256=sha256_file(__file__)[0],
                  asset_id=asset.asset_id, dataset_id=asset.dataset_id,
                  shape_zyx=asset.shape_zyx, recorded_sha256=asset.hash.recorded)
    if stage == "S0":
        result["inputs"] = [
            dict(case, input_seq=i, scene=scene_at(asset, config["field"],
                                                  case["azimuth_deg"]).to_dict())
            for i, case in enumerate(config["cases"], 1)]
        return result

    scenes = load_scene_config(SCENES)
    source = next(s for s in scenes if s.scene_id == config["source_scene"])
    if (source.asset_id, source.task_class, source.layout) != ("D4", "T2", "L0"):
        raise ValueError("expected D4 T2 L0")
    if (config["size_px"] != [1920, 1080] or config["trajectories"] != ["A1", "A3"]
            or config["strategies"] != ["B3-0", "B3-2"] or len(set(config["seeds"])) < 3
            or len(config["seeds"]) != len(set(config["seeds"]))
            or not 0 < config["A3"]["jump_index"] < config["A3"]["transfer_index"] < config["moving_inputs"]
            or min(config["input_interval_ms"], config["static_hold_ms"]) <= 0):
        raise ValueError("invalid S1 pairing or trajectory")
    result.update(source_sha256=sha256_file(SCENES)[0], blocks=[])
    for trajectory in config["trajectories"]:
        # Validate the legal combination without adding a seventh binding.
        validate_scenes([replace(source, trajectory=trajectory)])
        for seed in config["seeds"]:
            rows = timeline(config, asset, trajectory, seed)
            order = config["strategies"][::1 if len(result["blocks"]) % 2 == 0 else -1]
            block = f"D4-{trajectory}-T2-L0-{seed}"
            result["blocks"].append(dict(
                pairing_block=block, trajectory=trajectory, seed=seed,
                scene_origin="bound" if trajectory == source.trajectory else "pilot_variant",
                calibration_status=source.calibration_status, inputs=rows,
                static_until_ms=rows[-1]["offset_ms"] + config["static_hold_ms"],
                runs=[dict(run_id=f"{block}-{m}", method=m, input_sha256=digest(rows))
                      for m in order]))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("S0", "S1"))
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    data = manifest(args.stage)
    if args.full:
        print(canonical_json(data))
    else:
        print(args.stage, "config", data["config_sha256"], "manifest", digest(data))
        for block in data.get("blocks", []):
            print(block["pairing_block"], *(r["method"] for r in block["runs"]),
                  block["runs"][0]["input_sha256"])
