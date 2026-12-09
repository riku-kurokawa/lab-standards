"""比較の設定（[compare.<名>]）を entry が読むための小さな道具.

    [compare.design]
    [compare.design.common]          # 全腕で同じ条件
    dof = "PA"
    [compare.design.arms.ours]       # 腕ごとに変える条件
    method = "ours"
    [[compare.design.sweep]]         # 腕の自由パラメータの掃引。値ごとに run が metric を log_metric する
    arm = "ours"
    param = "lr"
    values = [0.01, 0.1, 1.0]
    metric = "gain_db_ours_lr{value}"
    direction = "max"

entry は `arm_conditions(cfg, "design")` で腕の条件を読み、掃引の後 `chosen(run, "design")` で最良の値を得る。
条件がそろっているかの検査（v2 の L027・comparisons.json）は v3.0.0 で無くした。
"""

from __future__ import annotations

import json
from typing import Any

from labkit._util import _json_default


def canonical(v: Any) -> str:
    """値の正準な文字列: numpy は Python の値に、整数値の浮動小数は整数に（TOML の 1 と 1.0 を同じ条件とみなす）."""

    def walk(x):
        if isinstance(x, float) and x.is_integer():
            return int(x)
        if isinstance(x, dict):
            return {k: walk(y) for k, y in x.items()}
        if isinstance(x, list):
            return [walk(y) for y in x]
        return x

    norm = walk(json.loads(json.dumps(v, default=_json_default)))
    return json.dumps(norm, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def arm_conditions(cfg: dict, name: str) -> dict[str, dict]:
    """腕ごとの条件 {腕: common ∪ 腕の表}."""
    c = (cfg.get("compare") or {})[name]
    return {a: {**(c.get("common") or {}), **t} for a, t in (c.get("arms") or {}).items()}


def chosen(run, name: str) -> dict[str, dict]:
    """掃引の最良 {腕: {param: 値}}。スコアは run に記録された指標から読む。腕の表に値が書いてあればそれを返す."""
    c = run.config["compare"][name]
    conds = arm_conditions(run.config, name)
    sweeps = c.get("sweep") or []
    out: dict[str, dict] = {}
    for s in [sweeps] if isinstance(sweeps, dict) else sweeps:
        scores = [run._last.get(s["metric"].format(value=v)) for v in s["values"]]
        if any(not isinstance(x, int | float) for x in scores):
            best = None  # まだ記録されていない値がある
        elif (fixed := conds[s["arm"]].get(s["param"])) is not None:
            best = fixed
        else:
            top = (max if s["direction"] == "max" else min)(scores)
            best = next(v for v, x in zip(s["values"], scores, strict=True) if x == top)
        out[s["arm"]] = {s["param"]: best}
    return out
