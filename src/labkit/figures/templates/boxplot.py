"""boxplot — 箱ひげ図（群ごとの分布）.

長い形の表: x 列の群ごとの y の分布。hue で色を分けて横に並べる。

例:
    template = "boxplot"
    [data]
    file = "errors.parquet"
    x = "model"
    y = "e1"
    hue = "solver"
    [options]
    points = true                 # 各例の点を重ねる（分布の形と n が見える）
    logy = true

見た目の決めごと:
- 箱は系列の色の薄い塗り（box_alpha）と同じ色の線。
- 中央値の数値を箱の上に小さく注記する（median_label・median_fontsize）。
- points = true のときは外れ値の印を描かない（点と二重になる）。点の横のずれは決定的（作り直しても同じ図）。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, set_labels, split_groups, template
from labkit.figures.style import OKABE_ITO

DEFAULTS = {"points": False, "median_label": True, "median_fontsize": 6, "box_alpha": 0.25}


@template("boxplot", required=["file", "x", "y"], defaults=DEFAULTS)
def draw(spec, ctx, ax):
    from matplotlib.colors import to_rgb

    d, opt = spec["data"], spec["options"]
    df = ctx.load(d["file"])
    cats = list(dict.fromkeys(df[d["x"]]))
    groups = split_groups(df, d.get("hue"))
    width = 0.8 / max(len(groups), 1)
    points = bool(opt["points"])
    for i, (h, g) in enumerate(groups):
        vals = [np.asarray(g.loc[g[d["x"]] == c, d["y"]], dtype=float) for c in cats]
        vals = [v[np.isfinite(v)] for v in vals]
        pos = np.arange(len(cats)) + (i - (len(groups) - 1) / 2) * width
        keep = [k for k, v in enumerate(vals) if v.size]
        color = OKABE_ITO[i % len(OKABE_ITO)]
        bp = ax.boxplot(
            [vals[k] for k in keep],
            positions=pos[keep],
            widths=width * 0.8,
            manage_ticks=False,
            patch_artist=True,
            showfliers=not points,
            boxprops={"facecolor": (*to_rgb(color), opt["box_alpha"]), "edgecolor": color},
            medianprops={"color": color},
            whiskerprops={"color": color},
            capprops={"color": color},
        )
        if keep:
            bp["boxes"][0].set_label(None if h is None else str(h))
        if points:
            for k in keep:
                jit = (np.linspace(-0.5, 0.5, vals[k].size) if vals[k].size > 1 else np.zeros(1)) * width * 0.5
                ax.scatter(pos[k] + jit, vals[k], s=6, color=color, alpha=0.6, linewidths=0, zorder=3)
        if opt["median_label"]:
            for k in keep:
                med = np.median(vals[k])
                ax.annotate(f"{med:.3g}", (pos[k], med), fontsize=opt["median_fontsize"], ha="center", va="bottom")
    ax.set_xticks(np.arange(len(cats)), [str(c) for c in cats])
    set_labels(ax, spec, d["x"], d["y"])
    apply_options(ax, spec)
    add_legend(ax, spec, len(groups))
