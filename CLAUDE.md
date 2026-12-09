# lab-standards（本体）を直すときの約束

このリポジトリの役目は 3 つだけ: **図の型**（`labkit fig`）、**開発ログ**（`labkit devlog`）、**run の記録**（`labkit run`・`Run`・`save`）。
複数の研究プロジェクトが使うので、既存の figspec・run の記録・開発ログがそのまま動くように直す。

## 守ること

1. **小さく保つ**。足す前に「図の型・開発ログ・run の記録のどれかに要るか」を問う。関門（何かを止める仕組み）・台帳・承認の類は足さない。
2. **`make test` を通してから commit する**（lint + テスト。図の型を足したら `tests/test_figures.py` の `SPECS` に例を足す）。
3. **既存の図を変えない既定値にする**。型に option を足すときは、いまの figspec から同じ図が出る値を既定にする。見た目の既定を意図して変えるときは、型の「見た目の決めごと」に理由を 1 行書く。
4. **互換を壊すとき**（figspec のキー・`labkit` の Python API・コマンド・run の記録の形を変える・消す）は、メジャー版を上げ、`docs/decisions/` に理由を、`CHANGELOG.md` に移行の手順を書く。

## ブランチと版

- **図の型の見た目の調整・型の追加・文書の直し**は main に直接 commit して push してよい（会話で決めたことをすぐ使い回すため）。
- **それ以外**（コマンド・API・run の記録・依存の変更）は `feat/<名前>` で作業し、`make test` の後に main へ fast-forward でマージする。
- **版を出すとき**: `CHANGELOG.md` の先頭に `## vX.Y.Z — YYYY-MM-DD` の節を書き、`src/labkit/_version.py` と `claude-plugin/.claude-plugin/plugin.json` の版をそろえる（テストが照合する）。
  `make test` → commit → `git tag vX.Y.Z` → `git push origin main --tags`。互換を保つ追加はマイナー、修正だけはパッチ、互換を壊す変更はメジャー。
  clone を直接参照しているプロジェクト（editable）には commit した時点で効く。タグは版を固定しているプロジェクト向け。

## どこを直すか

| 直したいこと | 場所 |
|---|---|
| 1 つの型の見た目・option | `src/labkit/figures/templates/<型>.py`（`defaults` と docstring） |
| 全部の図の見た目 | `src/labkit/figures/style.py` |
| どの型でも使う option（基準の線・凡例の位置など） | `src/labkit/figures/common.py` |
| 図の入出力・来歴（figmeta） | `src/labkit/figures/__init__.py` |
| アニメーション（`[animate]`。面を塗る GPU のシェーダー・動画の書き出し） | `src/labkit/figures/animate.py`・`gpufield.py`・`video.py` |
| 開発ログの雛形・自動ブロック | `src/labkit/devlog.py` |
| Claude への手順 | `claude-plugin/skills/*/SKILL.md`（反映は `/plugin marketplace update lab-standards`） |
