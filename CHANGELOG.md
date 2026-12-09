# 変更履歴

v2.6.1 以前の履歴はタグ `v2.6.1` の `CHANGELOG.md` にある。

## v3.1.2 — 2026-12-10

**アニメーションの直し**。v3.1.0 の `[animate]` を深く見直して確かめられた誤り 25 件を直した。止め絵（pdf・png）の画素は変わらない。
上げるときは tag を `v3.1.2` に書き換えて `uv sync`。

v3.1.0・v3.1.1 で通っていた `[animate]` の figspec のうち、次のものは断るようになる（どれも壊れた動画か、意図と違う動画になっていた）:
`{}` の無い `label`（毎フレーム同じ文字になる。変わらない文字は `[labels] title` に書く）、`width` が 320 未満か数でない（`"640"` など）、
`fps` が数でない、`axis` が整数でない、`encoder` が文字列でない、`options.clim` に有限でない値がある、`t` が 2 次元。

動画の画素が変わるもの（matplotlib が描く画素と同じになる向き）:

- 色の番号を、データの型のまま matplotlib と同じ段で決める。これまでは先に float32 にしていたので、float64 の大きな下駄の上の小さな変化
  （絶対圧など）が数色に潰れ、色の区切りのすぐ近くの値は 1 色ずれることがあった。1 フレームの手間は 400×400 の場で約 0.4 ms、2000×2000 で約 20 ms 増える。
  範囲から大きく外れた有限の値（埋め値の 9.97e36 など）は、matplotlib と同じく端の色で塗る。
- `options.clim = []` は、止め絵と同じく書いていないとみなす（これまでは動画だけエラーになった）。
- 256 色でないカラーマップ（`tab10`・`twilight` など）を、そのカラーマップの色の数のまま塗る（これまでは 256 色に引き直していた）。
- フレームごとの文字の場所を、字数でなく描いた幅で取る（`-0.5` と同じ字数の `1000` の端が欠けていた）。
- `label` を省いたときの文字: 整数の `t` はそのまま（`1e+06` でなく `1000000`）、小数は有効数字 6 桁で、違う値が同じ文字になるなら桁を増やす。
  HDF5 の文字列の `t` は `b'…'` でなくそのまま出す。

これまで断っていたもの・黙って違う絵にしていたもの:

- float32 で丸められた等間隔の座標を「等間隔ではありません」と断っていた: 等間隔からのずれが 0.5 画素未満なら等間隔として塗る
  （セルの境界が 1 画素ずれることがある）。断るときはずれの大きさを出す。
- under・over の色を持つカラーマップは、範囲の外を端の色で塗って警告だけ出していた: 名指しで断る。
- 対数の軸でセルの端が 0 以下になると、GPU のせいにした後に内部の英語のエラーになっていた: 「対数の軸は動かせません」と断る。
- `diverging` の `options.clim` を [上, 下] の順に書くと、止め絵は描けるのに動画は断っていた: 型が描く範囲で調べる。
  自分で書いた `clim` の誤りを「値が一定か、全部 NaN」と言わない。

入力の誤りを、GPU や ffmpeg を始める前に 1 行のエラーにする:

- `[animate]` の値を調べる: `axis`（0, 1, 2）、`width`（320 以上）、`fps`（正の数）、`label`・`t`（文字列）、`[animate]` が表であること、
  `t` が 1 次元であること、`z` が空でないこと。
- `label` に値を入れられないとき（`{t}`、小数に `{:d}` など）は figspec と label を名指しする。`%` の書式は `{}` を使うよう知らせる。
- panels でない図に `clim = "shared"` を書くと「'panel' がありません」と言っていた: 「clim は panels の "shared" だけ」と言う。

出力のファイル:

- フレームごとの文字が題に重なると、止め絵と同じく図の体裁の検査が知らせる（`overlap = "error"` なら作らない）。これまでは検査の後に文字を置いていた。
- 同じ名前の図を止め絵と動画で切り替えると、labkit が前に作った種類の出力（pdf か mp4）を消す。前の figmeta が記すものだけで、手で置いたものは消さない。
- 出力を開いているプログラム（PDF の表示・動画の再生）があって置き換えられないときは、そう伝える。動画を先に置き換えるので、再生中なら 3 つとも前のまま。
  書きかけ（`.<name>.tmp-…`）は止め絵でも残さない。書きかけの名前には実行ごとの印を付けるので、同じ名前の図を同時に作っても壊れた動画にならない。
- 動画を書いている途中で止めたとき（Ctrl+C など）、その例外のまま上がる（「ffmpeg が失敗しました（終了コード 255）」に替わらない）。

GPU と NVENC:

- 場が GPU のテクスチャの上限を超えるときや、最初のフレームの準備で GPU が失敗したときも、numpy で描き続ける（これまではエラー）。
  途中で替わったら figmeta の `renderer` に「→ numpy (CPU)（フレーム k から）」と残す。
- 色の範囲が極端に小さくても（|clim| がおよそ 1e-30 未満）、色の番号を CPU で決めるので GPU でも matplotlib と同じ色になる。
  `gpufield.FieldCompositor` を直接使うときは、色の境界が float32 の非正規数に掛かる範囲を断る（GPU は非正規数を 0 とみなしてよい）。
- h264_nvenc が使えないとき、ffmpeg が言う理由を出す。

開発ログ: 未コミットのファイルを最上位のディレクトリでまとめても 10 個より多ければ、件数の多い順に 10 個と「ほか N 件」にする。

内部（README・figspec には出ていないもの）: `labkit.figures.gpufield` の `lut_rgba` は (N, 4)（N 色）を受け付ける。
`labkit.figures.animate` に `colour_numbers`・`add_label` を足した。

## v3.1.1 — 2026-12-10

**アニメーションの整理**。互換を保つ修正で、動画・png・figmeta は v3.1.0 と同じ画素・同じ値になる
（9 つの figspec の全 42 フレームを GPU と numpy の両方で照合した）。上げるときは tag を `v3.1.1` に書き換えて `uv sync`。

- `[animate]` の配列名（`[data] z`・`[animate] t`）の打ち間違いが、止め絵と同じ 1 行のエラー（`'pp（ある名前: …）' がありません…`）になる。
  これまでは KeyError のトレースバックだった。panels に `[animate]` を書いたときのエラーの文面も、ほかの型と同じものにした。
- データのファイルを 1 回だけ読む（これまで 2 回）。色の範囲はフレームごとに見て、全フレームの写しを作らない。
  色の範囲の決め方は panels の `clim = "shared"` と同じ関数（`labkit.figures.common.color_range`）にした。
- GPU で描けないときの知らせに、描けない理由を出す。
- 内部の整理（README・figspec には出ていないもの）: `labkit.figures.gpufield` の使っていなかった `interpolation="bilinear"` の経路・
  `flip_y`（`extent_px` の順で表す）・`adapter_summary()`・`last_timing`、`labkit.figures.video.VideoWriter` の奇数の大きさの詰め物・
  `extra_args`・時間の属性を除いた。`nvenc_works` の引数は `(exe, width, height, fps)` になった。

## v3.1.0 — 2026-12-10

**アニメーション（`[animate]`）: 面を GPU で塗る**（`docs/decisions/0004-gpu-animation.md`）。互換を保つ追加で、既存の figspec からは今までと同じ図が出る。

- heatmap の figspec に `[animate]` を足し、`z` を 3 次元 `z[フレーム, i, j]` にすると、`<name>.mp4`（H.264）と `<name>.png`（最初のフレーム）ができる。
  キー: `fps`（既定 30）、`width`（横の画素数、既定 1920）、`t`（フレームごとの値の配列）、`label`（軸の右上に出す書式）、`axis`（フレームの軸、既定 0）、
  `encoder`（`"libx264"` 既定 | `"h264_nvenc"`）。
- 軸・目盛り・カラーバー・文字は型が matplotlib で 1 回だけ描き、面だけを wgpu のシェーダーで塗る。画素は matplotlib が描いたときと同じ。
  GPU が無ければ同じ式の numpy で描く。色の範囲は全フレームで共通にする。figmeta の `animate` にフレーム数・大きさ・描いた所・圧縮の方法が残る。
- 速さの実測（1920×1080。CPU 100 % 使用中の機械）: 面を塗るだけで matplotlib 約 5 枚/秒 → GPU 約 128 枚/秒、動画ができるまでで 約 2.4 → 約 23 枚/秒。
- 入れ方: extra `gpu`（wgpu・imageio-ffmpeg）。`uv add "labkit[gpu] @ git+https://github.com/riku-kurokawa/lab-standards@v3.1.0"`、
  clone を参照しているなら `uv add --editable "../lab-standards[gpu]"`。入れなくても止め絵は今までどおり作れる。
- `labkit devlog`: 未コミットのファイルが 10 件を超えたら、最上位のディレクトリごとの件数にまとめる（自動ブロックが長くなりすぎない）。

## v3.0.0 — 2026-12-09

**図の型・開発ログ・run の記録だけにする**（`docs/decisions/0003-figures-and-devlog.md`）。関門・台帳・自律運用の仕組みと雛形を無くし、
labkit を約 9,200 行から約 3,100 行に、リポジトリ全体を約 16,500 行から約 4,300 行にした。互換を壊す変更。

### 残したもの

- `labkit fig`（図の型）、`labkit devlog`・`labkit cite`（開発ログ）、`labkit run [--head]`・`labkit runs list|show|mark|verdict`（run の記録）。
- Python API: `Run`・`runpath`・`log_metric`・`log_message`・`add_input`・`current_run`・`save`・`load`・`load_meta`・`writer`・`datapath`・`runs_root`・
  `load_config`・`find_root`・`load_lab`・`fig`・`cite`、`labkit.runs` の `find_run`・`list_runs`・`mark_run`・`check_pass`・`check_prediction`、
  `labkit.io.load_attrs`、`labkit.runner.save_result`、`labkit.compare` の `arm_conditions`・`canonical`・`chosen`。
- 設定の `entry`・`inputs`・`[sweep]`・`[[pass]]`・`[prediction]`、run の meta.json の形、figspec のキーと 13 の型、開発ログの書式。
- skills: `make-figure`・`write-devlog`・`new-experiment`。

### 変えたこと

- **図の型は 1 ファイル 1 つ**（`src/labkit/figures/templates/<型>.py`）。型ごとの見た目の既定値（`defaults`）を figspec の `[options]` が上書きする。
  既定値にした値: scatter の `marker_size`・`alpha`、boxplot の `median_label`・`median_fontsize`・`box_alpha`、bar の `bar_fill`、band の `band_alpha`、
  heatmap・spectrogram の `cmap`（heatmap は `cmap_diverging` も）、errorbar・bar の `capsize`、histogram の `histtype`。既存の figspec からは同じ図が出る。
- `labkit fig list <型>` がその型の説明・例・見た目の決めごと・既定値・ファイルの場所を出す。`labkit fig` は figspec を複数受け取る。
- 図のデータは `--data <dir>` の場所から、`--run` も `--data` も無ければプロジェクトのルートから読む。`.csv`・`.npz` も読める。絶対パスも書ける。
  `--run` 無しの出力先は `scratch/figures` から `figures/` に変わった。figmeta の `spec` は型の既定値を入れた後の形で、`labkit_source` が加わった。
- `labkit devlog` の自動ブロックは commit・未コミットのファイル・今日の run だけ（コード量と拍の欄は無い）。書かれていない欄を知らせる（止めない）。
- `lab.toml` は任意。無ければ git のルートがプロジェクトのルート。使う節は `[devlog] dir`・`[fig] overlap`・`[runs] hash_max_gb` だけで、ほかの節は無視する。
- パッケージの場所が `labkit/python/` からリポジトリの直下に変わった。版は `src/labkit/_version.py` と plugin.json の 2 か所。

### 無くしたもの

- plugin の hooks（SessionStart・PreToolUse・Stop）と agent（lab-reviewer・candor-check）。何も止めず、何も注入しない。
- copier の雛形（`template/`・`copier.yml`）と `labkit standards link|unlink|template|status`。
- `labkit check`（L001〜L050）、`claim`、`main`、`seed`、`beat`、`digest`、`post`、`view`、`note`、`queue`、`flow`、`review`、`lit`、`adr`、`mirror`、`raw`、`paths`、`hook`、
  `runs archive`・`runs table`。
- run を始める条件: `runs.require_clean`・`runs.require_prediction`・`serves` の必須・同じ失敗の繰り返しの拒否・`[compare]` の検査。
  終了時の `comparisons.json` の記録も無い（`serves` は設定にあれば meta.json に写すだけ）。
- モジュール `labkit.check`・`claims`・`focus`・`beat`・`digest`・`post`・`view`・`state`・`flow`・`gate`・`hook`・`reviews`・`literature`・`mirror`・`rawdata`・`standards`、
  `labkit.compare` の検査（`config_problems`・`check_config`・`evaluate`・`noncomparative` ほか）、`data/raw/MANIFEST.sha256` の参照、meta.json のスキーマ検証。
- skills: autonomous-run・beat・data-pipeline・hpc-job・improve-standards・lab-conventions・literature-survey・migrate-project。

### 移行の手順（v2 のプロジェクト）

1. `pyproject.toml` の labkit を新しい場所に向ける（`subdirectory` は要らない）:
   隣に clone した本体を参照するなら `labkit = { path = "../lab-standards", editable = true }`、版を固定するなら
   `labkit = { git = "https://github.com/riku-kurokawa/lab-standards.git", tag = "v3.0.0" }` → `uv sync`。
2. 無くなった import を直す: `labkit.check` の `CITE_RE`・`RUN_ID_RE`・`num_matches`・`run_index` は `labkit.cite` に移った。
   `labkit.claims`（`list_claims`・`run_problem`）と `labkit.compare` の検査（`config_problems` など）を使うコードは、プロジェクトに写すか消す。
3. `labkit check` を呼んでいる所を消す: `Makefile` の `check`、`.pre-commit-config.yaml` の `labkit-check`。
4. `.claude/settings.json` の `permissions.deny`・`sandbox` は関門なので、要らなければ消す。`.copier-answers.yml` は消してよい。
5. プロジェクトの `CLAUDE.md` から、無くなったコマンド（`labkit claim`・`main`・`seed`・`beat`・`digest`・`queue`・`check`）の記述を消す。
6. Claude Code で `/plugin marketplace update lab-standards`。
- `docs/claims.md`・`docs/mainline.md`・`docs/seeds.md`・`docs/DIGEST.md`・`prompts/`・`literature/`・`.lab/` はただのファイルとして残る（labkit は読まない。手で編集してよい）。
- v2 のまま使い続けるなら、タグ `v2.6.1` に固定したまま plugin を更新しない。
