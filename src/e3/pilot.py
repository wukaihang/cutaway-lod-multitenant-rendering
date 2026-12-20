"""E3-0 single-GPU smoke test: fixed REF masks, baselines and FCH ablations."""
import csv
import hashlib
import json
import os
from pathlib import Path
import time

import moderngl as gl
import numpy as np
from PIL import Image

from .environment import revision
from .device import has_pid, create, idle_check, snapshot, smi
from .gdb import OUT
from .prepare import BLOCK, EXPECTED, require
from .solver import choose, exhaustive
from .trajectories import FOLDER, view_projection

METHODS = {"REF": "qem", "B31": "qem", "B32": "qem", "B33": "b33",
           "QEM_CAFE": "qem", "FCH_SSE": "fch", "FCH_CAFE": "fch", "FLAT": "fch"}
W, H = 1280, 720
CLIPS = np.linspace(-24000, 24000, 24)
TARGET = np.array([132000., 52000., -2300.])


VERTEX = """
#version 430
uniform mat4 matrix;
uniform vec4 clip_plane;
in vec3 position;
out vec3 local;
out float keep;
void main(){
    gl_Position=matrix*vec4(position,1);
    keep=dot(clip_plane,vec4(position,1));
    local=position;
}
"""
FRAGMENT = """
#version 430
in vec3 local;
in float keep;
uniform int layer;
layout(location=0) out vec4 geometry;
layout(location=1) out vec4 color;
void main(){
    vec3 n=normalize(cross(dFdx(local),dFdy(local))*vec3(12,12,1));
    float dz=fwidth(gl_FragCoord.z);
    if(keep<0) discard;
    geometry=vec4(float(layer),gl_FragCoord.z,dz,local.z);
    vec3 palette[4]=vec3[4](vec3(.30,.70,.70),vec3(.94,.76,.47),
                            vec3(.84,.46,.31),vec3(.42,.51,.73));
    float diffuse=clamp(dot(n,normalize(vec3(-.6,.2,.77))),.0,1.);
    color=vec4(palette[layer-1]*(.47+.62*diffuse),1.);
}
"""


def camera(t):
    angle = .4*np.sin(t*np.pi*2)
    return view_projection(TARGET, angle, 68000)


def project(points, matrix, plane):
    clip = points @ matrix[:,:3].T + matrix[:,3]
    w = clip[..., 3]
    inside = (np.abs(clip[..., :3]) <= w[..., None]).all(axis=-1)
    inside &= (points @ plane[:3] + plane[3] >= 0) & (w>0)
    return clip, inside


def visible(points, matrix, plane, frame):
    clip, inside = project(points, matrix, plane)
    ndc = clip[..., :3] / np.where(inside, clip[..., 3], 1.)[..., None]
    xy = ((ndc[..., :2]+1)*[W/2,H/2]).astype(int)
    pixels = frame[xy[...,1].clip(0,H-1), xy[...,0].clip(0,W-1)]
    # Allow the footprint of half a pixel on a tilted surface plus float roundoff.
    tolerance = .5*pixels[...,2] + 2e-6
    depth_ok = abs(.5*(ndc[...,2]+1) - pixels[...,1]) <= tolerance
    return (inside & (pixels[...,0] == 1) & depth_ok).all(axis=1)


class Surface:
    def __init__(self, ctx, program, name, kind):
        with np.load(OUT/"ref"/f"{name}.npz") as f:
            xyz, blocks, index = f["xyz"], f["blocks"], f["index"]
        with np.load(OUT/kind/f"{name}.npz") as f:
            faces, self.table = f["faces"], f["table"]
        self.vao = ctx.vertex_array(program, [(ctx.buffer(xyz.astype("f4")), "3f", "position")],
                                    ctx.buffer(faces))
        self.commands = ctx.buffer(reserve=20*len(blocks))
        self.samples, self.ids, bounds = [], [], []
        for k, (i,j,start,end) in enumerate(blocks):
            indices = np.unique(faces[start:end])
            vertices = xyz[indices]
            bounds.append([vertices.min(0), vertices.max(0)])
            sample = index[i:i+BLOCK+1:8, j:j+BLOCK+1:8].ravel()
            values = xyz[sample[np.isin(sample, indices)]]
            self.samples.append(values)
            self.ids.extend([k]*len(values))
        self.ids = np.asarray(self.ids, dtype=int)
        self.samples = np.vstack(self.samples)
        self.bounds = np.array(bounds)
        self.n = len(blocks)
        self.e_pair = np.zeros_like(self.table[:,:,2])
        self.build = None
        if name == "Mi_10Trenton":
            self.e_pair = np.load(OUT/kind/"pair_max.npy")
            with np.load(OUT/"ref/build.npz") as f:
                self.build = f["xyz"]
            with np.load(OUT/kind/"build_error.npz") as f:
                self.build_ids = f["blocks"][:,0]

    def weights(self, matrix, plane):
        # Plane tests on the positive support corner of each reference AABB.
        planes = np.vstack((matrix[3]+matrix[:3], matrix[3]-matrix[:3], plane))
        support = np.where(planes[:, :3] >= 0, self.bounds[:,1,None,:], self.bounds[:,0,None,:])
        active = (np.sum(support*planes[:, :3], axis=2)+planes[:,3] >= 0).all(axis=1)
        return active

    def scores(self, matrix, plane, mode):
        ez = self.table[:,:,2]
        if mode == "FLAT":
            return np.maximum(ez, self.e_pair)
        if mode in ("B32", "B33", "FCH_SSE"):
            w = matrix[3]
            corner = np.where(w[:3]>=0, self.bounds[:,0], self.bounds[:,1])
            depth = np.maximum(3000, corner@w[:3]+w[3])
            # Common display scale on all vertical deviations.
            return ez*(12*H/(2*np.tan(np.pi/6))/depth[:,None])
        def fraction(ids, points):
            _, valid = project(points, matrix, plane)
            if valid.ndim == 2:
                valid = valid.all(axis=1)
            totals = np.bincount(ids, minlength=self.n)
            return np.bincount(ids[valid], minlength=self.n)/np.maximum(1, totals)
        a = fraction(self.ids, self.samples)
        b = fraction(self.build_ids, self.build) if self.build is not None else np.zeros(self.n)
        return np.maximum(a[:,None]*np.where(np.isfinite(ez), ez, 0), b[:,None]*self.e_pair)

    def draw(self, levels):
        ids = np.flatnonzero(levels>=0)
        if not len(ids):
            return
        chosen = self.table[ids, levels[ids]]
        calls = np.zeros((len(ids),5), dtype=np.uint32)
        calls[:,0] = 3*chosen[:,1]
        calls[:,1] = 1
        calls[:,2] = 3*chosen[:,0]
        self.commands.write(calls)
        self.vao.render_indirect(self.commands, count=len(ids))


def select(surfaces, matrix, plane, mode, divisor=4):
    active = np.concatenate([s.weights(matrix, plane) for s in surfaces])
    table = np.concatenate([s.table for s in surfaces])[active]
    n = int(table[:,0,1].sum())
    levels = np.full(len(active), -1, dtype=int)
    if mode == "REF":
        levels[active] = 0
        return levels, n, n, 0.
    budget = n//divisor
    if mode == "B31":
        last = (table[:,:,1] > 0).sum(axis=1)-1
        for k in range(table.shape[1]):
            selected = np.minimum(k, last)
            total = int(table[np.arange(len(table)), selected, 1].sum())
            if total <= budget:
                levels[active] = selected
                return levels, budget, total, k
        raise ValueError(f"Infeasible common level at {budget}")
    q = np.concatenate([s.scores(matrix, plane, mode) for s in surfaces])[active]
    groups = [[(float(e), int(c)) for e, c in zip(row, costs) if c]
              for row, costs in zip(q, table[:,:,1])]
    result = choose(groups, budget)
    require(result is not None, f"Infeasible pilot budget {budget}")
    threshold, selected, total = result
    levels[active] = selected
    require(total == table[np.arange(len(table)), selected, 1].sum() <= budget, "Invalid cost")
    return levels, budget, total, threshold


def render(ctx, fbo, program, surfaces, matrix, plane, mode, divisor=4):
    start = time.perf_counter_ns()
    levels, budget, triangles, threshold = select(surfaces, matrix, plane, mode, divisor)
    program["matrix"].write(matrix.T.astype("f4").tobytes())
    program["clip_plane"].value = tuple(plane)
    fbo.clear()
    i = 0
    for layer, s in enumerate(surfaces, 1):
        program["layer"].value = layer
        s.draw(levels[i:i+s.n])
        i += s.n
    ctx.finish()
    ms = (time.perf_counter_ns()-start)/1e6
    # Readbacks and the offline evaluator are excluded from the timing.
    frame = np.frombuffer(fbo.read(attachment=0, components=4, dtype="f4"), np.float32).reshape(H,W,4)
    return frame, levels, dict(budget=budget, triangles=triangles, threshold=threshold, ms=ms)


def main():
    import argparse
    global W, H
    parser = argparse.ArgumentParser()
    parser.add_argument("--calibrate", action="store_true")
    calibrate = parser.parse_args().calibrate
    if calibrate:
        W, H = 1920, 1080
        path = FOLDER/"3001.npz"
        with np.load(path) as f:
            states = list(zip(f["matrices"], f["planes"], strict=True))
        divisors = (8, 4, 2)
        folder = OUT/"calibration"
    else:
        W, H = 1280, 720
        states = [(camera(i/(len(CLIPS)-1)), np.array([0.,1.,0.,-TARGET[1]-cut]))
                  for i, cut in enumerate(CLIPS)]
        divisors = (4,)
        folder = OUT/"pilot-full"
    jobs = {"REF": ("REF", 1)}
    for divisor in divisors:
        for mode in list(METHODS)[1:]:
            label = f"{mode}_1of{divisor}" if calibrate else mode
            jobs[label] = (mode, divisor)
    folder.mkdir(exist_ok=True, parents=True)
    metadata = dict(start=time.strftime("%F %T %z"), resolution=[W,H], seed=3001 if calibrate else None,
                    methods=METHODS, metis_seed=3001, jobs=jobs, git=revision(),
                    exhaustive=exhaustive(), sources={f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                    for f in Path(__file__).parent.glob("*") if f.is_file()})
    require(metadata["exhaustive"] == 129720, "Incomplete regression")
    if calibrate:
        metadata["trajectory_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    metadata["inputs"] = json.loads((OUT/"ref/summary.json").read_text())["inputs"]
    ctx, metadata["device"] = create()
    program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
    fbo = ctx.framebuffer([ctx.texture((W,H),4,dtype="f4"),ctx.texture((W,H),4)],
                          ctx.depth_texture((W,H)))
    fbo.use()
    ctx.enable(gl.DEPTH_TEST)
    meshes, probes = {}, {}
    for kind in dict.fromkeys(METHODS.values()):
        meshes[kind] = [meshes["qem"][i] if kind == "fch" and i else Surface(ctx, program, name, kind)
                        for i, name in enumerate(EXPECTED)]
        with np.load(OUT/kind/"eval_error.npz") as f:
            probes[kind] = f["blocks"], f["error"]
    nvsmi = smi()
    require(has_pid(nvsmi, os.getpid()), "EGL process not on selected GPU")
    (folder/"gpu.txt").write_text(nvsmi+"\n")
    with np.load(OUT/"ref/eval.npz") as f:
        points = f["xyz"]
    differences = {m: [] for m in jobs}
    records, masks, cameras, picks, telemetry = [], [], [], [], []
    for frame_id, (matrix, plane) in enumerate(states):
        if frame_id % (30 if calibrate else 4) == 0:
            print(frame_id, time.strftime("%T"), flush=True)
            idle_check()
            telemetry.append(snapshot())
        cameras.append(np.vstack([matrix, plane]))
        for label, (mode, divisor) in jobs.items():
            kind = METHODS[mode]
            surfaces = meshes[kind]
            blocks, error = probes[kind]
            image, levels, stats = render(ctx, fbo, program, surfaces, matrix, plane, mode, divisor)
            mask = visible(points, matrix, plane, image)
            if mode == "REF":
                ref = mask
                masks.append(ref)
                if frame_id == 0:
                    duplicate, _, _ = render(ctx, fbo, program, surfaces, matrix, plane, mode)
                    require(np.array_equal(duplicate, image), "Nonrepeatable REF")
                    require(ref.any(), "First cut has no reference pairs")
                    z = np.frombuffer(fbo.read(attachment=-1, components=1, dtype="f4"),
                                      np.float32).reshape(H,W)
                    covered = image[...,0] > 0
                    dz = float(abs(z[covered]-image[...,1][covered]).max())
                    require(dz < 2e-6, "Depth attachment mismatch")
                    metadata["depth_max_abs"] = dz
                    check = points[ref]
                    wrong = image.copy()
                    wrong[...,0] = 2
                    require(not visible(check, matrix, plane, wrong).any(), "Layer test")
                    wrong[...,0] = 1
                    wrong[...,1] = 0
                    require(not visible(check, matrix, plane, wrong).any(), "Depth test")
                    require(not visible(check, matrix, -plane, image).any(), "Cut test")
            if frame_id in (0, len(states)//2, len(states)-1):
                rgb = fbo.read(attachment=1, components=3, alignment=1)
                Image.frombytes("RGB", (W,H), rgb).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(
                    folder/f"{frame_id:02}_{label}.png")
            ids = np.flatnonzero(ref)
            chosen = levels[blocks[ids]]
            require((chosen>=0).all(), "Reference pair culled")
            eps = error[ids[:,None], np.arange(2), chosen]
            diff = abs(eps[:,0]-eps[:,1])
            require(np.isfinite(diff).all(), "Invalid evaluation")
            if mode == "REF":
                require((diff==0).all(), "Reference self-comparison failed")
            differences[label].append(diff)
            picks.append(levels.astype(np.int8))
            stats.update(frame=frame_id, method=label, visible=len(ids),
                         changed=int((mask != ref).sum()),
                         p95_m=float(np.percentile(diff,95)) if len(ids) else None)
            records.append(stats)
    idle_check()
    telemetry.append(snapshot())
    ctx.release()
    summary = {}
    for mode, values in differences.items():
        pooled = np.concatenate(values)
        rows = [r for r in records if r["method"] == mode]
        summary[mode] = dict(p95_m=float(np.percentile(pooled, 95)) if len(pooled) else None,
                             observations=len(pooled), changed=sum(r["changed"] for r in rows),
                             budget_violations=sum(r["triangles"] > r["budget"] for r in rows),
                             triangles=sum(r["triangles"] for r in rows),
                             budget=sum(r["budget"] for r in rows))
    metadata.update(summary=summary, end=time.strftime("%F %T %z"), telemetry=telemetry)
    with (folder/"frames.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    np.savez(folder/"replay.npz", cameras=cameras, visible=masks, levels=picks)
    (folder/"run.json").write_text(json.dumps(metadata, indent=2)+"\n")
    print(metadata["device"], "frames", len(records), "visible", np.sum(masks))
    print(summary)


if __name__ == "__main__":
    main()
