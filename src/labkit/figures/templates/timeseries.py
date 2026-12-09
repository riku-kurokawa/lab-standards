"""timeseries — 時系列（複数系列可）.

x と y（配列名または列名。HDF5 は / で階層）を線で描く。

例:
    template = "timeseries"
    [data]
    file = "signal.h5"
    x = "t"
    y = ["x_raw", "x_filt"]
    legend = ["raw", "filtered"]

見た目の決めごと:
- 系列の色は共通の 8 色（style.OKABE_ITO）の順。9 本目からは線種を変えて区別する。
- 縦軸の名前は系列が 1 本のときだけ配列名を既定にする（複数なら labels.y に物理量と単位を書く）。
"""

from labkit.figures.common import add_legend, apply_options, as_list, get_column, set_labels, template
from labkit.figures.style import LINESTYLES


@template("timeseries", required=["file", "x", "y"])
def draw(spec, ctx, ax):
    d = spec["data"]
    data = ctx.load(d["file"])
    x = get_column(data, d["x"])
    ys = as_list(d["y"])
    for i, (y, nm) in enumerate(zip(ys, d.get("legend", ys), strict=False)):
        ax.plot(x, get_column(data, y), label=nm, linestyle=LINESTYLES[(i // 8) % 4])
    set_labels(ax, spec, d["x"], ys[0] if len(ys) == 1 else "")
    apply_options(ax, spec)
    add_legend(ax, spec, len(ys))
