"""learning_curve — 指標を step に対して描く（学習曲線・収束履歴）.

run の metrics.jsonl（1 行 1 記録: {"key", "value", "step"}）から、指定した key を描く。`--run <id>` か `--data <dir>` で
metrics.jsonl のある場所を渡す（別の名前なら data.file）。

例:
    template = "learning_curve"
    [data]
    metrics = ["train_loss", "val_loss"]

見た目の決めごと:
- 凡例の名前は指標の key そのまま。
"""

from labkit.figures.common import add_legend, apply_options, as_list, set_labels, template


@template("learning_curve", required=["metrics"])
def draw(spec, ctx, ax):
    d = spec["data"]
    rows = ctx.load(d.get("file", "metrics.jsonl"))
    keys = as_list(d["metrics"])
    for k in keys:
        pts = [(r["step"], r["value"]) for r in rows if r["key"] == k and r["step"] is not None]
        if not pts:
            raise ValueError(f"metrics.jsonl に step 付きの {k!r} がありません")
        s, v = zip(*sorted(pts), strict=True)
        ax.plot(s, v, label=k)
    set_labels(ax, spec, "Step", "Value")
    apply_options(ax, spec)
    add_legend(ax, spec, len(keys))
