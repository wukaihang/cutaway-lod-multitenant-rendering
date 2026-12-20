"""Generate reproducible 30 Hz inputs using the build set only."""
import hashlib
import json

import numpy as np

from .gdb import OUT
from .prepare import require

FOLDER = OUT.parent/"e3-1"/"trajectories"
SEEDS = (3001, *range(3101, 3111))
SCALE = np.diag([1., 1., 12., 1.])


def view_projection(target, angle, distance):
    eye = np.array([np.sin(angle), -np.cos(angle), .65])*distance
    forward = -eye/np.linalg.norm(eye)
    right = np.cross(forward, [0.,0.,1.])
    right /= np.linalg.norm(right)
    view = np.eye(4)
    view[:3,:3] = [right, np.cross(right, forward), -forward]
    view[:3,3] = -view[:3,:3] @ (eye + SCALE[:3,:3] @ target)
    near, far = 3000., 300000.
    f = 1/np.tan(np.pi/6)
    proj = np.array([[f*9/16,0,0,0],[0,f,0,0],
                     [0,0,-(far+near)/(far-near),-2*near*far/(far-near)],[0,0,-1,0]])
    return proj @ view @ SCALE


def generate(seed, build):
    rng = np.random.default_rng(seed)
    # Every surviving interval represents 250 m of valid trace.
    k = int(rng.integers(len(build)))
    target = build[k].mean(axis=0)
    azimuth = rng.uniform(-np.pi, np.pi)
    t = np.arange(900)/300
    angle = azimuth + (np.minimum(t, 1.)-1)*2*np.pi
    distance = 96000 - 48000*np.clip(t-1, 0, 1)
    offset = -18000 + 36000*np.clip((t-2)*300/299, 0, 1)
    normal = np.array([-np.sin(azimuth), np.cos(azimuth), 0.])
    planes = np.column_stack((np.tile(normal, (len(t),1)), -normal@target-offset))
    matrices = np.stack([view_projection(target, a, d) for a, d in zip(angle, distance)])
    require(np.isfinite(matrices).all(), "Invalid camera")
    return dict(seed=seed, build_index=k, target=target, angle=angle, distance=distance,
                time_s=np.arange(900)/30, planes=planes, matrices=matrices)


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    with np.load(OUT/"ref/build.npz") as f:
        build = f["xyz"]
    manifest = {}
    for seed in SEEDS:
        path = FOLDER/f"{seed}.npz"
        trace = generate(seed, build)
        if path.exists():
            with np.load(path) as old:
                require(all(np.array_equal(old[key], val) for key, val in trace.items()),
                        f"Frozen input changed: {path}")
        else:
            np.savez(path, **trace)
        manifest[seed] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                              build_index=trace["build_index"], frames=len(trace["planes"]))
    (FOLDER/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print(manifest)


if __name__ == "__main__":
    main()
