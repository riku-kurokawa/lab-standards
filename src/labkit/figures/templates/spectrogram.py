"""spectrogram — スペクトログラム.

f, t, S（パワー、S.shape = (len(f), len(t))）がファイルにあればそれを描き、無ければ signal と fs から計算する。

例:
    template = "spectrogram"
    [data]
    file = "signal.h5"
    signal = "x"
    fs = 1000.0
    nperseg = 256
    db = true

見た目の決めごと:
- 既定は dB 表示（db = false でパワーそのまま）。色は連続量の共通のカラーマップ（cmap）。
- カラーバーは右。ラベルは labels.colorbar（無ければ "Power [dB]"）。
"""

import numpy as np

from labkit.figures.common import add_colorbar, apply_options, get_array, set_labels, template
from labkit.figures.style import SEQUENTIAL_CMAP


@template("spectrogram", required=["file"], defaults={"cmap": SEQUENTIAL_CMAP})
def draw(spec, ctx, ax):
    from scipy import signal as sps

    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    if all(k in data for k in ("f", "t", "S")):
        f, t, S = np.asarray(data["f"]), np.asarray(data["t"]), np.asarray(data["S"])
    else:
        f, t, S = sps.spectrogram(get_array(data, d["signal"]), fs=float(d["fs"]), nperseg=int(d.get("nperseg", 256)))
    db = d.get("db", True)
    if db:
        S = 10 * np.log10(np.maximum(S, 1e-20))
    m = ax.pcolormesh(t, f, S, shading="auto", cmap=opt["cmap"], rasterized=True)
    add_colorbar(ax, m, spec, "Power [dB]" if db else "Power")
    set_labels(ax, spec, "Time [s]", "Frequency [Hz]")
    apply_options(ax, spec)
