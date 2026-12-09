"""band — 平均線と帯（y ± err、または lo〜hi）. 複数系列可。学習曲線の seed 平均や信頼区間に.

例:
    template = "band"
    [data]
    file = "curves.h5"
    x = "epoch"
    y = ["mean_a", "mean_b"]
    err = ["sd_a", "sd_b"]        # または lo = [...], hi = [...]

見た目の決めごと:
- 帯は線と同じ色の半透明（band_alpha）で、縁の線は描かない。
"""

from labkit.figures.common import add_legend, apply_options, as_list, get_column, set_labels, template


@template("band", required=["file", "x", "y"], defaults={"band_alpha": 0.2})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    x = get_column(data, d["x"])
    ys, errs = as_list(d["y"]), as_list(d.get("err", []))
    los, his = as_list(d.get("lo", [])), as_list(d.get("hi", []))
    for i, (y, nm) in enumerate(zip(ys, d.get("legend", ys), strict=False)):
        yv = get_column(data, y)
        (line,) = ax.plot(x, yv, label=nm)
        if i < len(errs):
            e = get_column(data, errs[i])
            lo, hi = yv - e, yv + e
        elif i < len(los):
            lo, hi = get_column(data, los[i]), get_column(data, his[i])
        else:
            continue
        ax.fill_between(x, lo, hi, color=line.get_color(), alpha=opt["band_alpha"], linewidth=0)
    set_labels(ax, spec, d["x"], ys[0] if len(ys) == 1 else "")
    apply_options(ax, spec)
    add_legend(ax, spec, len(ys))
