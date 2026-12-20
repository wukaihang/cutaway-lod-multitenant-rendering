"""Reconstruct the proxy and plot an identical local window for two saved LODs."""
import csv
import json
import numpy as np
from .plots import grid, save, plt, TEAL, ORANGE, INK
from .pilot import project
from .replay import load_arrays,probes,states
from .statistics import RESULTS, SEEDS
from .pack import CACHE
from .gdb import OUT
from .prepare import require

trajectory=RESULTS/"D1"/str(SEEDS[0])
frame=450


def plot_selection(m,p):
    d=CACHE/"D1"
    desc=json.loads((d/"scene.json").read_text())
    points,ids,_=probes("D1",d)
    meta,table,samples,pairs=load_arrays(d,desc,"fch",points,ids)
    pick=np.load(trajectory/"FCH_CAFE-4/levels.npy")[frame]
    active=pick>=0
    a,b=np.zeros(len(meta)),np.zeros(len(meta))
    for k in np.flatnonzero(active):
        start,end,u,v=meta[k,6:].astype(int)
        if end>start:
            a[k]=project(samples[start:end],m,p)[1].mean()
        if v>u:
            b[k]=project(pairs[u:v],m,p)[1].all(axis=1).mean()
    q=np.maximum(np.nan_to_num(table[:,:,2],posinf=0)*a[:,None],table[:,:,3]*b[:,None])
    q=q[active]
    cost=table[active,:,1]
    eps=np.unique(q[cost>0])
    minima=np.array([np.where((cost>0)&(q<=e),cost,np.inf).min(1).sum() for e in eps])
    budget=int(cost[:,0].sum())//4
    k=np.flatnonzero(minima<=budget)[0]
    row=list(csv.DictReader((trajectory/"FCH_CAFE-4/metrics.csv").open()))[frame]
    require(abs(eps[k]-float(row["threshold"]))<1e-10 and minima[k]==int(row["triangles"]),"Threshold check")
    fig,(left,right)=grid()
    values=np.vstack([np.histogram(a[pick==i],bins=np.linspace(0,1,11))[0] for i in range(5)])
    bottom=np.zeros(10)
    for i,c in enumerate(["#163754","#286783","#438f9a","#89bfa8","#e2bf86"]):
        left.bar(.05+np.arange(10)/10,values[i],width=.09,bottom=bottom,color=c,label=f"L{i}")
        bottom+=values[i]
    left.set_xlim(0,1)
    left.set_xlabel("表面采样点保留比例")
    left.set_ylabel("块数")
    left.set_ylim(top=bottom.max()*1.22)
    left.legend(ncol=5,fontsize=8,loc="upper center",columnspacing=1.2)
    left.set_title("a   暴露近似与所选快照",loc="left")
    right.step(eps,minima/1e6,where="post",c=TEAL,lw=2)
    right.axhline(budget/1e6,ls="--",color=ORANGE,label="帧预算")
    right.scatter(eps[k],minima[k]/1e6,color=INK,zorder=3)
    right.annotate(f"首个可行阈值 {eps[k]:.4f} m",(eps[k],minima[k]/1e6),
                   xytext=(.48,.78),textcoords="axes fraction",arrowprops=dict(arrowstyle="->",color=INK))
    right.set_xlim(0,eps[k]*2.1)
    right.set_ylim(bottom=0)
    right.set_ylabel("最低提交量（百万三角形）")
    right.set_xlabel("局部最大误差阈值（m）")
    right.legend(loc="lower left",fontsize=9)
    right.set_title("b   预算可行性随阈值的变化",loc="left")
    save(fig,"decision")


def zoom(m):
    with np.load(OUT/"ref/eval.npz") as f:
        pts=f["xyz"]
    mask=np.unpackbits(np.load(trajectory/"REF-1/visible.npy")[frame],count=len(pts)).astype(bool)
    centers=pts.mean(axis=1)
    clip=centers@m[:,:3].T+m[:,3]
    xy=(clip[:,:2]/clip[:,3,None]+1)*[960,540]
    xy[:,1]=1079-xy[:,1]
    # Choose the densest 480 x 270 reference window, before inspecting any errors.
    hist,_,_=np.histogram2d(xy[mask,0],xy[mask,1],bins=[4,4],range=[[0,1920],[0,1080]])
    i,j=np.unravel_index(hist.argmax(),hist.shape)
    fig,axes=plt.subplots(1,2,figsize=(11,3.8),layout="constrained")
    for ax,kind,mode,label in zip(axes,("qem","fch"),("B32","FLAT"),("a   B32","b   FLAT")):
        d=trajectory/(mode+"-4")
        pick=np.load(d/"levels.npy")[frame]
        with np.load(OUT/kind/"eval_error.npz") as f:
            block,err=f["blocks"][mask],f["error"][mask]
        rows=np.arange(len(block))
        delta=abs(err[rows,0,pick[block[:,0]]]-err[rows,1,pick[block[:,1]]])
        ax.imshow(plt.imread(d/f"{frame}.png"))
        dots=ax.scatter(*xy[mask].T,c=delta,s=13,edgecolors="#122e3c",linewidths=.35,
                        cmap="magma",vmin=0,vmax=.15)
        ax.set_xlim(i*480,(i+1)*480)
        ax.set_ylim((j+1)*270,j*270)
        ax.set_title(label,loc="left")
        ax.set_xlabel("横向像素")
        ax.set_ylabel("纵向像素")
    fig.colorbar(dots,ax=axes,extend="max",shrink=.79,label="高差绝对误差（m）")
    save(fig,"zoom")


if __name__=="__main__":
    _,matrices,planes=states("D1",SEEDS[0])
    plot_selection(matrices[frame],planes[frame])
    zoom(matrices[frame])
