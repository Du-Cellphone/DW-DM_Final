"""将本次运行的表格绘制成供报告使用的独立 PNG。"""
import os
from code import InteractiveConsole
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(__file__).resolve().parent / ".cache" / "matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

INK = "#19384b"
TEAL = "#117b78"
GOLD = "#a85a22"
MUTED = "#617988"
PALETTE = ["#587584", "#3d8983", "#b57134", "#526ca1", "#797196", "#216566"]


def style():
    fonts = {entry.name for entry in font_manager.fontManager.ttflist}
    candidates = ["Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans CN", "SimHei", "PingFang SC"]
    plt.rcParams.update({"font.family": [f for f in candidates if f in fonts] + ["DejaVu Sans"],
                         "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
                         "axes.titlepad": 10, "axes.labelcolor": INK, "text.color": INK,
                         "axes.edgecolor": "#ccd5da", "xtick.color": MUTED, "ytick.color": INK,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.unicode_minus": False, "figure.facecolor": "white",
                         "savefig.facecolor": "white"})


def save(fig, folder, name):
    fig.savefig(folder / name, dpi=190, bbox_inches="tight", pad_inches=.12)
    plt.close(fig)


def pipeline(figdir, q, b, c):
    fig, ax = plt.subplots(figsize=(9.5, 2.5))
    ax.set(xlim=(0, 10), ylim=(0, 3))
    ax.axis("off")
    def box(x, y, width, title, sub, color):
        ax.add_patch(FancyBboxPatch((x,y),width,.73,boxstyle="round,pad=0.08,rounding_size=0.08",
                                    facecolor="#f4f8f8",edgecolor=color,linewidth=1.4))
        ax.text(x+width/2,y+.48,title,ha="center",va="center",weight="bold",fontsize=12,color=color)
        ax.text(x+width/2,y+.17,sub,ha="center",va="center",fontsize=9)
    def arrow(x1,y1,x2,y2):
        ax.annotate("",xy=(x2,y2),xytext=(x1,y1),arrowprops={"arrowstyle":"->","color":MUTED})
    box(.15,1.1,1.82,"交易明细",f'{q["raw_rows"]:,} 行',INK)
    box(2.55,1.1,1.83,"筛选商品",f'{q["clean_rows"]:,} 行',INK)
    box(5.15,1.98,1.7,"按发票组篮",f'{b["baskets"]:,} 张',TEAL)
    box(5.15,.24,1.7,"按客户汇总",f'训练期 {c["n_customers"]:,} 人',GOLD)
    box(7.6,1.98,2.05,"Apriori","同购规则与留出期验证",TEAL)
    box(7.6,.24,2.05,"RFM + K-Means","客户画像与后续复购",GOLD)
    for coords in [(2.04,1.47,2.46,1.47),(4.47,1.58,5.04,2.32),(4.47,1.34,5.04,.62),
                   (6.95,2.34,7.49,2.34),(6.95,.60,7.49,.60)]:
        arrow(*coords)
    save(fig,figdir,"pipeline.png")


def make_figures(out: Path, summary):
    style()
    folder = out / "figures"
    folder.mkdir(exist_ok=True)
    q, b, c = (summary[key] for key in ("quality","baskets","clusters"))
    pipeline(folder,q,b,c)
    flags = pd.read_csv(out/"quality_flags.csv").sort_values("share")
    fig, ax = plt.subplots(figsize=(8.4,2.65),layout="constrained")
    ax.barh(flags.flag,flags.share,color=[TEAL if val>.1 else "#8aa7b2" for val in flags.share])
    for i, v in enumerate(flags.share):
        ax.text(v+.003,i,f"{v:.2%}" if v>=.0001 else f"{v:.4%}",va="center",fontsize=9)
    ax.xaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    ax.set(xlim=(0,.30),xlabel="占原始明细比例（同一行可符合多项）")
    save(fig,folder,"quality.png")

    sensitivity = pd.read_csv(out/"association_sensitivity.csv")
    fig, (a1,a2) = plt.subplots(1,2,figsize=(9.3,2.8),layout="constrained")
    for i,(conf,sub) in enumerate(sensitivity.groupby("min_confidence",sort=True)):
        x=np.arange(len(sub))+(i-.5)*.36
        bars=a1.bar(x,sub.rules_after_lift_gt_1,width=.33,color=[TEAL,"#89acb0"][i],
                    label=f"置信度 ≥ {conf:.0%}")
        a1.bar_label(bars,padding=1,fontsize=9)
    a1.set_xticks(range(3), ["1%","2%","20%"])
    a1.set(xlabel="最低规则支持度",ylabel="有向规则数",title="参数对规则数量的影响")
    a1.set_ylim(0,max(sensitivity.rules_after_lift_gt_1)*1.34+1)
    a1.legend(frameon=False,fontsize=8)
    tea=b["tea_example"]
    bars=a2.bar(["所有发票","含绿色款的发票"],[tea["consequent_support"],tea["confidence"]],color=["#89acb0",TEAL],width=.55)
    a2.bar_label(bars,labels=[f'{v:.1%}' for v in [tea["consequent_support"],tea["confidence"]]],padding=3)
    a2.set(ylim=(0,1),title="玫瑰款茶杯碟出现率")
    a2.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    save(fig,folder,"rules.png")

    scores=pd.read_csv(out/"cluster_k.csv")
    profiles=pd.read_csv(out/"cluster_profiles.csv").sort_values("cluster")
    fig,(a1,a2)=plt.subplots(1,2,figsize=(9.3,2.75),layout="constrained")
    a1.plot(scores.k,scores.silhouette,marker="o",color=TEAL)
    choice=scores.loc[scores.k==c["selected_k"]].iloc[0]
    a1.scatter([choice.k],[choice.silhouette],s=85,color=GOLD,zorder=3)
    a1.set(xticks=scores.k,xlabel="候选簇数",ylabel="轮廓系数",title="分群的分离程度")
    bars=a2.barh(["群 "+str(i) for i in profiles.cluster],profiles.customers,color=PALETTE[:len(profiles)])
    a2.bar_label(bars,labels=[f'{n:,} 人 · {s:.1%}' for n,s in zip(profiles.customers,profiles.share)],padding=4,fontsize=9)
    a2.set(xlim=(0,max(profiles.customers)*1.6),xlabel="训练期客户数",title="各群覆盖的客户")
    save(fig,folder,"clusters.png")

    customers=pd.read_csv(out/"cluster_customers.csv")
    fig,axes=plt.subplots(1,3,figsize=(9.4,2.65),layout="constrained",sharey=True)
    for ax,metric,title in zip(axes,["recency_days","frequency","monetary_gbp"],
                               ["距最近购买（天）","购买频次（单）","购买额（英镑）"]):
        for i,(group,frame) in enumerate(customers.groupby("cluster",sort=True)):
            low,median,high=frame[metric].quantile([.25,.5,.75]).to_numpy()
            ax.plot([low,high],[i,i],lw=5,color=PALETTE[i],alpha=.65,solid_capstyle="round")
            ax.scatter([median],[i],color=INK,s=20,zorder=3)
        ax.set(title=title,xlabel="中位数与四分位区间")
        ax.grid(axis="x",alpha=.16)
    axes[0].set(yticks=range(len(profiles)),yticklabels=["群 "+str(i) for i in profiles.cluster],
                ylim=(-.6,len(profiles)-.4))
    save(fig,folder,"profile.png")

    hold=pd.read_csv(out/"cluster_holdout.csv").sort_values("cluster")
    fig, ax=plt.subplots(figsize=(8.4,2.65),layout="constrained")
    for i,r in enumerate(hold.itertuples()):
        ax.errorbar(r.repurchase_rate,i,xerr=[[r.repurchase_rate-r.ci_low],[r.ci_high-r.repurchase_rate]],
                    fmt="o",capsize=4,color=PALETTE[i],markersize=8)
        ax.text(r.ci_high+.014,i,f'{r.repurchase_rate:.1%}（{r.repurchasers:,}/{r.customers:,}）',va="center",fontsize=9)
    ax.axvline(c["holdout_rate"],ls="--",lw=1,color=MUTED,label=f'总体 {c["holdout_rate"]:.1%}')
    ax.set(yticks=range(len(hold)),yticklabels=["群 "+str(i) for i in hold.cluster],
           xlim=(0,max(1.02,hold.ci_high.max()+.27)),ylim=(-.7,len(hold)-.3),xlabel="30 天复购率及 Wilson 95% 区间")
    ax.xaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    ax.legend(frameon=False,loc="upper left",fontsize=8)
    save(fig,folder,"holdout.png")

    # 执行交互式查询并捕获真实回显；用于模板要求的程序结果图示。
    console = InteractiveConsole({"s": json.loads((out/"summary.json").read_text(encoding="utf-8"))})
    transcript = StringIO()
    with redirect_stdout(transcript):
        for command in (
            "s['quality']['raw_rows'], s['quality']['clean_rows']",
            "s['baskets']['baskets'], s['baskets']['rules']",
            "s['clusters']['n_customers'], s['clusters']['selected_k']",
        ):
            print(">>> " + command)
            console.push(command)
    fig,ax=plt.subplots(figsize=(9,2.15))
    ax.set_facecolor("#f0f4f5")
    ax.set(xlim=(0,1),ylim=(0,1),xticks=[],yticks=[])
    ax.text(.035,.9,transcript.getvalue().rstrip(),va="top",ha="left",linespacing=1.24,
            fontsize=11,family="DejaVu Sans Mono",color=INK)
    for spine in ax.spines.values(): spine.set_visible(False)
    save(fig,folder,"run_evidence.png")
