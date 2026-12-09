"""convergence — 収束図（両対数）.

x = 分解能や刻み、y = 誤差。hue の系列ごとに最小二乗の次数を凡例に書く。

例:
    template = "convergence"
    [data]
    file = "conv.parquet"
    x = "ppw"
    y = "err"
    hue = "scheme"
    [options]
    ref_order = [2, 5]            # 基準の勾配（黒の破線）

見た目の決めごと:
- 凡例は常に出し、系列名の後ろに測った次数（"order 1.98"）を書く。
- 基準の勾配は、いちばん粗い点を通る黒の破線。
"""

import numpy as np

from labkit.figures.common import apply_options, as_list, set_labels, split_groups, template


@template("convergence", required=["file", "x", "y"], defaults={"ref_order": []})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    df = ctx.load(d["file"])
    for h, g in split_groups(df, d.get("hue")):
        x, y = np.asarray(g[d["x"]], dtype=float), np.asarray(g[d["y"]], dtype=float)
        ok = (x > 0) & (y > 0)
        x, y = x[ok], y[ok]
        order = np.argsort(x)
        slope = np.polyfit(np.log(x), np.log(y), 1)[0] if len(x) > 1 else float("nan")
        name = "" if h is None else f"{h}: "
        ax.loglog(x[order], y[order], "o-", label=f"{name}order {-slope:.2f}")
    xs = np.asarray(df[d["x"]], dtype=float)
    ys = np.asarray(df[d["y"]], dtype=float)
    ok = (xs > 0) & (ys > 0)
    if ok.any():
        x0, x1, y0 = xs[ok].min(), xs[ok].max(), ys[ok][np.argmin(xs[ok])]
        for p in as_list(opt["ref_order"]):
            ax.loglog([x0, x1], [y0, y0 * (x1 / x0) ** (-p)], "k--", linewidth=0.6, label=f"slope -{p}")
    set_labels(ax, spec, d["x"], d["y"])
    apply_options(ax, spec)
    ax.legend(loc=opt.get("legend_loc", "best"))
