"""アニメーション（figspec の [animate]）: 動かない部分は matplotlib が 1 回だけ描き、動く面だけをフレームごとに塗って動画にする.

    template = "heatmap"
    [data]
    file = "field.h5"
    z = "p"                    # 3 次元: z[フレーム, i, j]
    x = "x_mm"
    y = "y_mm"
    [animate]
    fps = 30                   # 既定 30
    width = 1920               # 動画の横の画素数（既定 1920、320 以上。縦は図の縦横比から決まる）
    t = "t_ms"                 # 任意: フレームごとの値（配列名）。label の書式で軸の右上（題の右側の位置）に出す
    label = "t = {:.2f} ms"    # 任意: str.format の書式（{} に値が入る。% の書式は使えない）。t が無ければフレーム番号（0 始まり）。
                               # 省くと t の値そのまま（小数は有効数字 6 桁。違う値が同じ文字になるなら桁を増やす）
    axis = 0                   # フレームの軸（既定 0）
    encoder = "libx264"        # 圧縮: "libx264"（CPU。既定）か "h264_nvenc"（NVIDIA の GPU。使えなければ libx264）

出力は <name>.mp4（H.264。PowerPoint・ブラウザで再生できる）と <name>.png（最初のフレーム。動画に入る画素そのもの）。
軸・目盛り・カラーバー・文字は型が描いたものをそのまま使うので、止め絵と同じ見た目になる（型の決めごとがそのまま効く）。
面を塗るのは gpufield（GPU があれば wgpu のシェーダー、無ければ同じ式の numpy）、動画にするのは video（ffmpeg）。
色の範囲は全フレームで共通（options.clim が無ければ全フレームの最小・最大、diverging は絶対値の最大）。
使えるのは heatmap の等間隔の格子・線形の軸・1 枚の図（panels は不可）。under・over の色を持つカラーマップも不可。
"""

from __future__ import annotations

import contextlib
import string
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

from labkit._util import replace_file, tmp_sibling
from labkit.figures import gpufield
from labkit.figures.common import Context, color_range, get_array
from labkit.figures.video import ENCODER_ARGS, VideoWriter

DEFAULTS = {"axis": 0, "encoder": "libx264", "fps": 30, "width": 1920}
KEYS = {*DEFAULTS, "t", "label"}
MIN_WIDTH = 320  # これより狭いと、大きな図では文字が 1 画素に満たず描けない
# 面の格子が軸に平行・等間隔とみなせるずれ（画素）。これより小さければ、セルの境界は matplotlib と高々 1 画素しか違わない
# （float32 で丸められた座標も通す。対数の軸・不等間隔の格子は何画素もずれるので断る）
TOL_PX = 0.5


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and bool(np.isfinite(v))


CHECKS = {  # [animate] の値: (正しいか, 何を書くか)。GPU や ffmpeg を始める前に断る
    "axis": (lambda v: type(v) is int and -3 <= v < 3, "フレームの軸の番号（0, 1, 2）"),
    "width": (lambda v: _number(v) and v >= MIN_WIDTH, f"{MIN_WIDTH} 以上の数"),
    "fps": (lambda v: _number(v) and v > 0, "正の数"),
    "t": (lambda v: isinstance(v, str), "配列名（文字列）"),
    "label": (lambda v: isinstance(v, str), '書式の文字列（例: "t = {:.2f} ms"）'),
    "encoder": (lambda v: isinstance(v, str) and v in ENCODER_ARGS, f"{sorted(ENCODER_ARGS)} のどれか"),
}


def _replaced(data, key: str, value):
    """{名前: 配列} の key（"grp/x" で階層）だけを value に替えた写し."""
    head, _, rest = key.partition("/")
    return {**data, head: _replaced(data[head], rest, value) if rest else value}


def prepare(spec: dict, ctx: Context, where: str) -> tuple[Context, dict]:
    """フレームの配列を読み、色の範囲を全フレームでそろえる。型には最初のフレームだけを渡す ctx と、動画に要るものを返す."""
    if spec["template"] != "heatmap":
        raise ValueError(f"{where}: [animate] を使える型は heatmap だけです（{spec['template']!r} は動かせません）")
    if not isinstance(spec["animate"], dict):
        raise ValueError(f"{where}: [animate] は表です（[animate] の行の下に fps = 30 などを書く）")
    if unknown := set(spec["animate"]) - KEYS:
        raise ValueError(f"{where}: [animate] の未知のキー {sorted(unknown)}（使えるのは {sorted(KEYS)}）")
    opts = {**DEFAULTS, **spec["animate"]}
    for key, (ok, want) in CHECKS.items():
        if key in opts and not ok(opts[key]):
            raise ValueError(f"{where}: [animate] {key} は {want}です（{opts[key]!r}）")
    d, opt = spec["data"], spec["options"]
    data = ctx.load(d["file"])
    z = get_array(data, d["z"])
    if z.ndim != 3:
        raise ValueError(
            f"{where}: [animate] には 3 次元の {d['z']} が必要です（shape={z.shape}。フレームの軸は axis）"
        )
    if z.size == 0:  # フレームが 0 枚か、面が空: 色の範囲も最初のフレームも作れない
        raise ValueError(f"{where}: [animate] の {d['z']} が空です（shape={z.shape}）")
    z = np.moveaxis(z, opts["axis"], 0)
    diverging, given = bool(d.get("diverging")), bool(opt.get("clim"))  # 空の clim は、型と同じく書いていないとみなす
    if not given:  # 全フレームで同じ色の範囲（フレームごとに変えると、色が値を表さなくなる）
        opt["clim"] = color_range(z, diverging=diverging)
    c = opt["clim"]  # 型が描く範囲で調べる（heatmap の diverging は [-L, L]、L = clim の絶対値の最大）
    if not (isinstance(c, list) and len(c) >= (1 if diverging else 2) and all(map(_number, c))):
        raise ValueError(f"{where}: options.clim は有限の数の [下, 上] です（{c!r}）")
    lo, hi = (-max(map(abs, c)), max(map(abs, c))) if diverging else (c[0], c[1])
    if not (np.isfinite([lo, hi]).all() and lo < hi):
        why = (
            "値が一定か、全部 NaN。options.clim を書いてください"
            if not given
            else "diverging の options.clim は 0 でない有限の値にしてください"
            if diverging
            else "options.clim は有限の [下, 上] で 下 < 上 にしてください"
        )
        raise ValueError(f"{where}: 色の範囲 {c} に幅がありません（{why}）")
    labels = None
    if "label" in opts or "t" in opts:
        vals = np.asarray(get_array(data, opts["t"])) if "t" in opts else np.arange(len(z))
        if np.squeeze(vals).ndim > 1:
            raise ValueError(f"{where}: [animate] t は 1 次元の配列です（shape={vals.shape}）")
        vals = vals.ravel()
        if len(vals) != len(z):
            raise ValueError(f"{where}: [animate] t の長さ {len(vals)} がフレームの数 {len(z)} と合いません")
        labels = _labels(opts.get("label"), vals, where)
    first = _replaced(data, d["z"], z[0])  # 型が描くのは最初のフレーム（ファイルは読み直さない）
    return Context(load=lambda ref: first if ref == d["file"] else ctx.load(ref)), {
        "z": z,
        "labels": labels,
        "opts": opts,
    }


def _labels(fmt: str | None, vals: np.ndarray, where: str) -> list[str]:
    """フレームごとの文字。fmt が無ければ t の値そのまま（小数は有効数字 6 桁。違う値が同じ文字になるなら桁を増やす）."""
    xs = [v.decode() if isinstance(v, bytes) else v for v in vals.tolist()]  # HDF5 の文字列は bytes で読まれる
    if fmt is None:
        if vals.dtype.kind != "f":  # 整数（ステップ数など）・文字列はそのまま
            return [str(v) for v in xs]
        for digits in range(6, 18):  # 17 桁なら float64 の違う値はいつも違う文字になる
            out = [f"{v:.{digits}g}" for v in xs]
            if len(set(out)) >= len(np.unique(vals)):  # np.unique は NaN を 1 つに数える
                break
        return out
    try:
        fields = [f for _, f, _, _ in string.Formatter().parse(fmt) if f is not None]
        out = [fmt.format(v) for v in xs] if fields else []
    except (ValueError, IndexError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(
            f'{where}: [animate] label {fmt!r} に t の値（{xs[0]!r} など）を入れられません（{e}。例: "t = {{:.2f}} ms"）'
        ) from None
    if not fields:
        raise ValueError(
            f'{where}: [animate] label {fmt!r} に値の入る {{}} がありません（% の書式は使えません。例: "t = {{:.2f}} ms"）'
        )
    return out


def add_label(ax, frames: dict) -> None:
    """フレームごとの文字を、題の右側の位置（軸の右上）に題と同じ大きさで置く（いちばん幅の広い文字で）.

    render が図の体裁の検査（layout.problems）の前に呼ぶ: 題などとの重なりも検査に入る。余白（constrained layout）に
    入れるのは write が図を動画の大きさにしてから（検査の描画で配置を変えない）。
    """
    if frames["labels"]:
        # 題（ax.set_title(loc="right")）にはしない: 隠して描くと matplotlib が題の位置を動かしてしまう
        label = ax.annotate(
            "",
            xy=(1, 1),
            xycoords="axes fraction",
            xytext=(0, mpl.rcParams["axes.titlepad"]),
            textcoords="offset points",
            ha="right",
            va="baseline",
            fontsize=mpl.rcParams["axes.titlesize"],
        )
        label.set_in_layout(False)
        widths = {}
        for s in dict.fromkeys(frames["labels"]):  # 字数でなく描いた幅で選ぶ（"1000" は "-0.5" より広い）
            label.set_text(s)
            widths[s] = label.get_window_extent().width
        label.set_text(max(widths, key=widths.get))
        frames["label"] = label


def colour_numbers(field, vmin: float, vmax: float, n: int) -> np.ndarray:
    """値 → 色の番号 + 0.5（float32。有限でない値は NaN か ±inf のまま）。gpufield に vmin = 0、vmax = n で渡すと、
    この番号の色で塗る（範囲の外は端の色）.

    番号の決め方は matplotlib の Normalize と Colormap が配列にする計算と同じ: 整数は float32 か float64 にし、引く・割る・
    n 倍の各段を配列の型で丸める（float64 の場を先に float32 にすると、大きな下駄の上の小さな変化が潰れる）。
    有限の値は、計算の途中で型の範囲を超えて inf になっても端の色（matplotlib が bad にするのは有限でない値だけ）。
    """
    a = np.asarray(field)
    t = np.array(a, dtype=a.dtype if a.dtype.kind == "f" else np.promote_types(a.dtype, np.float32))
    with np.errstate(all="ignore"):
        t -= np.float64(vmin)
        t /= np.float64(vmax) - np.float64(vmin)
        t *= n
        np.clip(t, -1, n, out=t, where=np.isfinite(a))
        np.floor(t, out=t)
    out = t.astype(np.float32)
    out += np.float32(0.5)
    return out


def write(fig, ax, frames: dict, out: Path, name: str) -> tuple[list[Path], dict]:
    """型が描き終えた図（最初のフレーム）から <name>.mp4 と <name>.png を作る。返り値 = (保存したファイル, figmeta に残す記録)."""
    opts, z, labels = frames["opts"], frames["z"], frames["labels"]
    meshes = [c for c in ax.collections if isinstance(c, QuadMesh)]
    if len(meshes) != 1:
        raise ValueError(f"[animate]: 動かす面（pcolormesh）が 1 枚の図だけを動かせます（{len(meshes)} 枚ありました）")
    mesh = meshes[0]
    cells = tuple(n - 1 for n in mesh.get_coordinates().shape[:2])
    if z[0].T.shape != cells:  # heatmap は z[i, j] を転置して描く（行 = y、列 = x）
        raise RuntimeError(f"フレームの形 {z[0].T.shape} が型の描いた面 {cells} と合いません")
    # 動画の大きさ（偶数の画素）に図を合わせる。文字と余白は図の大きさ（インチ）に対する比のまま
    w_in, h_in = fig.get_size_inches()
    width = 2 * round(int(opts["width"]) / 2)
    dpi = width / w_in
    height = 2 * round(h_in * dpi / 2)
    fig.set_dpi(dpi)
    fig.set_size_inches((width + 0.01) / dpi, (height + 0.01) / dpi)  # +0.01 px: 丸めで 1 画素欠けないように
    canvas = FigureCanvasAgg(fig)
    if labels and "label" not in frames:  # render を通らずに呼ばれたとき
        add_label(ax, frames)
    label = frames.get("label")
    if label is not None:
        label.set_in_layout(True)  # 文字の分の余白を取る
    canvas.draw()  # 配置を決める
    fig.set_layout_engine("none")  # 以後は配置を動かさない
    if label is not None:  # 場所は字数でなく描いた大きさで取る（"1000" は "-0.5" より広い）: 全部の文字の箱を合わせる
        renderer, shown, boxes = canvas.get_renderer(), label.get_text(), []
        for s in dict.fromkeys(labels):
            label.set_text(s)
            boxes.append(label.get_window_extent(renderer))
        label.set_text(shown)
        b = Bbox.union(boxes)
        x0, x1 = max(int(b.x0) - 2, 0), min(int(b.x1) + 3, width)
        y0, y1 = max(int(b.y0) - 2, 0), min(int(b.y1) + 3, height)
        rows, cols = slice(height - y1, height - y0), slice(x0, x1)  # 配列は上の行から
        label.set_visible(False)
    args = chrome_from_figure(fig, mesh)
    if (args["width"], args["height"]) != (width, height):
        raise RuntimeError(f"図の画素数 {args['width']}x{args['height']} が動画の {width}x{height} と合いません")
    vmin, vmax, ncolours = args["vmin"], args["vmax"], len(args["lut_rgba"])
    args.update(vmin=0.0, vmax=float(ncolours))  # 色の番号はこちらで決める（colour_numbers）
    try:
        comp = gpufield.FieldCompositor(**args)
    except Exception as exc:  # wgpu が無い・GPU が無い・ドライバの不具合でも、動画は作る
        print(f"[animate] CPU（numpy）で描きます。GPU で描けない理由: {exc}", file=sys.stderr)
        comp = gpufield.NumpyCompositor(**args)
    drawn_by = comp.adapter  # 途中で GPU が失敗すると comp.adapter は numpy に替わる: 替わったフレームも残す
    # フレームごとの文字は matplotlib が透明な画素の上に描き、フレームに重ねる（同じ書体・同じ位置）
    if label is not None:
        renderer = canvas.get_renderer()
        renderer.clear()
        clear = canvas.copy_from_bbox(Bbox.from_extents(x0, y0, x1, y1))
        label.set_visible(True)

    mp4, png = out / f"{name}.mp4", out / f"{name}.png"
    stem = tmp_sibling(out / name)  # 同じ名前の図を同時に作っても、書きかけは混ざらない
    tmp, tmp_png = Path(f"{stem}.mp4"), Path(f"{stem}.png")  # 拡張子で ffmpeg と imsave が形式を決める
    frame = np.empty((height, width, 4), np.uint8)
    t0 = time.perf_counter()
    try:
        with VideoWriter(tmp, width, height, opts["fps"], encoder=opts["encoder"]) as vw:
            for k in range(len(z)):
                comp.render(colour_numbers(z[k].T, vmin, vmax, ncolours), out=frame)
                if comp.adapter not in drawn_by:
                    drawn_by = f"{drawn_by} → {comp.adapter}（フレーム {k} から）"
                if label is not None:
                    canvas.restore_region(clear)
                    label.set_text(labels[k])
                    label.draw(renderer)
                    text = np.asarray(canvas.buffer_rgba())[rows, cols]
                    on = text[..., 3] > 0  # 文字の無い（透明な）画素は重ねても変わらない
                    region = frame[rows, cols, :3]
                    region[on] = gpufield.over(region[on], text[on])
                if k == 0:  # 最初のフレーム（動画に入る画素そのもの）
                    imsave(tmp_png, frame)
                vw.write(frame)
        replace_file(tmp, mp4)  # 動画を先に: 再生中で置き換えられなければ、3 つとも前のまま
        replace_file(tmp_png, png)
    finally:
        for p in (tmp, tmp_png):  # 途中で止まったら書きかけを残さない（消せなくても元のエラーを隠さない）
            with contextlib.suppress(OSError):
                p.unlink(missing_ok=True)
    info = {
        "frames": len(z),
        "fps": opts["fps"],
        "size_px": [width, height],
        "renderer": drawn_by,
        "encoder": vw.encoder,
        "seconds": round(time.perf_counter() - t0, 2),
    }
    return [mp4, png], info


def _u8(x):  # float の色 → uint8（Agg と同じ四捨五入）
    return np.floor(np.asarray(x, float) * 255 + 0.5).astype(np.uint8)


def _uniform_edges(edges, what):
    """等間隔でなければならないセルの端（画素）の、最初と最後."""
    if edges[0] == edges[-1]:
        raise ValueError(f"[animate]: 面のセルに {what} 方向の幅がありません（{what} が 1 点だけの格子は動かせません）")
    dev = float(np.abs(edges - np.linspace(edges[0], edges[-1], edges.size)).max())
    if not dev <= TOL_PX:
        raise ValueError(
            f"[animate]: 面のセルが {what} 方向に等間隔ではありません（等間隔からのずれ 最大 {dev:.3g} 画素。"
            "不等間隔の格子は動かせません。等間隔のつもりなら、座標が float32 などで丸められていないか確かめる）"
        )
    return float(edges[0]), float(edges[-1])


def chrome_from_figure(fig, mesh) -> dict:
    """面（mesh）を除いた図を描き、gpufield.FieldCompositor / NumpyCompositor に渡す引数を返す.

    mesh は等間隔の格子に ax.pcolormesh(x, y, C, shading="auto", vmin=..., vmax=...) で描いた QuadMesh（線形の軸、
    色は線形の Normalize、under・over の色を持たないカラーマップ）。lut_rgba はカラーマップの N 色。
    fig には Agg の canvas が付いていること。図は 2 回描かれ、終わったら元の状態に戻る。
    """
    ax = mesh.axes
    if type(mesh.norm) is not Normalize:
        raise ValueError(f"[animate]: 色の対応は線形だけです（{type(mesh.norm).__name__} は動かせません）")
    if (ax.get_xscale(), ax.get_yscale()) != ("linear", "linear"):
        raise ValueError("[animate]: 対数の軸は動かせません（options の logx・logy を外してください）")
    if mesh.get_clip_path() is not None or np.ndim(mesh.get_alpha()) != 0:
        raise ValueError("[animate]: 矩形でない切り抜きと、セルごとの透明度は動かせません")
    # 色: QuadMesh が Agg に渡す値（カラーマップの float RGBA）を、Agg と同じ丸めで 8 bit にする（整数で引くと表の n 番目）
    cmap, alpha = mesh.cmap, mesh.get_alpha()
    table = _u8(cmap(np.arange(cmap.N), alpha=alpha))
    for kind, outside, end in (("under", -1.0, 0), ("over", 2.0, -1)):
        if not np.array_equal(_u8(cmap(outside, alpha=alpha)), table[end]):
            raise ValueError(
                f"[animate]: カラーマップ {cmap.name!r} は {kind} の色（範囲の外の色）を持つので動かせません"
                "（under・over を持たないカラーマップにしてください）"
            )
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

    canvas = fig.canvas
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
    # 面の上の枠（線・帯・文字）は 1 枚の層にまとめて重ねる: 半透明のものどうしが重なる画素だけ、Agg と 1〜2 階調違うことがある
    chrome[top:bottom, left:right] = overlay[top:bottom, left:right]

    # セルの外側の端（出力の画素、左上が原点）。丸めない: 塗る側が画素の中心で値を読むことが、
    # Agg がセルの端を floor(端 + 0.5) に寄せることと同じになる
    corners = mesh.get_coordinates()
    px = mesh.get_transform().transform(corners.reshape(-1, 2)).reshape(corners.shape)
    if not (np.abs(px[..., 0] - px[0, :, 0]).max() <= TOL_PX and np.abs(px[..., 1] - px[:, :1, 1]).max() <= TOL_PX):
        raise ValueError("[animate]: 面が軸に平行な格子ではありません")
    x_first, x_last = _uniform_edges(px[0, :, 0], "x")
    y_first, y_last = _uniform_edges(height - px[:, 0, 1], "y")  # 行 0 は y_first にある

    return {
        "width": width,
        "height": height,
        "chrome_rgba": chrome,
        "background_rgb": tuple(int(v) for v in background),
        "extent_px": (x_first, y_first, x_last, y_last),
        "clip_px": (left, top, right, bottom),
        "lut_rgba": table,
        "bad_rgba": tuple(int(v) for v in _u8(cmap(np.nan, alpha=alpha))),
        "vmin": float(mesh.norm.vmin),
        "vmax": float(mesh.norm.vmax),
    }
