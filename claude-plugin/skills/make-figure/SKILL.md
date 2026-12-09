---
name: make-figure
description: 図・グラフ・プロットを作る・直す・見た目を調整するときの手順（labkit を使うプロジェクト）。figspec（TOML）を書いて `labkit fig` で図の型から作る。会話で決めた見た目（文字の大きさ・配置・色・表示の仕方）は型に書き戻して、次の図から使い回す。合う型が無いときの足し方も含む。
---

# 図を型から作り、型を育てる

図は matplotlib を直接書かず、**図の型**（ヒートマップ・箱ひげ図・時系列 …）に figspec（データと軸の名前）を渡して作る。
型は lab-standards 本体にあり、どのプロジェクトでも同じ見た目になる。見た目を直したら型に書き戻すので、同じ注文を 2 度しなくて済む。

## 作る

1. **型を選ぶ**: `labkit fig list`（一覧と型の置き場所）、`labkit fig list heatmap`（その型の説明・figspec の例・見た目の決めごと・既定値）。
   いまある型: timeseries, band（平均 ± 帯）, spectrogram, psd, learning_curve, errorbar, bar, scatter, heatmap, histogram, boxplot, convergence, panels（複数パネル）。
2. **データを用意する**: HDF5（`.h5`: 配列）、Parquet・CSV（表）、npz。集計は図の前に済ませて保存しておく（型の中で計算しない）。
3. **figspec を書く**: `figspecs/<name>.toml`
   ```toml
   template = "heatmap"
   name = "sound_field"            # 出力ファイル名（省くと figspec の名前）
   size = "single"                 # single | onehalf | double | square | slide | [幅, 高さ]（inch）
   style = "paper"                 # paper（論文の実寸、8 pt）| slide（発表、16 pt）
   description = "図の意図"

   [data]
   file = "field.h5"               # --run / --data の場所からの相対パス（無ければプロジェクトのルートから）。data/ の中は "data:processed/x.parquet"
   z = "p"
   x = "x_mm"
   y = "y_mm"

   [labels]                        # 物理量と単位を書く
   x = "x [mm]"
   y = "y [mm]"
   colorbar = "Sound pressure [Pa]"

   [options]                       # この図だけの指定。どの型でも: xlim, ylim, logx, logy, grid, aspect, legend, legend_loc, hlines, vspan, notes
   clim = [0.0, 1.2]
   ```
   複数パネルは `template = "panels"` と `[[panel]]`（`labkit fig list panels`）。比べる図は `share = "both"`・`clim = "shared"` で物差しをそろえる。
4. **出力する**: `labkit fig figspecs/<name>.toml [--run <run_id> | --data <dir>] [--out <dir>]`
   → `<name>.pdf`、`<name>.png`、`<name>.figmeta.json`（使った型・体裁・データの sha256・commit）。出力先は `--out` → `runs/<run_id>/figures/` → `figures/`。
   **動く図（音場の時間変化など）**: heatmap の `z` を 3 次元 `z[フレーム, i, j]` にして `[animate]`（`fps`、任意で `t`・`label`）を足すと、
   `<name>.mp4` と最初のフレームの `<name>.png` ができる（`labkit fig list heatmap` に例）。枠・文字・カラーバーは止め絵と同じ型のまま、
   面だけを GPU で塗る（GPU が無ければ CPU で同じ絵になる）。要るもの: extra `gpu`（wgpu と ffmpeg。依存に `labkit[gpu]` と書く）。
   確かめるときは png（動画に入る最初のフレームそのもの）を開く。色の範囲は全フレームで共通になる（`options.clim` で指定もできる）。
5. **見て確かめる**: png を Read で開く。文字や凡例の重なり・小さすぎる文字は `labkit fig` が知らせる（凡例が重なるなら `legend_loc = "outside"` か `"direct"`）。

## 見た目を直したら、どこに書くか

会話で「文字をもう少し大きく」「カラーバーは下に」「箱の色を薄く」と決めたら、**決めたことが当てはまる範囲**で書く場所を選ぶ。

| 当てはまる範囲 | 書く場所 |
|---|---|
| この図だけ（このデータの範囲・注記・この図の大きさ） | figspec の `[options]`・`[labels]`・`size` |
| この型の図ならいつも（「ヒートマップは…」「箱ひげ図は…」） | 本体の `src/labkit/figures/templates/<型>.py` の `defaults` と docstring の「見た目の決めごと」 |
| どの図でも（文字の大きさ・色の並び・線の太さ・図の大きさ） | 本体の `src/labkit/figures/style.py` |

- 「次からも」「いつも」と言われた、同じ直しが 2 回目、好み・読みやすさの話 → 型か共通に書く。迷ったら型に書く（図だけに残すと次の図でまた同じ注文になる）。
- 既定値を変えるだけでなく、**なぜそう決めたかを 1 行**「見た目の決めごと」に足す（例: `- カラーバーは下。横長のパネルを並べると右では図が狭くなる`）。
- いまの型で表せない見た目（新しい option）は、型のファイルに option を足して `defaults` に既定値を書く。既存の figspec の図が変わらない既定値にする。

## 型を直す・足す手順

1. `labkit fig list <型>` の末尾の「ファイル:」が型の場所。本体の clone（git 管理下）ならそのまま編集できる。
   プロジェクトの `.venv` の中（タグで入れた写し）なら、本体の clone を直し、プロジェクトの依存を clone に向ける（`uv add --editable ../lab-standards`）か版を上げる。
2. 編集 → プロジェクトで図を作り直して png を確かめる → 本体で `make test`。
3. 本体で commit して push する（メッセージに何をなぜ変えたか）。開発ログに 1 行残す。
4. **新しい型**: `templates/` の近い型を写して `<名前>.py` を作る（docstring の 1 行目・例・決めごと、`@template(名前, required=[...], defaults={...})`、`draw(spec, ctx, ax)`）。
   部品は `common.py`（`set_labels`・`apply_options`・`add_legend`・`add_colorbar`・`get_array`・`get_column`）を使い、`tests/test_figures.py` の `SPECS` に例を 1 つ足す。
