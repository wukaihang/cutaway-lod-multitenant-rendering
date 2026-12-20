"""Exploratory quality-only replay. Project REF probes on GPU, solve all levels offline."""
import json
import os
import time
import numpy as np
import moderngl as gl
from . import pilot
from .device import has_pid, create, snapshot, idle_check, smi
from .replay import (W,H,MODES,library,hierarchy,probes,load_arrays,GATHER,digest)
from .prepare import require
from .metrics import csv_write,geometry,surface,percentile
from .review_data import CONFIG, PLAN, STORE, TABLES, CACHE, OUT

# Store layer ID in the fourth component, set the homogeneous coordinate back
# to one for projection. Pair endpoints on Trenton are tested independently.
SHADER = GATHER.replace("dvec4 q=view*p;", "double layer=p.w; p.w=1.; dvec4 q=view*p;").replace(
    "frag.x!=1", "frag.x!=layer").replace(
    "probe(points[2*i]) & probe(points[2*i+1])","probe(points[i])")


def visible_cpu(img, points, m, plane):
    clip,inside=pilot.project(points[:,:3],m,plane)
    ids=np.flatnonzero(inside)
    ndc=clip[ids,:3]/clip[ids,3,None]
    x,y=np.clip(((ndc[:,:2]+1)*[W/2,H/2]).astype(int),0,[W-1,H-1]).T
    pixel=img[y,x]
    visible=np.zeros(len(points),bool)
    visible[ids]=(pixel[:,0]==points[ids,3]) & (abs((ndc[:,2]+1)*.5-pixel[:,1]) <= pixel[:,2]*.5+2e-6)
    return visible


def masks(scene,ctx,folder,desc,points):
    d=STORE/scene
    manifest=json.loads((d/"manifest.json").read_text())
    prog=ctx.program(vertex_shader=pilot.VERTEX,fragment_shader=pilot.FRAGMENT)
    tex=ctx.texture((W,H),4,dtype="f4")
    fbo=ctx.framebuffer([tex,ctx.texture((W,H),4)],ctx.depth_texture((W,H)))
    fbo.use()
    ctx.enable(gl.DEPTH_TEST)
    draws=[]
    for name in desc["names"]:
        layer=folder/name
        verts=np.load(layer/"vertices.npy",mmap_mode="r")
        faces=np.load(layer/"qem-faces.npy",mmap_mode="r")
        nref=int(np.load(layer/"qem-levels.npy")[:,0,1].sum())
        draws.append(ctx.vertex_array(prog,[(ctx.buffer(verts),"3f","position")],ctx.buffer(faces[:nref])))
    kernel=ctx.compute_shader(SHADER)
    tex.bind_to_image(0,read=True,write=False)
    buf=ctx.buffer(points)
    buf.bind_to_storage_buffer(1)
    result=ctx.buffer(reserve=4*len(points))
    result.bind_to_storage_buffer(2)
    kernel["count"]=len(points)
    require(has_pid(smi(), os.getpid()),"Selected GPU process missing")
    for seed in PLAN["seeds"]:
        path=d/f"{seed}.npz"
        require(digest(path)==manifest[str(seed)],"Trace drift")
        with np.load(path) as trace:
            frames=np.arange(PLAN["frame_start"],900,PLAN["frame_stride"])
            matrices=trace["matrices"][frames]
            planes=trace["planes"][frames]
        idle_check()
        packed=[]
        for i,(m,p) in enumerate(zip(matrices,planes,strict=True)):
            prog["matrix"].write(m.T.astype("f4").tobytes())
            prog["clip_plane"].value=tuple(p)
            fbo.clear()
            for j,vao in enumerate(draws,1):
                prog["layer"].value=j
                vao.render()
            ctx.finish()
            kernel["view"].write(m.T.tobytes())
            kernel["plane"].write(p.tobytes())
            kernel.run((len(points)+127)//128)
            ctx.memory_barrier()
            visible=np.frombuffer(result.read(),dtype="u4")==7
            if i in (0,30,60):
                img=np.frombuffer(fbo.read(attachment=0,components=4,dtype="f4"),np.float32).reshape(H,W,4)
                require(np.array_equal(visible,visible_cpu(img,points,m,p)),(scene,seed,i,"depth"))
            packed.append(np.packbits(visible))
        np.savez(d/f"visibility-{seed}.npz",frames=frames,visible=packed,sha=manifest[str(seed)])
        print(scene,seed,"REF",flush=True)
    idle_check()


def collect():
    ctx,device=create()
    record=dict(device=device,config=digest(CONFIG),source=digest(CONFIG.parents[2]/"src/e3/review.py"),
                start=time.strftime("%F %T %z"),telemetry=[])
    for scene in PLAN["scenes"]:
        folder=CACHE/scene
        desc=json.loads((folder/"scene.json").read_text())
        with np.load(STORE/scene/"probes.npz") as f:
            points=np.column_stack((f["xyz"],f["layer"]))
        if scene=="D1":
            with np.load(OUT/"ref/eval.npz") as f:
                pts=f["xyz"].reshape(-1,3)
                points=np.vstack((points,np.column_stack((pts,np.ones(len(pts))))))
        masks(scene,ctx,folder,desc,points)
        record["telemetry"].append(snapshot())
    ctx.release()
    record["end"]=time.strftime("%F %T %z")
    (STORE/"gpu.json").write_text(json.dumps(record,indent=2)+"\n")


def ratio(points,m,p,start,end):
    valid=pilot.project(points,m,p)[1]
    if valid.ndim==2:
        valid=valid.all(1)
    cum=np.r_[0,np.cumsum(valid,dtype=int)]
    return (cum[end]-cum[start])/np.maximum(1,end-start)


def floored(args,m,p,div):
    """Reuse the frozen solver on a private weighted table. No timing claims."""
    meta,table,points,pairs=args
    left,right,first,last=meta[:,6:].astype(int).T
    a=ratio(points,m,p,left,right)
    b=ratio(pairs,m,p,first,last)
    adjusted=table.copy()
    adjusted[:,:,2]*=np.maximum(a,1/div)[:,None]
    adjusted[:,:,3]*=b[:,None]
    return meta,adjusted,points,pairs


def solve(lib,mode,args,matrices,planes):
    n=len(args[0])
    picks=np.full((len(matrices),n),-1,dtype="i1")
    ledger=np.empty((len(matrices),5))
    div=PLAN["divisor"]
    for i,(m,p) in enumerate(zip(matrices,planes,strict=True)):
        if mode=="FLOOR":
            inputs=floored(args,m,p,div)
            code=MODES["FLAT"]
        else:
            inputs=args
            code=MODES[mode]
        status=lib.select_lod(n,*inputs,m,p,code,div,picks[i],ledger[i])
        require(status==0,(mode,i,status))
    cost=args[1][:,:,1]
    triangles=np.where(picks<0,0,cost[np.arange(n),picks]).sum(axis=1)
    budget=((picks>=0)*cost[:,0]).sum(axis=1)//div
    require(np.array_equal(ledger[:,0],budget) and np.array_equal(ledger[:,1],triangles)
            and (triangles<=budget).all(),"Budget")
    if mode=="FLOOR":
        unweighted=np.where(picks<0,0,args[1][np.arange(n),picks,2]).max(axis=1)
        require((unweighted<=div*ledger[:,2]+1e-10).all(),"Floor violated")
    return picks,triangles,budget


def evaluate_scene(scene):
    d=STORE/scene
    folder=CACHE/scene
    desc=json.loads((folder/"scene.json").read_text())
    build,ids,_=probes(scene,folder)
    kinds=sorted({hierarchy(scene,m) for m in PLAN["methods"]})
    arrays={k:load_arrays(folder,desc,k,build,ids) for k in kinds}
    with np.load(d/"probes.npz") as f:
        block=f["block"]
        layer=f["layer"]
        errors={k:f[k] for k in kinds}
    lib=library()
    rows=[]
    for seed in PLAN["seeds"]:
        with np.load(d/f"visibility-{seed}.npz") as f:
            frames=f["frames"]
            visible=np.unpackbits(f["visible"],axis=1).astype(bool)
            require(str(f["sha"])==digest(d/f"{seed}.npz"),"Wrong visibility")
        with np.load(d/f"{seed}.npz") as trace:
            matrices,planes=trace["matrices"][frames],trace["planes"][frames]
        frame,idx=np.nonzero(visible[:,:len(block)])
        if scene=="D1":
            n=len(np.load(OUT/"ref/eval.npz")["xyz"])
            pf,pi=np.nonzero(visible[:,len(block):len(block)+2*n].reshape(len(frames),n,2).all(2))
        baseline=None
        all_picks={}
        for mode in PLAN["methods"]:
            kind=hierarchy(scene,mode)
            pick,tri,budget=solve(lib,mode,arrays[kind],matrices,planes)
            if baseline is None:
                baseline=pick>=0
            require(np.array_equal(baseline,pick>=0),"Different active blocks")
            all_picks[mode]=pick
            levels=pick[frame,block[idx]]
            require((levels>=0).all(),"Visible point in discarded block")
            residual=errors[kind][idx,levels]
            require(np.isfinite(residual).all(),"Invalid surface lookup")
            whole=surface(pick,*geometry(scene,kind)[1:])
            row=dict(scene=scene,seed=seed,method=mode,frames=len(frames),budget=int(budget.sum()),
                     triangles=int(tri.sum()),surface_n=len(idx),surface_unique=len(np.unique(idx)),
                     visible_surface_p95_m=percentile(residual),
                     visible_surface_rms_m=float(np.sqrt(np.mean(residual**2))) if len(idx) else None,
                     whole_block_rms_m=whole["rms_m"],whole_block_p95_m=whole["surface_p95_m"],
                     pair_n=None,pair_unique=None,pair_p95_m=None)
            if scene=="D1":
                with np.load(OUT/kind/"eval_error.npz") as f:
                    blocks,e=f["blocks"][pi],f["error"]
                chosen=pick[pf[:,None],blocks]
                require((chosen>=0).all(),"Missing pair")
                diff=abs(e[pi,0,chosen[:,0]]-e[pi,1,chosen[:,1]])
                require(np.isfinite(diff).all(),"Invalid pair lookup")
                row.update(pair_n=len(pi),pair_unique=len(np.unique(pi)),pair_p95_m=percentile(diff))
            for j in range(1,5):
                row[f"layer{j}_n"]=int((layer[idx]==j).sum())
            rows.append(row)
        np.savez(d/f"picks-{seed}.npz",frames=frames,**all_picks)
        print(scene,seed,"levels",flush=True)
    geometry.cache_clear()
    return rows


if __name__=="__main__":
    import sys
    if sys.argv[1]=="collect":
        collect()
    elif sys.argv[1]=="evaluate":
        rows=[]
        for s in PLAN["scenes"]:
            rows+=evaluate_scene(s)
        csv_write(TABLES/"review.csv",rows)
    else:
        raise SystemExit("use collect or evaluate")
