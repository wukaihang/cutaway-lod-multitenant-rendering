"""E3-4 curved steps. Independent seam vertices, no triangles crossing a cut."""
import ctypes as ct
import json

import numpy as np

from .batch import SEEDS
from .build_lod import DIVISORS, boundary, native, partition_boundary
from .gdb import OUT
from .pack import CACHE
from .prepare import require
from .replay import digest
from .trajectories import view_projection

H=250.


def tile(points):
    return ((points[...,0]>=32000).astype(int)+2*(points[...,1]<=-32000))


def query(lib,xyz,faces,xy):
    q=np.ascontiguousarray(xy.reshape(-1,3))
    values=np.empty(len(q))
    if len(q):
        require(not lib.probe(xyz,faces,len(faces),q,len(q),values),"Missing step point")
    return values


def pairs(lib,xyz,seam,faces,half):
    # Right and left offsets on the same scan line. A second evaluation removes
    # the zero-step surface contrast from both offsets to isolate the injection.
    curve=xyz[seam[:,0]].reshape(-1,257,3)
    mid=(curve[:,1:]+curve[:,:-1])/2 if half else curve[:,1:-1]
    result=np.repeat(mid.reshape(-1,1,3),2,axis=1)
    result[:,:,0]+=[H,-H]
    block=tile(result)
    for k,f in enumerate(faces):
        take=block==k
        result[:,:,2][take]=query(lib,xyz,f,result[take])
    return result,block


def collapse(lib,xyz,f,k,locked,build,b33):
    ids,inv=np.unique(f.ravel(),return_inverse=True)
    faces=inv.reshape(-1,3).astype("i4")
    pos=xyz[ids].copy()
    edge=boundary(faces)
    fixed=np.isin(ids,locked).astype("u1")
    fixed[edge>>16]=fixed[edge&65535]=1
    part=partition_boundary(pos,faces) if b33 else np.zeros(len(ids),dtype="u1")
    targets=np.array([len(f)//d for d in DIVISORS],dtype="i4")
    counts=np.zeros(4,dtype="i4")
    out=np.empty((4,*faces.shape),dtype="i4")
    q=np.ascontiguousarray(build.reshape(-1,3))
    code=lib.simplify(len(pos),pos,fixed,len(f),faces,4,targets,out,counts,q,len(q),part,b33)
    require(code==0,f"Step simplification {code}")
    grid=pos.copy()
    grid[:,:2]=grid[:,:2]/H+[-128*(k%2),128*(1+k//2)]
    integer=grid[:,0]==np.rint(grid[:,0])
    require(fixed[~integer].all(),"Unlocked seam")
    x,y=grid[integer,:2].astype(int).T
    levels=[(f,np.zeros(len(pos)))]
    for mesh,cnt in zip(out,counts):
        if cnt==len(levels[-1][0]):
            continue
        mesh=mesh[:cnt]
        require(np.array_equal(boundary(mesh),edge) and np.isin(np.flatnonzero(fixed),mesh).all(),
                "Changed seam or patch boundary")
        h=np.full((129,129),np.nan)
        require(not lib.heights(grid,len(mesh),mesh,129,129,h),"Folded seam")
        e=np.zeros(len(pos))
        e[integer]=abs(h[y,x]-pos[integer,2])
        require(np.isfinite(e).all(),"Hole in step mesh")
        levels.append((ids[mesh],np.sort(e)))
    return levels


def hierarchy(lib,d,kind,xyz,faces,locked,build,bid,ev,eid):
    table=np.zeros((4,5,4))
    table[:,1:,2]=np.inf
    errors=np.full((len(ev),2,5),np.nan)
    offset=0
    buffers,groups=[],[]
    for k,f in enumerate(faces):
        within=build[(bid==k).all(axis=1)]
        b33=kind=="b33"
        levels=collapse(lib,xyz,f,k,locked,within[:0] if b33 else within,b33)
        for j,(mesh,e) in enumerate(levels):
            delta=query(lib,xyz,mesh,within).reshape(-1,2)-within[:,:,2]
            pe=abs(delta[:,0]-delta[:,1]).max(initial=0)
            table[k,j]=offset,len(mesh),e.max(),pe
            offset+=len(mesh)
            buffers.append(mesh)
            groups.append(e)
            take=eid==k
            errors[:,:,j][take]=query(lib,xyz,mesh,ev[take])-ev[:,:,2][take]
        groups.extend([np.empty(0)]*(5-len(levels)))
    require(abs(errors[:,:,0]).max()<1e-8,"Step REF")
    require(np.nanmax(abs(errors[eid[:,0]!=eid[:,1]]),initial=0)<1e-8,"Lost cross-block lock")
    errors[:,:,0]=0
    np.save(d/(kind+"-faces"),np.vstack(buffers))
    np.save(d/(kind+"-levels"),table)
    np.save(d/(kind+"-lengths"),np.array(list(map(len,groups))))
    np.save(d/(kind+"-errors"),np.concatenate(groups))
    np.savez(d.parent/(kind+"-eval.npz"),blocks=eid,error=errors)


def trajectories(folder,center):
    d=folder/"trajectories"
    d.mkdir(exist_ok=True)
    manifest={}
    for seed in SEEDS:
        rng=np.random.default_rng(seed)
        angle=rng.uniform(-np.pi,np.pi)
        distance=rng.uniform(37000,50000)
        matrix=view_projection(center,angle,distance)
        planes=[]
        for a in (0,np.pi/4,np.pi/2):
            normal=np.array([np.cos(a),np.sin(a),0])
            extent=32000*abs(normal).sum()
            for offset in np.linspace(-extent,extent,300):
                planes.append([*normal,-normal@center-offset])
        path=d/f"{seed}.npz"
        np.savez(path,matrices=np.repeat(matrix[None],900,axis=0),planes=planes,seed=seed,
                 time_s=np.arange(900)/30,target=center,distance=distance,angle=angle)
        manifest[seed]=dict(sha256=digest(path))
    (d/"manifest.json").write_text(json.dumps(manifest,indent=2))


def main():
    lib=native()
    f64=np.ctypeslib.ndpointer(np.float64,flags="C_CONTIGUOUS")
    i32=np.ctypeslib.ndpointer(np.int32,flags="C_CONTIGUOUS")
    lib.probe.argtypes=[f64,i32,ct.c_int,f64,ct.c_int,f64]
    for n in (1,4,8):
        for h in (0,5,20):
            name=f"step_{n}_{h}"
            source=OUT/"ref"/(name+".npz")
            with np.load(source) as f:
                xyz,tri,seam=f["xyz"],f["faces"],f["seam"]
            folder=CACHE/name
            d=folder/"patch"
            d.mkdir(parents=True,exist_ok=True)
            np.save(d/"vertices",xyz.astype("f4"))
            block=tile(xyz[tri].mean(axis=1))
            faces=[tri[block==k] for k in range(4)]
            build,bid=pairs(lib,xyz,seam,faces,True)
            ev,eid=pairs(lib,xyz,seam,faces,False)
            cross=bid[:,0]!=bid[:,1]
            # Lock every original cell containing a crossing build query.
            locked=set()
            for pt in build[cross].reshape(-1,3):
                lo=np.floor(pt[:2]/H)*H
                locked.update(np.flatnonzero(((xyz[:,:2]>=lo)&(xyz[:,:2]<=lo+H)).all(axis=1)))
            samples,meta=[],[]
            for f in faces:
                points=xyz[np.unique(f)]
                pick=points[(points[:,:2]%(8*H)==0).all(axis=1)]
                meta.append([*points.min(0),*points.max(0),len(pick),len(points)])
                samples.append(pick)
            np.save(d/"meta",np.array(meta))
            np.save(d/"samples",np.vstack(samples))
            np.savez(folder/"probes.npz",build=build,ids=bid[:,0],eval=ev)
            contrast=ev[:,0,2]-ev[:,1,2]
            if h==0:
                baseline=contrast
                center=np.array([32000.,-32000.,np.median(xyz[:,2])])
            require(abs(contrast-baseline-h).max()<1e-8,"Incorrect injected throw")
            for kind in ("qem","b33","fch"):
                hierarchy(lib,d,kind,xyz,faces,np.array(sorted(locked)),build,bid,ev,eid)
            trajectories(folder,center)
            desc=dict(names=["patch"],inputs={source.name:digest(source)},build=len(build),eval=len(ev),
                      crossing=int(cross.sum()),step=h,faults=n,offset_check=float(abs(contrast-baseline-h).max()))
            (folder/"scene.json").write_text(json.dumps(desc,indent=2))
            print(name,desc,flush=True)


if __name__=="__main__":
    main()
