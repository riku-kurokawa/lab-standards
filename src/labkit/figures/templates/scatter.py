"""scatter — 散布図.

表（列名）または配列の dict（配列名）。hue（表のみ）で色分け、identity = true で y = x の線を引く。

例:
    template = "scatter"
    [data]
    file = "pred.parquet"
    x = "true"
    y = "pred"
    hue = "split"
    identity = true

見た目の決めごと:
- 点は小さく半透明（marker_size・alpha）にして、重なった所の濃さで密度が見えるようにする。縁の線は描かない。
- y = x の線は灰色の破線。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, get_column, set_labels, split_groups, template


@template("scatter", required=["file", "x", "y"], defaults={"marker_size": 4, "alpha": 0.7})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    groups = split_groups(data, d.get("hue")) if hasattr(data, "columns") else [(None, data)]
    for h, g in groups:
        ax.scatter(
            get_column(g, d["x"]),
            get_column(g, d["y"]),
            s=opt["marker_size"],
            alpha=opt["alpha"],
            label=None if h is None else str(h),
            edgecolors="none",
        )
    if d.get("identity"):
        xs, ys = get_column(data, d["x"]), get_column(data, d["y"])
        lo, hi = float(np.nanmin([xs.min(), ys.min()])), float(np.nanmax([xs.max(), ys.max()]))
        ax.plot([lo, hi], [lo, hi], color="0.5", linewidth=0.6, linestyle="--")
    set_labels(ax, spec, d["x"], d["y"])
    apply_options(ax, spec)
    add_legend(ax, spec, len(groups))
