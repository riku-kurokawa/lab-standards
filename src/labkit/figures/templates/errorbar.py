"""errorbar — 条件比較（平均 ± 誤差）.

表の x 列の値ごとに y を集計して点と誤差棒で描く（err = sd | se | ci95）。hue で系列を分ける。
x が数値なら xmode = "numeric"（線でつなぐ。対数軸可）。

例:
    template = "errorbar"
    [data]
    file = "results.parquet"
    x = "method"
    y = "rmse"
    hue = "noise"
    err = "se"

見た目の決めごと:
- 誤差の種類を縦軸の名前に必ず書く（既定の名前は "<y> (mean ± <err>)"）。
- 類別の x では系列を横にずらして並べ、数値の x では線でつなぐ。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, mean_and_error, set_labels, split_groups, template


@template("errorbar", required=["file", "x", "y"], defaults={"capsize": 2})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    df = ctx.load(d["file"])
    err = d.get("err", "se")
    if err not in ("sd", "se", "ci95"):
        raise ValueError(f"errorbar: err は sd | se | ci95 のいずれか（{err!r}）")
    groups = split_groups(df, d.get("hue"))
    numeric = d.get("xmode") == "numeric"
    cats = sorted(dict.fromkeys(df[d["x"]])) if numeric else list(dict.fromkeys(df[d["x"]]))
    width = 0.8 / max(len(groups), 1)
    for i, (h, g) in enumerate(groups):
        mean, e = mean_and_error(g, d["x"], d["y"], err)
        mean, e = mean.reindex(cats), e.reindex(cats)
        pos = np.asarray(cats, dtype=float) if numeric else np.arange(len(cats)) + (i - (len(groups) - 1) / 2) * width
        ax.errorbar(
            pos,
            mean,
            yerr=e,
            fmt="o-" if numeric else "o",
            capsize=opt["capsize"],
            label=None if h is None else str(h),
        )
    if not numeric:
        ax.set_xticks(np.arange(len(cats)), [str(c) for c in cats])
    set_labels(ax, spec, d["x"], f"{d['y']} (mean ± {err})")
    apply_options(ax, spec)
    add_legend(ax, spec, len(groups))
