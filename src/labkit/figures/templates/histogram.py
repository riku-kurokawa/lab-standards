"""histogram — ヒストグラム（複数系列は重ね描き）.

表の列名または配列名。

例:
    template = "histogram"
    [data]
    file = "results.parquet"
    values = ["err_a", "err_b"]
    bins = 50
    density = true

見た目の決めごと:
- 塗らずに輪郭だけ（histtype = "step"）。重ねても後ろの系列が隠れない。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, as_list, get_column, set_labels, template


@template("histogram", required=["file", "values"], defaults={"histtype": "step"})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    vals = as_list(d["values"])
    for v in vals:
        arr = get_column(data, v)
        ax.hist(
            arr[np.isfinite(arr)],
            bins=d.get("bins", 50),
            density=d.get("density", False),
            histtype=opt["histtype"],
            label=v,
        )
    set_labels(ax, spec, vals[0] if len(vals) == 1 else "value", "density" if d.get("density") else "count")
    apply_options(ax, spec)
    add_legend(ax, spec, len(vals))
