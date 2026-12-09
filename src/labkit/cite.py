"""run の数値を、出どころの分かる書式で文書に書く.

    labkit cite <run_id> snr_db --unit dB     →  12.35 dB [run:20261101-091500_example_0d3f5c2_a8c6:snr_db]

開発ログや原稿の数値は記憶や画面の写しではなく、この出力を貼る。CITE_RE と num_matches で、文書の数値を
runs/<id>/metrics.json と突き合わせる道具をプロジェクト側で作れる。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from labkit._util import read_json

RUN_ID_RE = re.compile(r"\b(\d{8}-\d{6}_[a-z0-9-]+_(?:[0-9a-f]{7}|nogit)_[0-9a-f]{4})\b")
# 引用: 数値 [単位] [run:<id>:<key>]。単位は数字で始まらず括弧・読点を含まない 1 語（m/s^2 可。無次元は "1"）。
# 符号は Unicode のマイナス（−）も受ける（文書に残りやすい）
CITE_RE = re.compile(
    r"(?P<num>[-+−]?\d+(?:\.\d+)?(?:[eE][-+−]?\d+)?)\s*(?P<unit>1|[^\s\[\]\d()（）、・,;:][^\s\[\]()（）、・,;:]{0,11})?\s*"
    r"\[run:(?P<run>[^:\]\s]+):(?P<key>[^\]\s]+)\]"
)


def run_index(root: Path) -> dict[str, dict]:
    """runs/ の {run_id: meta}（meta.json が無い・壊れている run は {} に "_dir" だけ）。"_dir" に run のパス."""
    from labkit.paths import runs_root

    base = runs_root(root)
    out: dict[str, dict] = {}
    for d in base.iterdir() if base.is_dir() else []:
        if not d.is_dir():
            continue
        try:
            meta = read_json(d / "meta.json") if (d / "meta.json").is_file() else {}
        except json.JSONDecodeError:
            meta = {}
        out[d.name] = {**meta, "_dir": d}
    return out


def num_matches(text: str, value) -> bool:
    """表示されている桁数で丸めて一致するか（"12.3" と 12.34 → True、"12.30" と 12.34 → False）。Unicode のマイナスも受ける."""
    text = text.replace("−", "-")
    try:
        shown, v = float(text), float(value)
    except (TypeError, ValueError):
        return False
    mant = text.lower().split("e")[0]
    digits = len(mant.split(".")[1]) if "." in mant else 0
    if "e" in text.lower():
        return float(format(v, f".{digits}e")) == shown
    return round(v, digits) == shown


def format_value(value, digits: int | None) -> str:
    v = float(value)
    return f"{v:.{digits}f}" if digits is not None else f"{v:.4g}"


def cite(run_id: str, key: str, digits: int | None = None, unit: str = "", root: Path | None = None) -> str:
    """run の指標を `値 [単位] [run:<run_id>:<key>]` の書式で返す."""
    from labkit.runs import find_run

    d = find_run(run_id, root)
    mf = d / "metrics.json"
    if not mf.is_file():
        raise FileNotFoundError(f"{d.name} に metrics.json がありません（run 完了後に生成される）")
    vals = read_json(mf)
    if key not in vals:
        raise ValueError(f"{d.name} の metrics.json に {key} がありません。あるキー: {', '.join(sorted(vals))}")
    return f"{format_value(vals[key], digits)}{(' ' + unit) if unit else ''} [run:{d.name}:{key}]"
