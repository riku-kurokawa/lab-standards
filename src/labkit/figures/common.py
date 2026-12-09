"""図の型の登録と、どの型でも使う部品（軸ラベル・共通の options・凡例・基準の線）.

型は templates/<名前>.py に 1 つずつ置く。各ファイルが持つもの:
    冒頭の docstring   何を描くか・figspec の例・「見た目の決めごと」（会話で決めたことを足していく）
    defaults          その型の見た目の既定値。figspec の [options] が上書きする
    draw(spec, ctx, ax)  渡された軸に描く（spec["options"] には既定値が入った状態で渡る）

どの型でも使える [options]:
    xlim, ylim, logx, logy, grid, aspect
    legend（系列が 1 本でも凡例を出す）, legend_loc（"best" など matplotlib の位置 | "outside" 軸の外 | "direct" 線の横に名前）
    hlines = [{y = 8.75, label = "実測", series = 0}]   基準の横線（公表値・予想・既存手法）。名前は線の右端の上
    vspan  = {x = [0.13, 0.24], label = "文献の幅"}      横軸の範囲の帯
    notes  = [{text = "+35 %", xy = [0.17, 5.05], at = [0.2, 1.5]}]   注記（at があれば xy から線を引く）
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from labkit.figures.style import OKABE_ITO


@dataclass
class Template:
    name: str
    func: Callable
    required: list[str]  # [data] に必須のキー
    defaults: dict = field(default_factory=dict)  # 見た目の既定値（[options] が上書きする）
    doc: str = ""  # 型のファイルの docstring

    @property
    def summary(self) -> str:
        first = self.doc.strip().splitlines()[0] if self.doc.strip() else ""
        return first.split("—", 1)[-1].strip().rstrip(".")


REGISTRY: dict[str, Template] = {}


def template(name: str, required: list[str], defaults: dict | None = None):
    def deco(func):
        doc = sys.modules[func.__module__].__doc__ or ""
        REGISTRY[name] = Template(name, func, required, dict(defaults or {}), doc)
        return func

    return deco


@dataclass
class Context:
    load: Callable[[str], Any]  # [data] の file → 読み込んだデータ（HDF5・npz は dict、Parquet・CSV は DataFrame）


# ---------- 軸ラベルと共通の options ----------
def set_labels(ax, spec, default_x="", default_y=""):
    lab = spec.get("labels", {})
    ax.set_xlabel(lab.get("x", default_x))
    ax.set_ylabel(lab.get("y", default_y))
    if lab.get("title"):
        ax.set_title(lab["title"])


def apply_options(ax, spec):
    opt = spec.get("options", {})
    if "xlim" in opt:
        ax.set_xlim(*opt["xlim"])
    if "ylim" in opt:
        ax.set_ylim(*opt["ylim"])
    if opt.get("logx"):
        ax.set_xscale("log")
    if opt.get("logy"):
        ax.set_yscale("log")
    if opt.get("grid"):
        ax.grid(True, linewidth=0.3, alpha=0.5)
    if opt.get("aspect"):
        ax.set_aspect(opt["aspect"])
    add_reference(ax, opt)


def _series_color(ref: dict, default: str) -> str:
    """series = 0 なら 1 本目の系列と同じ色（その系列の基準だと分かる）."""
    return OKABE_ITO[int(ref["series"]) % len(OKABE_ITO)] if "series" in ref else default


def add_reference(ax, opt: dict) -> None:
    """比べる相手と、見てほしい所を同じ図に入れる（hlines・vspan・notes）."""
    size = ax.xaxis.label.get_size()
    for ref in opt.get("hlines", []):
        c = _series_color(ref, "0.35")
        ax.axhline(float(ref["y"]), color=c, linestyle="--", linewidth=0.8 * ax.spines["left"].get_linewidth() / 0.6)
        if ref.get("label"):
            ax.annotate(
                str(ref["label"]),
                xy=(1.0, float(ref["y"])),
                xycoords=("axes fraction", "data"),
                xytext=(-2, 2),
                textcoords="offset points",
                ha="right",
                va="bottom",
                color=c,
                fontsize=size,
            )
    if span := opt.get("vspan"):
        x0, x1 = span["x"]
        ax.axvspan(float(x0), float(x1), color="0.5", alpha=0.12, linewidth=0)
        if span.get("label"):
            ax.annotate(
                str(span["label"]),
                xy=((float(x0) + float(x1)) / 2, 1.0),
                xycoords=("data", "axes fraction"),
                xytext=(0, -2),
                textcoords="offset points",
                ha="center",
                va="top",
                color="0.4",
                fontsize=size,
            )
    for note in opt.get("notes", []):
        at = note.get("at")
        ax.annotate(
            str(note["text"]),
            xy=tuple(note["xy"]),
            xytext=tuple(at) if at else (3, 3),
            textcoords="data" if at else "offset points",
            arrowprops={"arrowstyle": "-", "color": "0.4", "linewidth": 0.6} if at else None,
            fontsize=size,
        )


# ---------- 凡例 ----------
def _direct_labels(ax) -> bool:
    """系列の名前を、凡例ではなく線の右端の横（軸の外）に、線と同じ色で書く。線の無い図では False."""
    done = False
    for h, name in zip(*ax.get_legend_handles_labels(), strict=False):
        line = h.lines[0] if hasattr(h, "lines") else h
        if not hasattr(line, "get_ydata"):
            continue
        y = np.asarray(line.get_ydata(), dtype=float)
        y = y[np.isfinite(y)]
        if not len(y):
            continue
        ax.annotate(
            name,
            xy=(1.0, y[-1]),
            xycoords=("axes fraction", "data"),
            xytext=(4, 0),
            textcoords="offset points",
            ha="left",
            va="center",
            color=line.get_color(),
            fontsize=ax.xaxis.label.get_size(),
        )
        done = True
    return done


def add_legend(ax, spec, n):
    """系列が 2 本以上（または options.legend）なら凡例を出す。位置は options.legend_loc."""
    opt = spec.get("options", {})
    if n > 1 or opt.get("legend"):
        loc = opt.get("legend_loc", "best")
        if loc == "direct" and _direct_labels(ax):
            return
        if loc == "direct":
            loc = "best"
        if loc == "outside":  # データと重ならないよう軸の外（右）に置く
            ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), borderaxespad=0.0)
        else:
            ax.legend(loc=loc)


def add_colorbar(ax, mappable, spec, default):
    cb = ax.figure.colorbar(mappable, ax=ax)
    cb.set_label(spec.get("labels", {}).get("colorbar", default))


def color_range(arrays, diverging=False) -> list[float]:
    """いくつかの配列に共通の色の範囲: 有限な値の最小・最大（diverging なら 0 を中心に絶対値の最大）。有限な値が無ければ [0, 0].

    配列を 1 つずつ（3 次元の配列ならフレームごとに）見るので、大きな配列の写しを作らない。
    """
    lo, hi = np.inf, -np.inf
    for a in arrays:
        finite = a[np.isfinite(a)]
        if finite.size:
            lo, hi = min(lo, float(finite.min())), max(hi, float(finite.max()))
    if lo > hi:
        return [0.0, 0.0]
    lim = max(abs(lo), abs(hi))
    return [-lim, lim] if diverging else [lo, hi]


# ---------- データの取り出し ----------
def get_array(d: dict, key: str):
    """{名前: 配列} から配列を取る（"grp/x" で階層）."""
    node = d
    for part in key.split("/"):
        try:
            node = node[part]
        except KeyError:
            raise KeyError(f"{key}（ある名前: {sorted(node)}）") from None
    return np.asarray(node)


def get_column(data, key: str):
    """表（列名）でも配列の dict（配列名）でも 1 次元配列を返す."""
    return np.asarray(data[key]) if hasattr(data, "columns") else get_array(data, key)


def as_list(v) -> list:
    return v if isinstance(v, list) else [v]


def split_groups(df, hue):
    """hue 列の値ごとに分ける（hue が無ければ全体を 1 群）."""
    return [(None, df)] if not hue else list(df.groupby(hue, sort=True))


def mean_and_error(df, x, y, err):
    """x の値ごとの y の平均と誤差（err = sd | se | ci95）."""
    agg = df.groupby(x, sort=False)[y].agg(["mean", "std", "count"])
    se = agg["std"] / np.sqrt(agg["count"])
    return agg["mean"], {"sd": agg["std"], "se": se, "ci95": 1.96 * se}[err]
