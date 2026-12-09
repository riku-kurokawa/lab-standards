"""プロジェクトのルートと lab.toml（任意の設定）の読み込み。既定値はここだけに書く."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from labkit._util import deep_merge, git

DEFAULTS: dict = {
    "lab": {"project": ""},
    "devlog": {"dir": "docs/devlog"},
    "fig": {"overlap": "warn"},  # 図の体裁の検査（文字・凡例の重なり、小さい文字）。"error" で保存しない
    "runs": {"hash_max_gb": 2.0},  # これより大きい入力・出力は sha256 を計算しない
}


def find_root(start: str | os.PathLike | None = None) -> Path:
    """プロジェクトのルート: 環境変数 LAB_PROJECT_ROOT → 上位の lab.toml のある場所 → git のルート → 今いる場所."""
    env = os.environ.get("LAB_PROJECT_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    p = Path(start or Path.cwd()).resolve()
    if p.is_file():
        p = p.parent
    for d in (p, *p.parents):
        if (d / "lab.toml").is_file():
            return d
    top = git(p, "rev-parse", "--show-toplevel") if p.is_dir() else None
    return Path(top).resolve() if top else p


def read_toml(path: str | os.PathLike) -> dict:
    """TOML を読む。文法エラーにはファイル名を付ける（tomllib の例外には位置しか無い）."""
    with open(path, "rb") as f:
        try:
            return tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{path}: TOML の文法エラー: {e}") from e


def load_lab(root: str | os.PathLike | None = None) -> dict:
    """lab.toml を既定値に重ねる（無ければ既定値だけ。知らない節はそのまま残し、labkit は使わない）."""
    r = Path(root) if root else find_root()
    f = r / "lab.toml"
    return deep_merge(DEFAULTS, read_toml(f)) if f.is_file() else deep_merge(DEFAULTS, {})
