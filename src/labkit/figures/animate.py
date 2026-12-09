"""アニメーション（figspec の [animate]）: 動かない部分は matplotlib が 1 回だけ描き、動く面だけをフレームごとに塗って動画にする.

    template = "heatmap"
    [data]
    file = "field.h5"
    z = "p"                    # 3 次元: z[フレーム, i, j]
    x = "x_mm"
    y = "y_mm"
    [animate]
    fps = 30                   # 既定 30
    width = 1920               # 動画の横の画素数（既定 1920。縦は図の縦横比から決まる）
    t = "t_ms"                 # 任意: フレームごとの値（配列名）。label の書式で軸の右上（題の右側の位置）に出す
    label = "t = {:.2f} ms"    # 任意: 書式。t が無ければフレーム番号（0 始まり）が入る
    axis = 0                   # フレームの軸（既定 0）
    encoder = "libx264"        # 圧縮: "libx264"（CPU。既定）か "h264_nvenc"（NVIDIA の GPU。使えなければ libx264）

出力は <name>.mp4（H.264。PowerPoint・ブラウザで再生できる）と <name>.png（最初のフレーム。動画に入る画素そのもの）。
軸・目盛り・カラーバー・文字は型が描いたものをそのまま使うので、止め絵と同じ見た目になる（型の決めごとがそのまま効く）。
面を塗るのは gpufield（GPU があれば wgpu のシェーダー、無ければ同じ式の numpy）、動画にするのは video（ffmpeg）。
色の範囲は全フレームで共通（options.clim が無ければ全フレームの最小・最大、diverging は絶対値の最大）。
使えるのは等間隔の格子・線形の軸・1 枚の図（panels は不可）。
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import QuadMesh
from matplotlib.colors import Normalize, to_rgba
from matplotlib.image import imsave
from matplotlib.transforms import Bbox

from labkit.figures import gpufield
from labkit.figures.common import Context, get_array
from labkit.figures.video import ENCODER_ARGS, VideoWriter

DEFAULTS = {"axis": 0, "encoder": "libx264", "fps": 30, "width": 1920}
KEYS = {*DEFAULTS, "t", "label"}
# 動かせる型: フレームを持つ [data] のキーと、1 フレームを型が描く面（QuadMesh の配列: 行 = y、列 = x）に直す関数
ANIMATED = {"heatmap": ("z", lambda frame: frame.T)}


def _replaced(data, key: str, value):
    """{名前: 配列} の key（"grp/x" で階層）だけを value に替えた写し."""
    head, _, rest = key.partition("/")
    return {**data, head: _replaced(data[head], rest, value) if rest else value}


def prepare(spec: dict, ctx: Context, where: str) -> tuple[Context, dict]:
    """フレームの配列を読み、色の範囲を全フレームでそろえる。型には最初のフレームだけを渡す ctx と、動画に要るものを返す."""
    name = spec["template"]
    if name not in ANIMATED:
        raise ValueError(f"{where}: [animate] を使える型は {sorted(ANIMATED)} です（{name!r} は動かせません）")
    if unknown := set(spec["animate"]) - KEYS:
        raise ValueError(f"{where}: [animate] の未知のキー {sorted(unknown)}（使えるのは {sorted(KEYS)}）")
    opts = {**DEFAULTS, **spec["animate"]}
    if opts["encoder"] not in ENCODER_ARGS:
        raise ValueError(f"{where}: [animate] encoder は {sorted(ENCODER_ARGS)} のどれかです（{opts['encoder']!r}）")
    key, to_mesh = ANIMATED[name]
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    z = np.asarray(get_array(data, d[key]))
    if z.ndim != 3:
        raise ValueError(
            f"{where}: [animate] には 3 次元の {d[key]} が必要です（shape={z.shape}。フレームの軸は axis）"
        )
    z = np.moveaxis(z, int(opts["axis"]), 0)
    if "clim" not in opt:  # 全フレームで同じ色の範囲（フレームごとに変えると、色が値を表さなくなる）
        finite = z[np.isfinite(z)]
        lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 0.0)
        opt["clim"] = [-max(abs(lo), abs(hi)), max(abs(lo), abs(hi))] if d.get("diverging") else [lo, hi]
    if not opt["clim"][0] < opt["clim"][1]:
        raise ValueError(
            f"{where}: 色の範囲 {opt['clim']} に幅がありません（値が一定か、全部 NaN）。options.clim を書いてください"
        )
    labels = None
    if "label" in opts or "t" in opts:
        vals = np.asarray(get_array(data, opts["t"])).ravel() if "t" in opts else np.arange(len(z))
        if len(vals) != len(z):
            raise ValueError(f"{where}: [animate] t の長さ {len(vals)} がフレームの数 {len(z)} と合いません")
        labels = [opts.get("label", "{:g}").format(v) for v in vals.tolist()]

    def load(ref: str):
        got = ctx.load(ref)
        return _replaced(got, d[key], z[0]) if ref == d["file"] else got

    return Context(load=load), {"z": z, "to_mesh": to_mesh, "labels": labels, "opts": opts}


def write(fig, ax, frames: dict, out: Path, name: str) -> tuple[list[Path], dict]:
    """型が描き終えた図（最初のフレーム）から <name>.mp4 と <name>.png を作る。返り値 = (保存したファイル, figmeta に残す記録)."""
    opts, z, labels, to_mesh = frames["opts"], frames["z"], frames["labels"], frames["to_mesh"]
    meshes = [c for c in ax.collections if isinstance(c, QuadMesh)]
    if len(meshes) != 1:
        raise ValueError(f"[animate]: 動かす面（pcolormesh）が 1 枚の図だけを動かせます（{len(meshes)} 枚ありました）")
    mesh = meshes[0]
    cells = tuple(n - 1 for n in mesh.get_coordinates().shape[:2])
    if to_mesh(z[0]).shape != cells:
        raise RuntimeError(f"フレームの形 {to_mesh(z[0]).shape} が型の描いた面 {cells} と合いません")
    # 動画の大きさ（偶数の画素）に図を合わせる。文字と余白は図の大きさ（インチ）に対する比のまま
    w_in, h_in = fig.get_size_inches()
    width = 2 * round(int(opts["width"]) / 2)
    dpi = width / w_in
    height = 2 * round(h_in * dpi / 2)
    fig.set_dpi(dpi)
    fig.set_size_inches((width + 0.01) / dpi, (height + 0.01) / dpi)  # +0.01 px: 丸めで 1 画素欠けないように
    canvas = FigureCanvasAgg(fig)
    label = None
    if labels:  # 題の右側の位置（軸の右上）に、題と同じ大きさで置く。いちばん長い文字で場所を取る
        label = ax.annotate(
            max(labels, key=len),
            xy=(1, 1),
            xycoords="axes fraction",
            xytext=(0, mpl.rcParams["axes.titlepad"]),
            textcoords="offset points",
            ha="right",
            va="baseline",
            fontsize=mpl.rcParams["axes.titlesize"],
        )
    canvas.draw()  # 配置を決める
    fig.set_layout_engine("none")  # 以後は配置を動かさない
    if label is not None:
        b = label.get_window_extent(canvas.get_renderer())
        x0, x1 = max(int(b.x0 - 0.15 * b.width) - 2, 0), min(int(b.x1) + 3, width)  # 字幅の違いの分だけ左に余裕
        y0, y1 = max(int(b.y0) - 2, 0), min(int(b.y1) + 3, height)
        rows, cols = slice(height - y1, height - y0), slice(x0, x1)  # 配列は上の行から
        label.set_visible(False)
    args = chrome_from_figure(fig, mesh)
    if (args["width"], args["height"]) != (width, height):
        raise RuntimeError(f"図の画素数 {args['width']}x{args['height']} が動画の {width}x{height} と合いません")
    comp = None
    if gpufield.available():
        try:
            comp = gpufield.FieldCompositor(**args)
        except Exception as exc:  # wgpu の版の違い・ドライバの不具合でも、動画は作る
            print(f"[animate] GPU の準備に失敗したので CPU（numpy）で描きます（{exc!r}）", file=sys.stderr)
    else:
        print(
            "[animate] GPU が使えないので CPU（numpy）で描きます（GPU で描くには labkit[gpu] の wgpu）", file=sys.stderr
        )
    if comp is None:
        comp = gpufield.NumpyCompositor(**args)
    if (
        label is not None
    ):  # フレームごとの文字は matplotlib が透明な画素の上に描き、フレームに重ねる（同じ書体・同じ位置）
        renderer = canvas.get_renderer()
        renderer.clear()
        clear = canvas.copy_from_bbox(Bbox.from_extents(x0, y0, x1, y1))
        label.set_visible(True)

    mp4, png = out / f"{name}.mp4", out / f"{name}.png"
    tmp, tmp_png = out / f".{name}.tmp.mp4", out / f".{name}.tmp.png"
    frame = np.empty((height, width, 4), np.uint8)
    t0 = time.perf_counter()
    try:
        with VideoWriter(tmp, width, height, opts["fps"], encoder=opts["encoder"]) as vw:
            for k in range(len(z)):
                comp.render(np.ascontiguousarray(to_mesh(z[k]), dtype=np.float32), out=frame)
                if label is not None:
                    canvas.restore_region(clear)
                    label.set_text(labels[k])
                    label.draw(renderer)
                    text = np.asarray(canvas.buffer_rgba())[rows, cols]
                    frame[rows, cols, :3] = gpufield.over(frame[rows, cols, :3], text)
                if k == 0:  # 最初のフレーム（動画に入る画素そのもの）
                    imsave(tmp_png, frame)
                vw.write(frame)
        tmp.replace(mp4)
        tmp_png.replace(png)
    finally:
        tmp.unlink(missing_ok=True)  # 途中で止まったら書きかけを残さない
        tmp_png.unlink(missing_ok=True)
    info = {
        "frames": len(z),
        "fps": opts["fps"],
        "size_px": [width, height],
        "renderer": comp.adapter,
        "encoder": vw.encoder,
        "seconds": round(time.perf_counter() - t0, 2),
    }
    return [mp4, png], info


def _u8(x):  # float の色 → uint8（Agg と同じ四捨五入）
    return np.floor(np.asarray(x, float) * 255 + 0.5).astype(np.uint8)


def _uniform_edges(edges, what, tol_px):
    """等間隔でなければならないセルの端（画素）の、最初と最後."""
    ideal = np.linspace(edges[0], edges[-1], edges.size)
    if edges[0] == edges[-1] or np.abs(edges - ideal).max() > tol_px:
        raise ValueError(
            f"[animate]: 面のセルが {what} 方向に等間隔ではありません（対数の軸・不等間隔の格子は動かせません）"
        )
    return float(edges[0]), float(edges[-1])


def chrome_from_figure(fig, mesh, *, tol_px=0.01) -> dict:
    """面（mesh）を除いた図を描き、gpufield.FieldCompositor / NumpyCompositor に渡す引数を返す.

    mesh は等間隔の格子に ax.pcolormesh(x, y, C, shading="auto") で描いた QuadMesh（色は線形の Normalize）。
    返す鍵: width, height, chrome_rgba, background_rgb, extent_px, clip_px, lut_rgba, bad_rgba, vmin, vmax, flip_y。
    図は Agg の canvas で 2 回描かれ、終わったら元の状態に戻る。
    """
    ax = mesh.axes
    if not isinstance(mesh, QuadMesh) or ax is None or ax not in fig.axes:
        raise TypeError("mesh は、この図の軸に ax.pcolormesh が描いた QuadMesh でなければなりません")
    if type(mesh.norm) is not Normalize:
        raise ValueError(f"[animate]: 色の対応は線形だけです（{type(mesh.norm).__name__} は動かせません）")
    if mesh.get_clip_path() is not None or np.ndim(mesh.get_alpha()) != 0:
        raise ValueError("[animate]: 矩形でない切り抜きと、セルごとの透明度は動かせません")
    mesh.autoscale_None()  # vmin・vmax が未定なら、いまの配列から決める
    kids = ax.get_children()  # matplotlib は zorder の順（同じなら、この並びの順）に描く
    below = [
        a
        for i, a in enumerate(kids)
        if a is not mesh
        and a is not ax.patch
        and a.get_visible()
        and (a.get_zorder(), i) < (mesh.get_zorder(), kids.index(mesh))
    ]
    if below:
        warnings.warn(
            f"[animate]: matplotlib が面の下に描くものが {len(below)} 個あります（最初: {below[0]!r}）。動画では面の上に出ます",
            stacklevel=2,
        )

    old_canvas = fig.canvas
    canvas = old_canvas if isinstance(old_canvas, FigureCanvasAgg) else FigureCanvasAgg(fig)
    shown = [(a, a.get_visible()) for a in (mesh, fig.patch, ax.patch)]
    try:
        # 1) 面を除いて描く: 軸の外は matplotlib が描いた画素そのもの
        mesh.set_visible(False)  # 隠すのは面だけ。カラーバーは cmap と norm から描かれ続ける
        canvas.draw()
        opaque = np.asarray(canvas.buffer_rgba()).copy()
        # 2) 図と軸の背景も除いて描く: 面の上に載るもの（Agg の画素は乗算済みでないアルファ）
        fig.patch.set_visible(False)
        ax.patch.set_visible(False)
        canvas.draw()
        overlay = np.asarray(canvas.buffer_rgba()).copy()
    finally:
        for artist, visible in shown:
            artist.set_visible(visible)
        if canvas is not old_canvas:
            fig.set_canvas(old_canvas)
    height, width = opaque.shape[:2]

    # 軸の矩形。Agg は切り抜きの箱を画素に丸める（_backend_agg.h の set_clipbox）
    box = mesh.get_clip_box() if mesh.get_clip_on() and mesh.get_clip_box() is not None else fig.bbox
    left, right = (int(np.clip(np.floor(v + 0.5), 0, width)) for v in (box.x0, box.x1))
    top, bottom = (int(np.clip(np.floor(height - v + 0.5), 0, height)) for v in (box.y1, box.y0))
    chrome = opaque
    if chrome[..., 3].min() < 255:  # 透ける図の背景は白の上に置く
        a = chrome[..., 3:].astype(np.float32) / 255
        chrome[..., :3] = np.floor(chrome[..., :3] * a + 255 * (1 - a) + 0.5)
    chrome[..., 3] = 255
    # 軸の中の背景色: 上に何も載っていない所に Agg が描いた画素（無ければ、背景の色から計算する）
    free = overlay[top:bottom, left:right, 3] == 0
    k = int(free.argmax()) if free.size else 0
    if free.size and free.flat[k]:
        background = chrome[top + k // free.shape[1], left + k % free.shape[1], :3].copy()
    else:
        face, behind = np.array(to_rgba(ax.get_facecolor())), np.array(to_rgba(fig.get_facecolor()))
        behind = behind[:3] * behind[3] + (1 - behind[3])  # 透ける図は白の上
        background = _u8(face[:3] * face[3] + behind * (1 - face[3]) if ax.patch.get_visible() else behind)
    chrome[top:bottom, left:right] = overlay[top:bottom, left:right]

    # セルの外側の端（出力の画素、左上が原点）。丸めない: 塗る側が画素の中心で値を読むことが、
    # Agg がセルの端を floor(端 + 0.5) に寄せることと同じになる
    corners = mesh.get_coordinates()
    px = mesh.get_transform().transform(corners.reshape(-1, 2)).reshape(corners.shape)
    if np.abs(px[..., 0] - px[0, :, 0]).max() > tol_px or np.abs(px[..., 1] - px[:, :1, 1]).max() > tol_px:
        raise ValueError("[animate]: 面が軸に平行な格子ではありません")
    x_first, x_last = _uniform_edges(px[0, :, 0], "x", tol_px)
    y_first, y_last = _uniform_edges(height - px[:, 0, 1], "y", tol_px)  # 行 0 は y_first にある
    flip_y = y_first > y_last  # True: 行 0 が下（上向きの y 軸）

    # 色: QuadMesh が Agg に渡す値（カラーマップの float RGBA）を、Agg と同じ丸めで 8 bit にする
    cmap, alpha = mesh.cmap, mesh.get_alpha()
    table = _u8(cmap(np.append(np.linspace(0.0, 1.0, 256), np.nan), alpha=alpha))  # 256 色 + bad
    for name, outside, end in (("under", -1.0, 0), ("over", 2.0, 255)):
        if not np.array_equal(_u8(cmap(outside, alpha=alpha)), table[end]):
            warnings.warn(f"[animate]: カラーマップの {name} の色は使いません（範囲の外は端の色）", stacklevel=2)

    return {
        "width": width,
        "height": height,
        "chrome_rgba": chrome,
        "background_rgb": tuple(int(v) for v in background),
        "extent_px": (x_first, min(y_first, y_last), x_last, max(y_first, y_last)),
        "clip_px": (left, top, right, bottom),
        "lut_rgba": table[:256],
        "bad_rgba": tuple(int(v) for v in table[256]),
        "vmin": float(mesh.norm.vmin),
        "vmax": float(mesh.norm.vmax),
        "flip_y": bool(flip_y),
    }
