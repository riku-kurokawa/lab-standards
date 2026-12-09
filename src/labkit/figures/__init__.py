"""図を型から作る。入口は render()（CLI: labkit fig）だけ.

    labkit fig figspecs/sound_field.toml                    # データはプロジェクトのルートからの相対パス
    labkit fig figspecs/raw_signal.toml --run <run_id>      # データは runs/<run_id>/ の中、出力は runs/<run_id>/figures/
    labkit fig figspecs/x.toml --data out/case1 --out figures/case1

見た目は 3 段で決まる（下ほどその図だけの事情）:
    style.py              全部の図に共通（文字の大きさ・色・線の太さ・図の大きさ）
    templates/<型>.py      その型の既定値（defaults）と決めごと
    figspec の [options]   その図だけの指定

出力: <name>.pdf, <name>.png, <name>.figmeta.json（どの型・どの体裁・どのデータ（sha256）・どの commit で作ったか）
"""

from __future__ import annotations

import contextlib
import copy
import json
import sys
from pathlib import Path

from labkit._util import (
    git_info,
    labkit_source,
    now_iso,
    rel_or_abs,
    replace_file,
    sha256_file,
    tmp_sibling,
    write_json_atomic,
)
from labkit._version import __version__
from labkit.config import find_root, load_lab, read_toml
from labkit.figures import templates as _templates  # noqa: F401  型を登録する
from labkit.figures.common import REGISTRY, Context, color_range, get_array

PANELS = "panels"
PANELS_DOC = """panels — 複数パネル（(a)(b)… の見出しを付ける）.

layout = [行, 列]、[[panel]] に各パネルの template / data / labels / options を書く。
share = "x" | "y" | "both" で軸の範囲をそろえ、clim = "shared" でヒートマップの色の範囲をそろえる。

例:
    template = "panels"
    layout = [1, 2]
    size = "double"
    [[panel]]
    template = "timeseries"
    data = {file = "s.h5", x = "t", y = "x"}
    labels = {title = "signal", x = "Time [s]", y = "a.u."}
    [[panel]]
    template = "psd"
    data = {file = "s.h5", signal = "x", fs = 1000.0}

見た目の決めごと:
- パネルの見出しは左上に (a) と題の 1 つだけ（中央の題と二重にしない）。
- 軸をそろえたとき、内側のパネルの目盛りの文字と軸名は描かない（外側の 1 つだけ）。
"""
COMMON_KEYS = {
    "template",
    "name",
    "size",
    "data",
    "labels",
    "options",
    "description",
    "layout",
    "panel",
    "style",
    "share",
    "clim",
    "animate",
}
SHARE = {"x": ("all", False), "y": (False, "all"), "both": ("all", "all")}


def _validate(spec: dict, where: str) -> None:
    name = spec.get("template")
    if name == PANELS:
        return
    tpl = REGISTRY.get(name)
    if tpl is None:
        raise ValueError(f"{where}: template は {sorted([*REGISTRY, PANELS])} のいずれか（{name!r}）")
    missing = [k for k in tpl.required if k not in spec.get("data", {})]
    if missing:
        raise ValueError(f"{where}: [data] に {missing} が必要です（`labkit fig list {name}` に例）")


def load_spec(path: str | Path) -> dict:
    """figspec を読んで検査し、各型の既定値を [options] に入れた形で返す（figmeta にはこの形が残る）."""
    spec = read_toml(path)
    if unknown := set(spec) - COMMON_KEYS:
        raise ValueError(f"{path}: 未知のキー {sorted(unknown)}（使えるのは {sorted(COMMON_KEYS)}）")
    _validate(spec, str(path))
    if spec["template"] == PANELS:
        if not spec.get("panel"):
            raise ValueError(f"{path}: panels には [[panel]] が 1 つ以上必要です")
        for i, p in enumerate(spec["panel"]):
            if p.get("template") == PANELS:
                raise ValueError(f"{path}: panel の入れ子はできません")
            _validate(p, f"{path} panel[{i}]")
    if spec.get("share", "x") not in SHARE:
        raise ValueError(f"{path}: share は {sorted(SHARE)} のいずれか")
    if "clim" in spec and (spec["clim"] != "shared" or spec["template"] != PANELS):
        raise ValueError(f'{path}: clim は panels の "shared" だけ（範囲を決めるなら options.clim = [下, 上]）')
    spec.setdefault("name", Path(path).stem)
    for part in spec["panel"] if spec["template"] == PANELS else [spec]:
        part["options"] = {**copy.deepcopy(REGISTRY[part["template"]].defaults), **part.get("options", {})}
    return spec


def _shared_clim(spec: dict, ctx) -> None:
    """panels の clim = "shared": ヒートマップのパネルの色の範囲を全パネルの最小・最大（diverging は絶対値の最大）にそろえる."""
    import numpy as np

    hm = [p for p in spec["panel"] if p["template"] == "heatmap" and "clim" not in p["options"]]
    if not hm:
        return
    zs = [np.asarray(get_array(ctx.load(p["data"]["file"]), p["data"]["z"]), dtype=float) for p in hm]
    for kind in (True, False):
        group = [(p, z) for p, z in zip(hm, zs, strict=True) if bool(p["data"].get("diverging")) is kind]
        if not group:
            continue
        clim = color_range([z for _, z in group], diverging=kind)
        for p, _ in group:
            p["options"]["clim"] = clim


def _read(path: Path):
    """図のデータを読む: .h5 → {名前: 配列}、.parquet / .csv → DataFrame、.npz → {名前: 配列}、.jsonl → [dict]."""
    ext = path.suffix.lower()
    if not path.exists():
        raise FileNotFoundError(f"{path} がありません")
    if ext == ".csv":
        import pandas as pd

        return pd.read_csv(path)
    if ext == ".npz":
        import numpy as np

        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    if ext == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    from labkit import io

    return io.load(path)


def render(
    spec_path: str | Path,
    run_id: str | None = None,
    out_dir: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> list[Path]:
    """figspec から図を作り、保存したファイル（pdf, png。[animate] があれば mp4, png）を返す.

    [data] の file は、data_dir（--data。--run なら runs/<run_id>/）からの相対パス。どちらも無ければプロジェクトのルートから。
    "data:processed/x.parquet" は data/ の中。出力先は out_dir → runs/<run_id>/figures → <ルート>/figures。
    同じ名前の図を止め絵と動画で切り替えると、前の種類の出力（labkit が作った pdf か mp4）は消す。
    """
    from labkit.figures import layout, style
    from labkit.paths import datapath

    root = find_root()
    spec = load_spec(spec_path)
    run_dir = None
    if run_id:
        from labkit.runs import find_run

        run_dir = find_run(run_id, root)
    base = Path(data_dir) if data_dir else run_dir or root
    out = Path(out_dir) if out_dir else (run_dir / "figures" if run_dir else root / "figures")
    out.mkdir(parents=True, exist_ok=True)
    used: list[Path] = []

    def load(ref: str):
        if ref.startswith("data:"):
            stage, _, rest = ref[5:].partition("/")
            p = datapath(stage, rest, root=root)
        else:
            p = base / ref  # 絶対パスならそのまま
        used.append(p)
        return _read(p)

    kind = spec.get("style", "paper")
    style.apply(kind)
    import matplotlib.pyplot as plt

    ctx = Context(load=load)
    frames = None
    if spec["template"] == PANELS:
        rows, cols = spec.get("layout", [1, len(spec["panel"])])
        sx, sy = SHARE[spec["share"]] if "share" in spec else (False, False)
        fig, axes = plt.subplots(
            rows,
            cols,
            figsize=style.figsize(spec.get("size", "double")),
            squeeze=False,
            sharex=sx,
            sharey=sy,
            layout="constrained",
        )
        parts = list(zip(spec["panel"], axes.ravel(), strict=False))
        for ax in axes.ravel()[len(spec["panel"]) :]:
            ax.set_visible(False)
    else:
        fig, ax = plt.subplots(figsize=style.figsize(spec.get("size", "single")), layout="constrained")
        parts = [(spec, ax)]
    try:
        if "animate" in spec:  # 動画: 型は最初のフレームを描き、残りは animate が面だけを塗り替える
            from labkit.figures import animate

            ctx, frames = animate.prepare(spec, ctx, str(spec_path))
        if spec.get("clim") == "shared":
            _shared_clim(spec, ctx)
        for i, (sub, ax) in enumerate(parts):
            REGISTRY[sub["template"]].func(sub, ctx, ax)
            if len(parts) > 1:  # 見出しは左に (a) と題の 1 つだけ（中央の題と二重にしない）
                ax.set_title("")
                ax.set_title(f"({chr(97 + i)}) {sub.get('labels', {}).get('title', '')}".strip(), loc="left")
        if spec["template"] == PANELS and spec.get("share") in SHARE:
            for ax in axes.ravel():  # そろえた軸の内側の目盛りの文字と軸名は外側の 1 つだけ
                if ax.get_visible():
                    ax.label_outer()
    except KeyError as e:  # [data] のキー、配列名、列名の打ち間違い
        plt.close(fig)
        raise ValueError(
            f"{spec_path}: '{e.args[0] if e.args else e}' がありません（[data] の指定、またはデータの配列名・列名を確認）"
        ) from e
    except Exception:
        plt.close(fig)
        raise
    name = spec["name"]
    if frames is not None:  # フレームごとの文字（時刻）も体裁の検査に入れる（題との重なり）
        animate.add_label(parts[0][1], frames)
    issues = layout.problems(fig, style.fonts(kind)["min"])
    if issues:
        msg = f"{spec_path}: 図の体裁の問題 {len(issues)} 件:\n  " + "\n  ".join(issues)
        if load_lab(root)["fig"]["overlap"] == "error":
            plt.close(fig)
            raise ValueError(
                msg + '\n（size を大きく、ラベルを短く、legend_loc を変える。lab.toml の [fig] overlap = "error"）'
            )
        print(msg, file=sys.stderr)
    paths, anim = [], None
    try:
        if frames is not None:
            paths, anim = animate.write(fig, parts[0][1], frames, out, name)
        else:
            for ext in ("pdf", "png"):
                p, tmp = out / f"{name}.{ext}", Path(f"{tmp_sibling(out / name)}.{ext}")
                try:
                    fig.savefig(
                        tmp, format=ext, metadata={"Creator": f"labkit {__version__}"} if ext == "pdf" else None
                    )
                    replace_file(tmp, p)
                finally:
                    with contextlib.suppress(OSError):  # 置き換えられなかったら書きかけを残さない
                        tmp.unlink(missing_ok=True)
                paths.append(p)
    finally:
        plt.close(fig)
    meta = out / f"{name}.figmeta.json"
    try:  # 止め絵と動画を切り替えたら、前の figmeta が記す前の種類の出力（labkit が作った pdf か mp4）を消す
        was_anim = "animate" in json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):  # 無い・壊れている・表でない
        was_anim = None
    stale = out / f"{name}.{'pdf' if anim else 'mp4'}"
    if was_anim is not None and was_anim != bool(anim) and stale.exists():
        try:
            stale.unlink()
            print(f"{spec_path}: 前の {stale.name} を消しました（止め絵と動画を切り替えたため）", file=sys.stderr)
        except OSError:  # 開いているプログラムがある: 新しい図と figmeta はそのまま残す
            print(
                f"{spec_path}: 前の {stale.name} を消せませんでした（開いているプログラムを閉じて、手で消す）",
                file=sys.stderr,
            )
    write_json_atomic(
        meta,
        {
            "template": spec["template"],
            "spec_file": rel_or_abs(Path(spec_path), root),
            "spec": spec,  # 型の既定値を入れた後の形（型を後で変えても、この図の体裁が分かる）
            "run_id": run_dir.name if run_dir else None,
            "git": git_info(root),
            "data": [{"path": rel_or_abs(p, root), "sha256": sha256_file(p)} for p in dict.fromkeys(used)],
            "created": now_iso(),
            "labkit_version": __version__,
            "labkit_source": labkit_source(),
            "layout_issues": issues,
            **({"animate": anim} if anim else {}),
        },
    )
    return paths


def list_templates(name: str | None = None) -> str:
    """型の一覧（name を渡すと、その型の説明・例・決めごと・既定値・ファイルの場所）."""
    docs = {t.name: t.doc for t in REGISTRY.values()} | {PANELS: PANELS_DOC}
    here = Path(__file__).resolve().parent
    if name is None:
        lines = [f"図の型（{here / 'templates'}）。詳しくは `labkit fig list <型>`", ""]
        for n in sorted(docs):
            t = REGISTRY.get(n)
            first = docs[n].strip().splitlines()[0].split("—", 1)[-1].strip()
            lines.append(f"{n:15s} {first}" + (f"  [data: {', '.join(t.required)}]" if t and t.required else ""))
        return "\n".join(lines)
    if name not in docs:
        raise ValueError(f"型 {name!r} はありません（{sorted(docs)}）")
    out = [docs[name].strip(), ""]
    if name in REGISTRY:
        t = REGISTRY[name]
        out += [
            f"必須の [data]: {t.required}",
            f"見た目の既定値（[options] で上書き）: {json.dumps(t.defaults, ensure_ascii=False)}",
            f"ファイル: {here / 'templates' / (name + '.py')}",
        ]
    else:
        out.append(f"ファイル: {here / '__init__.py'}（render が直接扱う）")
    return "\n".join(out)
