"""heatmap — 2 次元配列のヒートマップ（音場・分布・誤差の地図）.

z[i, j] は (x[i], y[j]) の値（z.shape = (len(x), len(y))）。x, y を省くと添字 i が横軸、j が縦軸。
diverging = true で 0 を中心にした発散カラーマップ（差・符号のある量）。

例:
    template = "heatmap"
    [data]
    file = "field.h5"
    z = "u"
    x = "xgrid"
    y = "ygrid"
    diverging = false
    [labels]
    x = "x [mm]"
    y = "y [mm]"
    colorbar = "Pressure [Pa]"
    [options]
    clim = [0.0, 1.0]             # 色の範囲。比べる図は同じ値にする（panels なら clim = "shared"）

アニメーション（z が 3 次元 z[フレーム, i, j] のとき。出力は mp4 と最初のフレームの png）:
    [animate]
    fps = 30
    t = "t_ms"                    # 任意: フレームごとの値の配列
    label = "t = {:.2f} ms"       # 任意: 軸の右上に出す書式（{} に値が入る。省くと t の値そのまま）
    # ほかに width（動画の横の画素数、既定 1920、320 以上）、axis（フレームの軸、既定 0）、encoder（"libx264" | "h264_nvenc"）。
    # 発表用は size = "slide"、style = "slide"

見た目の決めごと:
- 連続量は cmap、差は cmap_diverging で 0 を中心（白）にする。
- カラーバーは右。ラベルは labels.colorbar（無ければ配列名）に物理量と単位を書く。
- 画像部分はラスタにする（PDF が重くならない）。
- アニメーションの色の範囲は全フレームで共通にする（フレームごとに変えると、色が値を表さなくなる）。
- アニメーションの時刻は軸の右上（題の右側の位置）に、題と同じ大きさで出す。面を隠さない。題が長くて重なるときは
  図の体裁の検査が知らせる（題か label を短く）。
"""

from typing import Any

import numpy as np

from labkit.figures.common import add_colorbar, apply_options, get_array, set_labels, template
from labkit.figures.style import DIVERGING_CMAP, SEQUENTIAL_CMAP


@template("heatmap", required=["file", "z"], defaults={"cmap": SEQUENTIAL_CMAP, "cmap_diverging": DIVERGING_CMAP})
def draw(spec, ctx, ax):
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    z = get_array(data, d["z"])
    if z.ndim != 2:
        raise ValueError(f"heatmap の z は 2 次元配列が必要です（shape={z.shape}）")
    kw: dict[str, Any] = {"shading": "auto", "rasterized": True}
    clim = opt.get("clim")
    if d.get("diverging"):
        lim = float(max(abs(c) for c in clim)) if clim else float(np.nanmax(np.abs(z)))
        kw.update(cmap=opt["cmap_diverging"], vmin=-lim, vmax=lim)
    else:
        kw.update(cmap=opt["cmap"])
        if clim:
            kw.update(vmin=float(clim[0]), vmax=float(clim[1]))
    if "x" in d and "y" in d:  # 規約 z[i, j] = (x[i], y[j])。matplotlib は C[row=y, col=x] なので転置（形は検査する）
        x, y = get_array(data, d["x"]), get_array(data, d["y"])
        if z.shape != (len(x), len(y)):
            raise ValueError(
                f"heatmap: z.shape={z.shape} は (len(x), len(y))=({len(x)}, {len(y)}) である必要があります"
            )
        m = ax.pcolormesh(x, y, z.T, **kw)
    else:
        m = ax.pcolormesh(z.T, **kw)
    add_colorbar(ax, m, spec, d["z"])
    set_labels(ax, spec, "x", "y")
    apply_options(ax, spec)
