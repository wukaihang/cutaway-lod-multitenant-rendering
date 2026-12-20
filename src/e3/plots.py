"""Static thesis figures drawn from saved frame ledgers and sampled residuals."""
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from .statistics import CORE, REPORT, RESULTS, SEEDS, aggregate, series, TAB, STEPS

FIG=REPORT/"figures"
FIG.mkdir(parents=True,exist_ok=True)
font=font_manager.FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
plt.rcParams.update({"font.family":font.get_name(),"font.size":10.2,"axes.spines.top":False,
    "axes.spines.right":False,"axes.edgecolor":"#9cacba","axes.labelcolor":"#293e50",
    "xtick.color":"#405161","ytick.color":"#405161","text.color":"#142f40",
    "axes.titleweight":"bold","axes.titlepad":10,"axes.titlesize":12,"legend.frameon":False,
    "axes.unicode_minus":False,"axes.axisbelow":True,"grid.color":"#dee5e9","grid.linewidth":.65})
INK="#15344d"
TEAL="#007d72"
ORANGE="#bc5026"
COLORS=["#777591","#3473af",ORANGE,TEAL]
LABELS=["B31","B32","B33","FCH + CAFE"]


def save(fig,name):
    fig.savefig(FIG/(name+".png"),dpi=185,bbox_inches="tight",pad_inches=.15)
    plt.close(fig)


def grid(n=2,width=11,height=3.75):
    fig,ax=plt.subplots(1,n,figsize=(width,height),layout="constrained")
    for a in ax:
        a.grid(axis="y")
    return fig,ax


def main_results():
    fig,axes=grid(2)
    for i,m in enumerate(CORE):
        records=[aggregate(series("D1",m,d)) for d in (8,4,2)]
        for a,k in zip(axes,("p95_m","p95_ms")):
            a.plot([r["triangles_frame"]/1e6 for r in records],[r[k] for r in records],
                   color=COLORS[i],marker="o^sD"[i],lw=2 if i==3 else 1.6,ms=5,label=LABELS[i])
    for a in axes:
        a.set_xlabel("每帧实际提交量（百万三角形）")
        a.set_xticks([.5,1,1.5,2,2.5,3,3.5,4])
    axes[0].set_title("a   可见配对点高差绝对误差",loc="left")
    axes[0].set_yscale("log")
    axes[0].set_yticks([.005,.01,.025,.05,.1,.25,.5],["0.005","0.01","0.025","0.05","0.1","0.25","0.5"])
    axes[0].set_ylabel("轨迹 P95 中位数（m，对数轴）")
    axes[0].legend(ncol=2,loc="upper right",fontsize=9)
    axes[1].set_title("b   提交至 GPU 同步完成的帧时",loc="left")
    axes[1].set_ylabel("轨迹 P95 中位数（ms）")
    axes[1].set_ylim(0,.82)
    axes[1].legend(ncol=2,loc="lower right",fontsize=9)
    save(fig,"budget")

    fig,(a,b)=grid()
    rows=list(csv.DictReader((TAB/"paired.csv").open()))
    y=np.arange(10)
    for r,j in zip(rows,y):
        a.plot([float(r["b33_m"]),float(r["fch_cafe_m"])],[j,j],color="#abbac2",lw=2,zorder=1)
    for key,c,label in (("b33_m",ORANGE,"B33"),("fch_cafe_m",TEAL,"FCH + CAFE")):
        a.scatter([float(r[key]) for r in rows],y,c=c,s=29,label=label,zorder=2)
    a.set_yticks(y,list(SEEDS))
    a.invert_yaxis()
    a.set_xlabel("每条轨迹的高差误差 P95（m）")
    a.set_title("a   主预算下的十对回放",loc="left")
    a.legend(loc="upper right",fontsize=9)
    for i,m in enumerate(CORE):
        curves=[]
        for seed in SEEDS:
            with np.load(RESULTS/"D1"/str(seed)/(m+"-4")/"distribution.npz") as f:
                curves.append(f["errors"])
        b.plot(np.arange(50,100),np.median(curves,axis=0)[50:100],lw=2,c=COLORS[i],label=LABELS[i])
    b.axvline(95,color="#647587",lw=1,ls="--")
    b.set_xlabel("轨迹内百分位")
    b.set_ylabel("高差绝对误差的轨迹间中位数（m）")
    b.set_title("b   可见观测的误差分布",loc="left")
    b.legend(fontsize=9)
    save(fig,"pairs")

    fig,(a,b)=grid()
    high=np.array([float(r["high_gain_m"]) for r in rows])
    low=np.array([float(r["low_gain_m"]) for r in rows])
    y=high-low
    a.bar(np.arange(10),y,color=[TEAL if e>0 else ORANGE for e in y],width=.68)
    a.axhline(0,color=INK,lw=.8)
    a.set_xticks(np.arange(10),list(SEEDS),rotation=45)
    a.set_ylabel("高暴露收益减低暴露收益（m）")
    a.set_title("a   暴露分组与原假设的方向",loc="left")
    for mode,c,label in (("B33",ORANGE,"B33"),("FCH_CAFE",TEAL,"FCH + CAFE")):
        t=np.genfromtxt(RESULTS/"D1"/"3103"/(mode+"-4")/"metrics.csv",delimiter=",",names=True)
        b.plot(t["frame"][740:],t["p95_m"][740:],label=label,c=c,lw=1.6)
    b.axvspan(791,899,color="#e1e9ed",zorder=-1)
    b.annotate("无可见对",xy=(841,.031),ha="center",color=INK)
    b.axvline(789,color=INK,ls=":",lw=1)
    b.text(784,.067,"789",ha="right")
    b.set_xlabel("种子 3103 的扫切帧（从 0 开始）")
    b.set_ylabel("单帧高差误差 P95（m）")
    b.set_title("b   低暴露失利与空掩膜",loc="left")
    b.set_xlim(740,899)
    b.legend(loc="upper right",fontsize=9)
    save(fig,"exposure")


if __name__=="__main__":
    main_results()
