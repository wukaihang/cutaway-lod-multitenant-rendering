"""Full-resolution reference geometry for the geological plates, separate from timed shaders."""
import json
import moderngl as gl
import numpy as np
from PIL import Image

from . import pilot
from .device import create, idle_check
from .gdb import OUT
from .metrics import csv_write
from .prepare import ORIGIN, require
from .replay import states
from .review_data import STORE, CACHE, TABLES
from .trajectories import FOLDER

LAYERS = ["Trenton", "Black River", "Saint Peter", "Prairie du Chien"]
BASINS = ["Michigan", "Powder River", "Williston"]
PLATES = STORE/"plates"
SCENES = ("D1","D2","D3")
from .design import SEEDS
CONTOURS = [250,100]
VE = 30
CUTS = (600,750,899)
WIDTH,HEIGHT = 2048,1536

VERT = """
#version 430
uniform vec3 center;
uniform mat3 projection;
in vec3 position;
out vec3 local;
void main(){
    local=position-center;
    gl_Position=vec4(projection*local,1);
}
"""
FRAG = """
#version 430
in vec3 local;
uniform vec3 center;
uniform vec2 radius;
uniform int layer;
uniform float interval;
uniform float stretch;
uniform float tone_range;
out vec4 color;
void main(){
    vec3 surface=local*vec3(1.,1.,stretch);
    vec3 n=normalize(cross(dFdx(surface),dFdy(surface)));
    if(n.z<0.) n=-n;
    float z=(local.z+center.z)/interval;
    float contour=abs(fract(z+0.5)-0.5) / max(0.00001,fwidth(z));
    float border=min(min(radius.x-abs(local.x),radius.y-local.y),local.y);
    float edge=border / max(0.001,fwidth(border));
    if(border<0.) discard;
    vec3 palette[4]=vec3[4](vec3(.22,.62,.62),vec3(.93,.68,.26),
                            vec3(.82,.36,.19),vec3(.40,.43,.70));
    float direct=max(0.,dot(n,normalize(vec3(-.72,.38,.54))));
    float sky=.5+.5*n.z;
    vec3 base=palette[layer];
    float high=smoothstep(-tone_range,tone_range,local.z);
    if(layer==0) base=mix(vec3(.045,.28,.39),vec3(.66,.88,.72),high);
    vec3 lit=base*(.38+.28*sky+.56*direct);
    lit*=mix(.60,1.,smoothstep(.2,1.3,contour));
    lit=mix(palette[layer]*.63,lit,smoothstep(.35,2.4,edge));
    color=vec4(lit,1);
}
"""


def names(scene):
    return json.loads((CACHE/scene/"scene.json").read_text())["names"]


def raster(scene, name):
    root=OUT if scene=="D1" else OUT.parent/"expanded"/scene
    with np.load(root/"ref"/(name+".npz")) as f:
        grid=f["index"]
        z=f["xyz"][:,2][grid]
        z[grid<0]=np.nan
        return z,f["transform"]


def origin(tr):
    return tr[[0,3]]+.5*tr[[1,5]]-ORIGIN


def centers():
    z,tr=raster("D1",names("D1")[0])
    rows=[]
    for seed in SEEDS:
        with np.load(FOLDER/f"{seed}.npz") as f:
            target=f["target"]
        c,r=np.rint((target[:2]-origin(tr))/tr[[1,5]]).astype(int)
        area=z[r-128:r+129,c-128:c+129]
        require(area.shape==(257,257) and np.isfinite(area).any(),"Missing window")
        q5,q95=np.nanpercentile(area,[5,95])
        rows.append(dict(seed=seed,x_m=float(target[0]),y_m=float(target[1]),z_m=float(target[2]),
                         grid_col=int(c),grid_row=int(r),p5_m=q5,p95_m=q95,relief_m=q95-q5))
    return sorted(rows,key=lambda a:(a["relief_m"],a["seed"]))


def chosen(rows):
    return [rows[0],rows[(len(rows)-1)//2],rows[-1]]


def placement(scene):
    z,tr=raster(scene,names(scene)[0])
    r,c=np.nonzero(np.isfinite(z))
    lower=origin(tr)+tr[[1,5]]*[c.min(),r.max()]
    upper=origin(tr)+tr[[1,5]]*[c.max(),r.min()]
    return np.r_[(lower+upper)/2,np.nanmedian(z)],(upper-lower)/2+125


def projection(azimuth,tilt,span,stretch):
    az,el=np.deg2rad([azimuth,tilt])
    view=np.array([[np.cos(az),np.sin(az),0.],
                   [-np.sin(az)*np.sin(el),np.cos(az)*np.sin(el),np.cos(el)],
                   [-np.sin(az)*np.cos(el),np.cos(az)*np.cos(el),-np.sin(el)]])
    return np.diag([1.,WIDTH/HEIGHT,.15]) @ view @ np.diag([1.,1.,stretch])/span


def render_oblique(ctx,fb,prog,draws,key,center,radius,local):
    span=1.72*max(radius)
    mat=projection(24,26,span,VE)
    prog["projection"].write(mat.T.astype("f4").tobytes())
    prog["center"].value=tuple(center)
    prog["radius"].value=tuple(radius)
    prog["stretch"].value=float(VE)
    prog["interval"].value=CONTOURS[int(local)]
    prog["tone_range"].value=510 if local else 2050
    fb.use()
    fb.clear(1.,1.,1.,0.)
    for j,vao in enumerate(draws):
        prog["layer"].value=j
        vao.render()
    rgba=np.frombuffer(fb.read(components=4,alignment=1),dtype=np.uint8).reshape(HEIGHT,WIDTH,4)[::-1]
    y,x=np.nonzero(rgba[...,3])
    require(x.min()>0 and x.max()<WIDTH-1 and y.min()>0 and y.max()<HEIGHT-1, f"Clipped {key}")
    Image.fromarray(rgba).save(PLATES/(key+".png"))
    return dict(center=center.tolist(),radius=np.array(radius).tolist(),ve=VE,azimuth=24,
                elevation=26,contour_m=CONTOURS[int(local)],projection=mat.tolist())


def render_cuts(ctx,scene,prog,draws):
    w,h=1920,1080
    _,matrices,planes=states(scene,SEEDS[0])
    fb=ctx.framebuffer([ctx.texture((w,h),4,dtype="f4"),ctx.texture((w,h),4)],ctx.depth_texture((w,h)))
    fb.use()
    with np.load(OUT/"ref/eval.npz") as f:
        pts=f["xyz"]
    ref=OUT.parent/f"formal/D1/{SEEDS[0]}/REF-1"
    masks=np.unpackbits(np.load(ref/"visible.npy"),axis=1,count=len(pts))
    pilot.W,pilot.H=w,h
    for i in CUTS:
        fb.clear()
        prog["matrix"].write(matrices[i].T.astype("f4").tobytes())
        prog["clip_plane"].value=tuple(planes[i])
        for j,vao in enumerate(draws,1):
            prog["layer"].value=j
            vao.render()
        frame=np.frombuffer(fb.read(attachment=0,components=4,dtype="f4"),np.float32).reshape(h,w,4)
        require(np.array_equal(pilot.visible(pts,matrices[i],planes[i],frame),masks[i]),"Mask drift")
        rgb=fb.read(attachment=1,components=3,alignment=1)
        Image.frombytes("RGB",(w,h),rgb).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(PLATES/f"cut-{i}.png")
        np.save(PLATES/f"layer-{i}",frame[::-1,:,0].astype("u1"))
    fb.release()


def render():
    PLATES.mkdir(exist_ok=True,parents=True)
    rows=centers()
    csv_write(TABLES/"relief.csv",rows)
    ctx,device=create()
    ctx.enable(gl.DEPTH_TEST)
    custom=ctx.program(vertex_shader=VERT,fragment_shader=FRAG)
    standard=ctx.program(vertex_shader=pilot.VERTEX,fragment_shader=pilot.FRAGMENT)
    fb=ctx.simple_framebuffer((WIDTH,HEIGHT),components=4)
    record=dict(device=device,views={})
    for scene in SCENES:
        idle_check()
        arrays=[]
        for name in names(scene):
            d=CACHE/scene/name
            xyz=np.load(d/"vertices.npy",mmap_mode="r")
            num=int(np.load(d/"qem-levels.npy")[:,0,1].sum())
            faces=np.load(d/"qem-faces.npy",mmap_mode="r")[:num]
            arrays.append((ctx.buffer(xyz),ctx.buffer(faces)))
        def setup(shader):
            return [ctx.vertex_array(shader,[(v,"3f","position")],t) for v,t in arrays]
        draws=setup(custom)
        center,radius=placement(scene)
        record["views"][scene]=render_oblique(ctx,fb,custom,draws,scene,center,radius,False)
        if scene=="D1":
            for row in chosen(rows):
                key=str(row["seed"])
                center=np.array([row[k] for k in ("x_m","y_m","z_m")])
                record["views"][key]=render_oblique(ctx,fb,custom,draws,key,center,[32000,32000],True)
            render_cuts(ctx,scene,standard,setup(standard))
        for v,t in arrays:
            v.release()
            t.release()
    ctx.release()
    (PLATES/"views.json").write_text(json.dumps(record,indent=2)+"\n")
    print(record["views"].keys())


if __name__=="__main__":
    render()
