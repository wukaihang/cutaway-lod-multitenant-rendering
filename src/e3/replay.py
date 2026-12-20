"""One isolated Chapter 3 GPU replay. The selector never receives REF masks."""
import ctypes as ct
import csv
import hashlib
import json
import os
from pathlib import Path
import resource
import time
import sys

import moderngl as gl
import numpy as np
from PIL import Image

from . import pilot
from .design import SEEDS
from .device import has_pid, create, idle_check, snapshot, smi
from .gdb import OUT
from .pack import CACHE
from .prepare import require
from .trajectories import FOLDER

MODES = dict(REF=0, B31=1, B32=2, B33=2, FCH_SSE=2, QEM_CAFE=3,
             FCH_CAFE=3, FLAT=4, HEIGHT=5, GREEDY=6)
W,H = 1920,1080
# Offline gather reads the geometry attachment only after the timed sync.
GATHER = """
#version 430
layout(local_size_x=128) in;
layout(binding=0,rgba32f) readonly uniform image2D image;
layout(std430,binding=1) readonly buffer Input { dvec4 points[]; };
layout(std430,binding=2) writeonly buffer Output { uint flags[]; };
uniform dmat4 view;
uniform dvec4 plane;
uniform int count;
uint probe(dvec4 p){
    dvec4 q=view*p;
    if(q.w<=0 || any(greaterThan(abs(q.xyz),dvec3(q.w)))) return 0u;
    if(dot(plane,p)<0) return 1u;
    dvec3 pos=q.xyz/q.w;
    ivec2 pixel=clamp(ivec2((pos.xy+1)*dvec2(960,540)),ivec2(0),ivec2(1919,1079));
    vec4 frag=imageLoad(image,pixel);
    if(frag.x!=1 || abs((pos.z+1)*0.5-frag.y)>0.5*frag.z+2e-6) return 3u;
    return 7u;
}
void main(){
    uint i=gl_GlobalInvocationID.x;
    if(i<count) flags[i]=probe(points[2*i]) & probe(points[2*i+1]);
}
"""


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def hierarchy(scene, mode):
    if mode=="B33":
        return "b33"
    if mode in ("B31","B32","QEM_CAFE","REF") or scene in ("D2","D3"):
        return "qem"
    return "fch"


def kind_for(d,kind):
    # The 41-layer pack stores non-Trenton QEM meshes once under fch.
    # Only Trenton had pairs and therefore a distinct FCH hierarchy.
    if d.name != "Mi_10Trenton" and kind in ("qem","fch") and d.parent.name=="full":
        return "qem" if (d/"qem-levels.npy").exists() else "fch"
    return "qem" if kind=="fch" and not (d/"fch-levels.npy").exists() else kind


def load_arrays(folder, desc, kind, pairs, ids):
    meta, table, samples = [], [], []
    for name in desc["names"]:
        d = folder/name
        meta.append(np.load(d/"meta.npy"))
        table.append(np.load(d/(kind_for(d,kind)+"-levels.npy")))
        samples.append(np.load(d/"samples.npy"))
    raw = np.concatenate(meta)
    ends = np.cumsum(raw[:,6])
    order = np.argsort(ids,kind="stable")
    last = np.cumsum(np.bincount(ids,minlength=len(raw)))
    meta = np.column_stack((raw[:,:6],ends-raw[:,6],ends,np.r_[0,last[:-1]],last))
    return meta, np.concatenate(table), np.vstack(samples), np.ascontiguousarray(pairs[order])


def library(cache=None):
    lib = ct.CDLL(str((cache if cache is not None else CACHE)/"select.so"))
    f = np.ctypeslib.ndpointer(np.float64,flags="C_CONTIGUOUS")
    i = ct.c_int
    lib.select_lod.argtypes=[i,f,f,f,f,f,f,i,i,np.ctypeslib.ndpointer(np.int8,flags="C_CONTIGUOUS"),f]
    return lib


def probes(scene, folder, evaluation=True):
    if scene=="D1" or scene=="full":
        with np.load(OUT/"ref/build.npz") as f:
            build = f["xyz"]
        with np.load(OUT/"qem/build_error.npz") as f:
            ids = f["blocks"][:,0]
        if scene=="D1" and evaluation:
            pts = []
            for name in ("eval","wide"):
                with np.load(OUT/"ref"/(name+".npz")) as f:
                    pts.append(f["xyz"])
            return build,ids,np.concatenate(pts)
        return build,ids,None
    if scene.startswith("step"):
        with np.load(folder/"probes.npz") as f:
            return f["build"],f["ids"],f["eval"]
    return np.empty((0,2,3)),np.empty(0,dtype=int),None


def states(scene, seed):
    directory = FOLDER if scene in ("D1","full") else CACHE/scene/"trajectories"
    path = directory/f"{seed}.npz"
    sha = digest(path)
    require(sha==json.loads((directory/"manifest.json").read_text())[str(seed)]["sha256"],"Trajectory changed")
    with np.load(path) as f:
        return sha, f["matrices"], f["planes"]


class Gather:
    def __init__(self,ctx,tex,points):
        self.kernel=ctx.compute_shader(GATHER)
        tex.bind_to_image(0,read=True,write=False)
        self.n=len(points)
        self.input=ctx.buffer(np.column_stack((points.reshape(-1,3),np.ones(2*self.n))))
        self.input.bind_to_storage_buffer(1)
        self.output=ctx.buffer(reserve=4*self.n)
        self.output.bind_to_storage_buffer(2)
        self.kernel["count"]=self.n

    def read(self,ctx,m,p):
        self.kernel["view"].write(m.T.tobytes())
        self.kernel["plane"].write(p.tobytes())
        self.kernel.run((self.n+127)//128)
        ctx.memory_barrier()
        return np.frombuffer(self.output.read(),dtype="u4").astype("u1")


class MeshRenderer:
    """Same selector, shader, indirect draws and GPU fence for E3 and E4."""

    def __init__(self, ctx, scene, mode, *, evaluation=True):
        folder = CACHE / scene
        desc = json.loads((folder/"scene.json").read_text())
        kind = hierarchy(scene, mode)
        program=ctx.program(vertex_shader=pilot.VERTEX,
                            fragment_shader=pilot.FRAGMENT.replace("palette[layer-1]","palette[(layer-1)%4]"))
        tex=ctx.texture((W,H),4,dtype="f4")
        fbo=ctx.framebuffer([tex,ctx.texture((W,H),4)],ctx.depth_texture((W,H)))
        fbo.use()
        ctx.enable(gl.DEPTH_TEST)
        build,ids,points=probes(scene,folder,evaluation)
        arrays=load_arrays(folder,desc,kind,build,ids)
        n=len(arrays[0])
        draws=[]
        self.geometry_buffers=[]
        idx=0
        for name in desc["names"]:
            d=folder/name
            nv=np.load(d/"vertices.npy",mmap_mode="r")
            faces=np.load(d/(kind_for(d,kind)+"-faces.npy"),mmap_mode="r")
            vertex, index = ctx.buffer(nv), ctx.buffer(faces)
            self.geometry_buffers.extend((vertex,index))
            vao=ctx.vertex_array(program,[(vertex,"3f","position")],index)
            count=len(np.load(d/"meta.npy"))
            draws.append((vao,ctx.buffer(reserve=count*20),slice(idx,idx+count)))
            idx+=count
        lib=library()
        ctx.finish()
        result=np.empty(5)
        cmd=np.zeros((n,5),dtype="u4")
        cmd[:,1]=1
        table=arrays[1]
        row=np.arange(n)
        self.ctx, self.fbo, self.tex, self.points = ctx, fbo, tex, points
        self.n, self.mode, self.result, self.cmd = n, mode, result, cmd
        self.arrays, self.draws, self.program = arrays, draws, program
        self.lib, self.table, self.row = lib, table, row

    def draw(self, m, p, divisor, pick):
        ctx, fbo, mode = self.ctx, self.fbo, self.mode
        n, result, cmd = self.n, self.result, self.cmd
        arrays, draws, program = self.arrays, self.draws, self.program
        lib, table, row = self.lib, self.table, self.row
        start=time.perf_counter_ns()
        rc=lib.select_lod(n,*arrays,m,p,MODES[mode],divisor,pick,result)
        if rc==1:
            pick.fill(-1)
        elif rc:
            raise RuntimeError(f"selection failed {rc}")
        end_select=time.perf_counter_ns()
        program["matrix"].write(m.T.astype("f4").tobytes())
        program["clip_plane"].value=tuple(p)
        fbo.clear()
        chosen=table[row,pick]
        cmd[:,0]=np.where(pick<0,0,3*chosen[:,1])
        cmd[:,2]=3*chosen[:,0]
        for layer,(vao,indirect,sl) in enumerate(draws,1):
            program["layer"].value=layer
            indirect.write(cmd[sl])
            vao.render_indirect(indirect,count=sl.stop-sl.start)
        ctx.finish()
        end=time.perf_counter_ns()
        return rc, (end_select-start)/1e6, (end-start)/1e6


def replay(scene, seed, mode, divisor, dest, check=False):
    started=time.perf_counter()
    folder=CACHE/scene
    desc=json.loads((folder/"scene.json").read_text())
    sha, matrices, planes=states(scene,seed)
    if check:
        matrices,planes=matrices[::100],planes[::100]
    out=dict(seed=seed, scene=scene, mode=mode, divisor=divisor, sha256=sha, resolution=[W,H],
             pid=os.getpid(),start=time.strftime("%F %T %z"),inputs=desc["inputs"])
    ctx,out["gpu"]=create()
    mesh = MeshRenderer(ctx, scene, mode)
    fbo, points, n = mesh.fbo, mesh.points, mesh.n
    gather=Gather(ctx,mesh.tex,points) if points is not None else None
    out["load_s"]=time.perf_counter()-started
    out["telemetry"]=[]
    (dest/"gpu.txt").write_text(smi()+"\n")
    require(has_pid((dest/"gpu.txt").read_text(),os.getpid()),"Wrong GPU")
    levels=np.empty((len(matrices),n),dtype=np.int8)
    masks=[]
    records=[]
    result, cmd = mesh.result, mesh.cmd
    for i,(m,p) in enumerate(zip(matrices,planes,strict=True)):
        if i%300==0:
            idle_check()
            out["telemetry"].append(snapshot())
        pick=levels[i]
        rc, select_ms, elapsed_ms = mesh.draw(m, p, divisor, pick)
        if i==0:
            out["first_frame_s"]=time.perf_counter()-started
        budget,total,threshold,sse,ref=result
        require(int(cmd[:,0].sum())==3*total and total<=budget,"Budget mismatch")
        if gather:
            flags=gather.read(ctx,m,p)
            masks.append(flags)
            if check or (i==0 and mode=="REF"):
                pilot.W,pilot.H=W,H
                img=np.frombuffer(fbo.read(attachment=0,components=4,dtype="f4"),np.float32).reshape(H,W,4)
                comparison=pilot.visible(points,m,p,img)
                require(np.array_equal(flags==7,comparison), "Visibility check failed")
        if i in (0,len(matrices)//2,len(matrices)-1) and seed==SEEDS[0] and divisor in (1,4):
            rgb=fbo.read(attachment=1,components=3,alignment=1)
            Image.frombytes("RGB",(W,H),rgb).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(dest/f"{i}.png")
        records.append((i,int(ref),int(budget),int(total),threshold,sse,
                        select_ms,elapsed_ms,rc))
    idle_check()
    out["telemetry"].append(snapshot())
    ctx.release()
    out.update(end=time.strftime("%F %T %z"),rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               max_used_mib=max(int(r["memory.used"]) for r in out["telemetry"]),
               frames=len(records),infeasible=sum(r[-1] for r in records))
    with (dest/"frames.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow("frame ref budget triangles threshold sse_px select_ms ms infeasible".split())
        w.writerows(records)
    np.save(dest/"levels",levels)
    if masks:
        flags=np.asarray(masks)
        np.save(dest/"visible",np.packbits(flags==7,axis=1))
        if mode=="REF":
            np.save(dest/"frustum",np.packbits(flags>=1,axis=1))
            np.save(dest/"kept",np.packbits(flags>=3,axis=1))
    (dest/"run.tmp").write_text(json.dumps(out,indent=2)+"\n")
    (dest/"run.tmp").replace(dest/"run.json")
    print(scene,seed,mode,divisor,len(records),round(time.perf_counter()-started,2),flush=True)


if __name__=="__main__":
    scene,seed,mode,div,dest=sys.argv[1:]
    dest=Path(dest)
    dest.mkdir(parents=True,exist_ok=True)
    replay(scene,int(seed),mode,int(div),dest,int(seed)==3001)
