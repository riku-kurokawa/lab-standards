"""psd — パワースペクトル密度（Welch）.

f と P がファイルにあればそれを、無ければ signal（複数可）と fs から計算する。

例:
    template = "psd"
    [data]
    file = "signal.h5"
    signal = ["x_raw", "x_filt"]
    fs = 1000.0
    nperseg = 1024

見た目の決めごと:
- 縦軸は対数。
"""

import numpy as np

from labkit.figures.common import add_legend, apply_options, as_list, get_array, set_labels, template


@template("psd", required=["file"])
def draw(spec, ctx, ax):
    from scipy import signal as sps

    d = spec["data"]
    data = ctx.load(d["file"])
    if "f" in data and "P" in data:
        series = [("P", np.asarray(data["f"]), np.asarray(data["P"]))]
    else:
        series = [
            (s, *sps.welch(get_array(data, s), fs=float(d["fs"]), nperseg=int(d.get("nperseg", 1024))))
            for s in as_list(d["signal"])
        ]
    for (_, f, P), nm in zip(series, d.get("legend", [s[0] for s in series]), strict=False):
        ax.semilogy(f, P, label=nm)
    set_labels(ax, spec, "Frequency [Hz]", "PSD [unit²/Hz]")
    apply_options(ax, spec)
    add_legend(ax, spec, len(series))
