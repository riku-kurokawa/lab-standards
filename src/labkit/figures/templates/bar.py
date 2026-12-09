"""bar — 棒グラフ.

表の x 列の値ごとの y の平均を棒で描く。hue で横に並べる。err = sd | se | ci95 | none（既定 none）。

例:
    template = "bar"
    [data]
    file = "results.parquet"
    x = "method"
    y = "time_s"
    hue = "device"
    err = "sd"

見た目の決めごと:
- 棒は群の幅の 9 割（bar_fill）にして、隣の棒との間に隙間を残す。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, mean_and_error, set_labels, split_groups, template


@template("bar", required=["file", "x", "y"], defaults={"capsize": 2, "bar_fill": 0.9})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    df = ctx.load(d["file"])
    err = d.get("err", "none")
    groups = split_groups(df, d.get("hue"))
    cats = list(dict.fromkeys(df[d["x"]]))
    width = 0.8 / max(len(groups), 1)
    for i, (h, g) in enumerate(groups):
        mean, e = mean_and_error(g, d["x"], d["y"], err if err != "none" else "sd")
        pos = np.arange(len(cats)) + (i - (len(groups) - 1) / 2) * width
        ax.bar(
            pos,
            mean.reindex(cats),
            width=width * opt["bar_fill"],
            yerr=None if err == "none" else e.reindex(cats),
            capsize=opt["capsize"],
            label=None if h is None else str(h),
        )
    ax.set_xticks(np.arange(len(cats)), [str(c) for c in cats])
    set_labels(ax, spec, d["x"], d["y"])
    apply_options(ax, spec)
    add_legend(ax, spec, len(groups))
