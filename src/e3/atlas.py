"""Geological context, camera motion and layer-wise audit of chapter 3."""
import numpy as np
from .plots import plt, save, TEAL, INK, ORANGE, RESULTS
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.cm import ScalarMappable
from matplotlib.patches import Rectangle
from .gdb import OUT, sample
from .metrics import csv_write
from .pilot import project
from .prepare import ORIGIN, require
from .relief import (BASINS, SCENES, PLATES, LAYERS, CUTS, VE, SEEDS,
                     centers, chosen, names, origin, placement, raster)
from .replay import states
from .review_data import CACHE, TABLES
from .trajectories import FOLDER

PALETTE = ("#117575","#c68409","#c44522","#605da4")
SOFT = "#506678"
BLUE = "#3465a0"
ALPHABET = "ABC"


def oblique(ax,key,box=None):
    img = plt.imread(PLATES/(key+".png"))
    ax.imshow(img,interpolation="lanczos")
    if box is None:
        y,x = np.nonzero(img[...,3])
        box = (x.min()-10,x.max()+10,y.max()+12,y.min()-12)
    ax.axis(box)
    ax.set_axis_off()


def overview(rows):
    fig = plt.figure(figsize=(12,7.15))
    cmap = LinearSegmentedColormap.from_list("z",["#132952","#135581","#2a929e","#8dc9be",
                                                  "#f4edd2","#e4ae63","#c2643b","#853639"])
    norm = Normalize(-3200,2400)
    for i,scene in enumerate(SCENES):
        pos = .012+i*.33
        ax = fig.add_axes([pos,.351,.31,.52])
        z,tr = raster(scene,names(scene)[0])
        base = origin(tr)
        ctr,_ = placement(scene)
        x = (base[0]+tr[1]*np.arange(z.shape[1])-ctr[0])/1000
        y = (base[1]+tr[5]*np.arange(z.shape[0])-ctr[1])/1000
        ax.imshow(z,cmap=cmap,norm=norm,extent=[x[0]-.125,x[-1]+.125,y[-1]-.125,y[0]+.125],
                  origin="upper",interpolation="nearest")
        ax.contour(x[::3],y[::3],z[::3,::3],levels=np.arange(-3000,2401,250),colors=INK,
                   corner_mask=False,linewidths=.47,linestyles="solid",alpha=.56)
        ax.plot([-315,315],[0,0],lw=1,ls=(0,(5,3)),color=INK)
        ax.annotate("N",xy=(290,278),ha="center",fontsize=9,weight="bold")
        ax.arrow(290,200,0,60,width=1,head_width=13,head_length=23,
                 color=INK,length_includes_head=True)
        ax.plot([-308,-208],[-296,-296],color=INK,lw=2.2,solid_capstyle="butt")
        ax.text(-258,-279,"100 km",ha="center",fontsize=8)
        for seed in SEEDS:
            folder = FOLDER if i==0 else CACHE/scene/"trajectories"
            with np.load(folder/f"{seed}.npz") as f:
                u,v = (f["target"][:2]-ctr[:2])/1000
            ax.scatter(u,v,c=INK,s=17,edgecolors="white",linewidth=.9,zorder=3)
        if i==0:
            for r,letter,offset in zip(chosen(rows),ALPHABET,[(-9,21),(23,-3),(-17,-18)]):
                u,v = (np.array([r["x_m"],r["y_m"]])-ctr[:2])/1000
                ax.add_patch(Rectangle((u-32,v-32),64,64,fc="none",ec="white",lw=1.1))
                ax.annotate(letter,(u,v),xytext=offset,textcoords="offset points",va="center",ha="center",
                            color=INK,weight="bold",fontsize=9,bbox=dict(boxstyle="circle,pad=.2",fc="#ffdc82",ec="none"),
                            arrowprops=dict(arrowstyle="-",lw=1.1,color="#ffdc82"))
        ax.set(xlim=(-330,330),ylim=(-330,330),xticks=[],yticks=[],facecolor="#f2f6f7")
        ax.set_frame_on(True)
        for spine in ax.spines.values():
            spine.set_visible(False)
        header = "Trenton" if i==0 else "Belle Fourche Shale"
        ax.text(0,1.116,f"{scene}   {BASINS[i]}",transform=ax.transAxes,weight="bold",fontsize=14)
        ax.text(0,1.034,f"{header}   /   首层高程",color=SOFT,transform=ax.transAxes)
        oblique(fig.add_axes([pos,.032,.31,.282]),scene)
    bar = fig.colorbar(ScalarMappable(norm,cmap),cax=fig.add_axes([.02,1.024,.40,.017]),
                       orientation="horizontal",ticks=np.arange(-3200,2401,800))
    bar.outline.set_visible(False)
    bar.ax.tick_params(labelsize=8,length=2,pad=2)
    fig.text(.467,1.023,"高程（m）     等高距 250 m",fontsize=10)
    fig.text(.703,1.023,"●   轨迹中心      – –   三维剖切位置",fontsize=10)
    fig.text(.5,.003,f"北半部四层参考网格    /    垂向放大 {VE} 倍    /    各盆地独立取景",ha="center",color=SOFT)
    save(fig,"scene")


def profiles(rows):
    dist = np.arange(-32000,32001,125)
    pts = np.stack([np.column_stack((dist+r["x_m"],np.full(len(dist),r["y_m"]))) for r in rows])
    z = []
    for name in names("D1"):
        surface,tr = raster("D1",name)
        z.append(sample(surface,tr,pts.reshape(-1,2)+ORIGIN).reshape(pts.shape[:2]))
    values = np.stack(z,axis=2)
    records = []
    for r,line,xy in zip(rows,values,pts,strict=True):
        for d,(x,y),heights in zip(dist,xy+ORIGIN,line,strict=True):
            info = {name:(v if np.isfinite(v) else None) for name,v in zip(LAYERS,heights)}
            records.append(dict(seed=r["seed"],offset_m=d,easting_m=x,northing_m=y,**info))
    csv_write(TABLES/"sections.csv",records)
    return dist/1000,values


def sections(rows):
    selected = chosen(rows)
    x,profiles_z = profiles(selected)
    fig = plt.figure(figsize=(12,5.9))
    for j,(r,z,rank) in enumerate(zip(selected,profiles_z,(1,5,10))):
        left = .062+.328*j
        fig.text(left,.945,f'{ALPHABET[j]}    种子 {r["seed"]}     /     第 {rank} 位',fontsize=12,weight="bold")
        fig.text(left,.897,f'Trenton 窗口起伏   {r["relief_m"]:.0f} m',color=SOFT)
        oblique(fig.add_axes([left-.019,.50,.31,.384]),str(r["seed"]),(459,1830,1150,265))
        ax = fig.add_axes([left,.169,.261,.31])
        ax.grid(axis="y")
        ax.axvline(0,color="#879fab",lw=1,ls="--")
        for l,(label,c) in enumerate(zip(LAYERS,PALETTE)):
            ax.plot(x,z[:,l],label=label,c=c,lw=1.7)
        mid = np.round((np.nanmin(z)+np.nanmax(z))/200)*100
        require(np.nanmax(abs(z-mid))<500,"Profile outside axis")
        ax.set(xlim=(-32,32),xticks=[-32,-16,0,16,32],ylim=(mid-500,mid+500),
               yticks=np.arange(mid-400,mid+401,200))
        ax.set_xlabel("相对中心的东西向距离（km）")
        if j==0:
            ax.set_ylabel("高程（m）")
        ax.tick_params(labelsize=9)
    fig.legend(*ax.get_legend_handles_labels(),loc="lower center",ncol=4,fontsize=10)
    save(fig,"sections")


def sweep():
    folder = RESULTS/"D1/3101"
    fig = plt.figure(figsize=(12,5.3))
    with np.load(OUT/"ref/eval.npz") as f:
        centers_xy = f["xyz"].mean(axis=1)
    with np.load(FOLDER/"3101.npz") as f:
        matrices,planes,center = f["matrices"],f["planes"],f["target"]
    require(np.all(matrices[600:]==matrices[600]),"Camera moved")
    pixels = centers_xy@matrices[600,:,:3].T+matrices[600,:,3]
    xy = (pixels[:,:2]/pixels[:,3,None]+1)*[960,540]-.5
    xy[:,1] = 1079-xy[:,1]
    ref = np.load(folder/"REF-1/visible.npy")
    data = [np.genfromtxt(folder/m/"metrics.csv",names=True,delimiter=",")
            for m in ("B33-4","FCH_CAFE-4")]
    rows = []
    for j,i in enumerate(CUTS):
        mask = np.unpackbits(ref[i],count=len(xy)).astype(bool)
        require(mask.sum()==data[0]["visible"][i],"Different pair count")
        layer = np.load(PLATES/f"layer-{i}.npy")
        counts = np.bincount(layer.ravel(),minlength=5)
        offset = -np.dot(planes[i],np.r_[center,1])/1000
        top = 100*counts[1]/counts[1:].sum()
        left = .013+.332*j
        ax = fig.add_axes([left,.527,.316,.329])
        img = plt.imread(PLATES/f"cut-{i}.png")
        if (folder/f"REF-1/{i}.png").exists():
            require(np.array_equal(plt.imread(folder/f"REF-1/{i}.png"),img),"Different frame")
        ax.imshow(img)
        ax.scatter(*xy[mask].T,color="#ffe084",s=1.5,edgecolors="none")
        ax.set_axis_off()
        fig.text(left,.945,f"第 {i} 帧     /     剖切偏移 {offset:+.2f} km",weight="bold",fontsize=11.4)
        fig.text(left,.878,f"{mask.sum():,} 对可见      Trenton 占比 {top:.1f}%",color=SOFT)
        rows.append(dict(frame=i,offset_km=offset,visible_pairs=mask.sum(),top_pct=top,
                         **{f"layer_{j}_pixels":counts[j] for j in range(1,5)},
                         b33_m=data[0]["p95_m"][i],fch_cafe_m=data[1]["p95_m"][i]))
    csv_write(TABLES/"sweep.csv",rows)
    for j in range(2):
        ax = fig.add_axes([.075+j*.499,.115,.40,.344])
        for frame in CUTS:
            ax.axvline(frame,color="#9fb4c0",ls="--",lw=1)
        if j==0:
            curves = [(data[0]["visible"],BLUE,"可见评价对")]
            ax.set_ylabel("可见评价对数")
        else:
            curves = [(d["p95_m"],c,m) for d,c,m in zip(data,(ORANGE,TEAL),("B33","FCH + CAFE"))]
            ax.set_ylabel("高差误差 P95（m）")
        for v,c,m in curves:
            ax.plot(np.arange(600,900),v[600:],color=c,lw=1.7,label=m)
            ax.scatter(CUTS,v[list(CUTS)],color=c,ec="white",lw=.8,s=35,zorder=3)
        if j:
            ax.legend(loc="upper right",fontsize=9,ncol=2)
            ax.set_ylim(0,np.nanmax(curves[0][0][600:])*1.3)
        ax.set(xlim=(593,906),xticks=[600,650,700,750,800,850,899],xlabel="固定相机扫切帧")
        ax.grid(axis="y")
    save(fig,"sweep")


def locks():
    with np.load(OUT/"ref/build.npz") as f:
        xyz,cells,arc,parts = (f[n] for n in ("xyz","cells","arc","part"))
    _,matrices,planes = states("D1",3101)
    inside = project(xyz,matrices[750],planes[750])[1].all(1)
    cross = cells[:,0,1]//128 != cells[:,1,1]//128
    with np.load(FOLDER/"3101.npz") as f:
        distance = np.linalg.norm(xyz.mean(1)[:,:2]-f["target"][:2],axis=1)
    k = np.where(inside&cross,distance,np.inf).argmin()
    require(inside[k] and cross[k],"Missing example")
    _,tr = raster("D1",names("D1")[0])
    uv = (xyz[:,:,:2]-origin(tr))/[250,-250]
    center = uv[k].mean(0)
    idx = np.flatnonzero((parts==parts[k])&(abs(arc-arc[k])<=1250))
    x = (arc[idx]-arc[k])/1000
    require((np.diff(x)==.25).all(),"Sample gap")
    fig,(a,b) = plt.subplots(1,2,figsize=(11,4.0),layout="constrained")
    a.grid(axis="y")
    a.axvline(0,color="#7e98a7",ls="--",lw=1)
    for j,c,l in [(0,ORANGE,"正侧"),(1,TEAL,"负侧")]:
        a.plot(x,xyz[idx,j,2],c=c,lw=1.7,marker="o",ms=4,label=l)
        a.scatter(0,xyz[k,j,2],c=c,ec=INK,lw=1,s=55,zorder=4)
    a.annotate("",(0,xyz[k,0,2]),(0,xyz[k,1,2]),arrowprops=dict(arrowstyle="<->",color=INK))
    delta = xyz[k,0,2]-xyz[k,1,2]
    a.text(.055,xyz[k,:,2].mean(),f"Δ = {delta:.3f} m",va="center",weight="bold")
    a.set(xlabel="相对选中配对的弧长（km）",ylabel="Trenton 高程（m）")
    a.legend(ncol=2,loc="lower left",fontsize=9)
    a.set_title("a   同一部件两侧的参考高程",loc="left")
    locked = np.load(OUT/"ref/locked.npy")
    for r,c in cells[k]:
        require(((locked==[r,c]).all(1)).any(),"Expected a locked cell")
    for r,c in locked:
        if np.linalg.norm([c-center[0],r-center[1]])<7:
            b.add_patch(Rectangle((c,r),1,1,facecolor="#f9dab3",edgecolor="#d27a3c",alpha=.72))
    boundary = int(np.max(cells[k,:,1]//128)*128)
    b.axvline(boundary,color=BLUE,lw=2,label="分块边界")
    b.plot(*uv[idx].mean(axis=1).T,color=INK,ls="--",lw=1.1,label="配对中心连线")
    for i in idx:
        b.plot(*uv[i].T,color=INK,lw=1.8 if i==k else .75)
        b.scatter(*uv[i].T,s=54 if i==k else 15,c=[ORANGE,TEAL],
                  edgecolors=INK if i==k else "none",zorder=4)
    b.set(xlim=(center[0]-7.5,center[0]+7.5),ylim=(center[1]+5.8,center[1]-5.8),
          xlabel="列号（1 格为 250 m）",ylabel="行号")
    b.set_xticks(np.arange(boundary-8,boundary+8),minor=True)
    b.grid(True,which="both")
    b.set_aspect("equal")
    b.legend(fontsize=8,loc="lower left")
    b.set_title("b   同一组样本与锁定单元（橙底）",loc="left")
    save(fig,"locks")


def review():
    layers,all_results = [np.genfromtxt(TABLES/f,delimiter=",",names=True,dtype=None,encoding="utf-8")
                          for f in ("review_layers.csv","review.csv")]
    fig = plt.figure(figsize=(12,6.1))
    for j,s in enumerate(SCENES):
        left = .076+j*.323
        fig.text(left,.945,f"{s}    {BASINS[j]}",weight="bold",fontsize=13)
        data = layers[layers["scene"]==s]
        ax = fig.add_axes([left,.527,.257,.316])
        ax.grid(axis="y")
        x = np.arange(4)
        for k,(m,c,marker) in enumerate(zip(("B32","FCH_CAFE","FLOOR"),(BLUE,TEAL,ORANGE),("s","o","^"))):
            values = [np.nanmedian(data["p95_m"][(data["layer"]==t)&(data["method"]==m)]) for t in (1,2,3,4)]
            ax.scatter(x+(k-1)*.19,values,color=c,marker=marker,s=40,ec="white",lw=.4,zorder=3,
                       label=("B32","FCH + CAFE","表面权重下限 0.25")[k])
        ax.set_xticks(x,("Trenton","Black\nRiver","Saint\nPeter","Prairie du\nChien") if j==0 else
                      ("Belle\nFourche","Inyan\nKara","Madison","Deadwood"),fontsize=8)
        ax.set(xlim=(-.48,3.48),ylim=(0,[.23,.68,.082][j]))
        ax.tick_params(axis="y",labelsize=9)
        if j==0:
            ax.set_ylabel("可见层面误差 P95（m）")
            fig.legend(*ax.get_legend_handles_labels(),loc="center",bbox_to_anchor=(.5,.891),ncol=3,fontsize=10)
        ax = fig.add_axes([left,.102,.257,.252])
        ax.grid(True)
        data = all_results[all_results["scene"]==s]
        base = np.sort(data[data["method"]=="FCH_CAFE"],order="seed")
        floor = np.sort(data[data["method"]=="FLOOR"],order="seed")
        require(np.array_equal(base["seed"],floor["seed"]) and len(base)==10,"Review pairing")
        dx = 100*(floor["whole_block_rms_m"]/base["whole_block_rms_m"]-1)
        dy = 100*(floor["visible_surface_p95_m"]/base["visible_surface_p95_m"]-1)
        ax.scatter(dx,dy,s=44,c=ORANGE,alpha=.72,ec="white",lw=.7,zorder=3)
        ax.set(xlim=(-100,0),xticks=[-100,-75,-50,-25,0],ylim=(-.5,10),yticks=[0,2,4,6,8,10])
        ax.set_xlabel("全块 RMS 变化（%）")
        ax.tick_params(labelsize=9)
        if j==0:
            ax.set_ylabel("可见 P95 变化（%）")
        ax.set_title(f"逐轨迹中位变化   {np.median(dx):+.1f}%  /  {np.median(dy):+.1f}%",loc="left",fontsize=9.6)
    save(fig,"review")


def local_maps(rows):
    from .spatial import FRAME, METHODS, in_window, observations, paired_error, tables
    with np.load(OUT/"ref/eval.npz") as f:
        points = f["xyz"][:,:,:2].mean(1)
    z,tr = raster("D1",names("D1")[0])
    err = dict(tables())
    fig = plt.figure(figsize=(10.7,9.75))
    cmap = LinearSegmentedColormap.from_list("paired",["#153f64","#208d9c","#e3aa3e","#ec6125","#9f0e2b"])
    for i,r in enumerate(chosen(rows)):
        seed = r["seed"]
        target,mask,picks = observations(seed,len(points))
        xy = points-target
        idx = np.flatnonzero(in_window(xy)&mask[FRAME].astype(bool))
        x = (origin(tr)[0]+tr[1]*np.arange(z.shape[1])-target[0])/1000
        y = (origin(tr)[1]+tr[5]*np.arange(z.shape[0])-target[1])/1000
        cols,rr = abs(x)<=33,abs(y)<=33
        area = z[rr][:,cols]
        y0 = .656-i*.296
        fig.text(.017,y0+.158,f"{ALPHABET[i]}   {seed}",fontsize=12,weight="bold")
        fig.text(.017,y0+.125,f"{len(idx):,} 对",color=SOFT)
        fig.text(.017,y0+.094,f'起伏 {r["relief_m"]:.0f} m',color=SOFT,fontsize=9)
        for j,m in enumerate(METHODS):
            left = .155+j*.28
            ax = fig.add_axes([left,y0,.225,.245])
            ax.set_facecolor("#f1f5f6")
            ax.contour(x[cols],y[rr],area,levels=np.arange(-3100,-1000,100),linewidths=.65,
                       linestyles="solid",colors="#c5d1d6")
            v = paired_error(*err[m],picks[m],FRAME,idx)
            # Put larger values last to keep sparse large errors legible at print resolution.
            order = np.argsort(v,kind="stable")
            dots = ax.scatter(*xy[idx[order]].T/1000,s=6,c=v[order],cmap=cmap,vmin=0,vmax=.1,edgecolors="none")
            ax.set(xlim=(-32,32),ylim=(-32,32),xticks=[-32,0,32],yticks=[-32,0,32],aspect="equal")
            if i==0:
                ax.set_title(("B32","B33","FCH + CAFE")[j],fontsize=13)
            ax.set_xticks([] if i<2 else [-32,32])
            if j:
                ax.set_yticks([])
            ax.tick_params(labelsize=8)
            ax.text(.5,-.05,f"P95   {np.percentile(v,95):.4f} m",transform=ax.transAxes,
                    ha="center",va="top",fontsize=9)
    fig.text(.017,.975,"第 450 帧    /    局部可见高差绝对误差（m）",weight="bold",fontsize=11.4)
    bar = fig.colorbar(dots,cax=fig.add_axes([.484,.977,.455,.014]),orientation="horizontal",extend="max")
    bar.ax.tick_params(labelsize=8,length=2,pad=2)
    bar.outline.set_visible(False)
    fig.text(.54,.012,"相对轨迹中心的平面距离（km）      /      上北下南，等高距 100 m",ha="center",color=SOFT)
    save(fig,"local")


if __name__=="__main__":
    locations = centers()
    overview(locations)
    sections(locations)
    sweep()
    locks()
    local_maps(locations)
    review()
