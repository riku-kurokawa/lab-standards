---
name: new-experiment
description: 新しい実験・解析・シミュレーション・学習を実装して実行し、run として記録するときの手順（labkit を使うプロジェクト）。計算の関数 → テスト → 設定（entry）→ `labkit run` → 図 → 開発ログ。
---

# 実験を追加して実行する

1. **計算を関数として書く**: `src/<pkg>/<module>.py`。引数と戻り値で完結させ、ファイル I/O と描画を入れない（乱数は `rng` を引数で受け取る）。
2. **テストを書く**: `tests/test_<module>.py`。既知解・解析解・保存則・形状・境界値など、正しさを確かめられる性質を検証する。
3. **設定を書く**: `configs/experiments/<name>.toml`。入口は設定の `entry`（実験ごとの実行スクリプトは書かない）。
   ```toml
   extends = "../base.toml"                 # seed は base.toml に（meta.json に記録される）
   name = "<name>"
   entry = "<pkg>.experiments.<name>:run"   # src の関数 run(cfg) -> dict（step 付きの指標が要るなら run(cfg, run) で run.log_metric(..., step=)）
   inputs = ["data:processed/features.parquet"]   # 任意。来歴（sha256・生成元 run）に残す入力

   [prediction]                             # 任意。計算する前の予想。終了時に metrics と照合され hit / miss が meta.json に残る
   basis = "根拠（理論・桁の見積もり・既存の結果）"
   [[prediction.claims]]
   key = "rmse"
   range = [0.01, 0.03]                     # または point = 0.02, tol = 0.005

   [[pass]]                                 # 任意。事前に決めた合否。metrics の pass_N / pass_all に残る
   key = "rmse"
   max = 0.03

   [sweep]                                  # 任意。直積で回し、1 条件 1 行の results.parquet を保存する
   "filter.cutoff_hz" = [20, 50, 100]
   ```
   戻り値の dict は種類で保存先が決まる: 数値 → metrics、DataFrame → `<key>.parquet`、ndarray・配列の dict → `.h5`、str → ログ。後で引用したい量は数値で返す。
4. **実行する**: `labkit run configs/experiments/<name>.toml [key=value ...]` → `runs/<run_id>/`（meta.json・config.json・metrics.json・log.txt）。
   始める条件は無い。未コミットの変更があれば dirty と差分（dirty.patch）が記録に残る。commit 済みのコードで回したいのに作業の途中なら `labkit run --head <config>`。
5. **見る**: `labkit runs list`、`labkit runs show <id>`。異常終了で running のまま残った run は `labkit runs mark <id> --to failed --reason "..."`。
   自由記述の予想の判定は `labkit runs verdict <id> --say hit|miss|partial --note "..."`。run は消さず上書きもしない（直したら新しい run）。
6. **図を作る**: skill: make-figure。 7. **記録する**: skill: write-devlog（数値は `labkit cite`）。

コードから直接使う API: `from labkit import Run, runpath, log_metric, log_message, save, load, datapath, load_config`。
`save(path, data)` は `.h5`（配列の dict）と `.parquet`（表）を来歴のサイドカー（`<file>.meta.json`）つきで保存する。`data/raw/`（原本）には書かない。
