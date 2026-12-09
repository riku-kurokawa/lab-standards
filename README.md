# lab-standards

研究用計算プロジェクトで使い回す、小さな道具箱。やることは 3 つだけ。

| | 何をするか | 入口 |
|---|---|---|
| **図の型** | ヒートマップ・箱ひげ図・時系列などの「型」から図を作る。会話で決めた見た目（文字の大きさ・配置・色）は型に書き戻し、次の図から使い回す | `labkit fig` |
| **開発ログ** | 1 日 1 ファイルの読みやすいログ。変更ファイルと run は自動で埋まり、人は 目的・結果・判断・未解決 の 4 欄を書く | `labkit devlog` |
| **run の記録** | 実験 1 回を 1 ディレクトリに残す（設定・commit・環境・入力と出力の hash・指標）。始める条件は付けない | `labkit run`、`from labkit import Run, save, load` |

承認・関門・台帳・自律運用の仕組みは v3.0.0 で無くした（経緯は `docs/decisions/0003-figures-and-devlog.md`、それ以前の版はタグ `v2.6.1`）。

```
lab-standards/
├── src/labkit/
│   ├── figures/             図の型
│   │   ├── templates/       1 ファイル 1 つの型（描き方・見た目の既定値・決めごと）
│   │   ├── style.py         全部の図に共通の見た目（文字・色・線・大きさ）
│   │   ├── common.py        どの型でも使う部品（軸ラベル・凡例・基準の線）
│   │   ├── layout.py        文字・凡例の重なりの検査
│   │   └── animate.py, gpufield.py, video.py   アニメーション（面を GPU で塗り、動画にする）
│   ├── devlog.py            開発ログ
│   ├── runs.py, io.py, runner.py …   run の記録とデータの保存
│   └── cli.py               labkit コマンド
├── tests/
└── claude-plugin/           Claude Code の skills（make-figure・write-devlog・new-experiment）
```

## 入れる

本体をプロジェクトの隣に clone し、プロジェクトからそのまま参照する。型を直すと、その場で全プロジェクトの図に効く。

```bash
git clone https://github.com/riku-kurokawa/lab-standards.git ../lab-standards      # プロジェクトの隣に置く
uv add --editable ../lab-standards                                                 # pyproject.toml に labkit = { path = "../lab-standards", editable = true }
uv run labkit fig list
```

- 版を固定したいとき（共有・HPC）: `uv add "labkit @ git+https://github.com/riku-kurokawa/lab-standards@v3.1.2"`。
- アニメーションを作るなら extra `gpu` も入れる（wgpu と ffmpeg）: `uv add --editable "../lab-standards[gpu]"`。
- プロジェクトの外でも `labkit` コマンドを使うなら: `uv tool install --editable <clone>`。
- Claude Code の skills: `/plugin marketplace add riku-kurokawa/lab-standards` → `/plugin install lab-rules@lab-standards`。

プロジェクト側に用意するものは無い（`lab.toml` も任意）。`figspecs/` と `docs/devlog/` は使うときにできる。

## 図の型

```bash
labkit fig list                      # 型の一覧
labkit fig list heatmap              # その型の説明・figspec の例・見た目の決めごと・既定値
labkit fig figspecs/sound_field.toml # → figures/sound_field.pdf, .png, .figmeta.json
labkit fig figspecs/x.toml --run <run_id>      # データは runs/<run_id>/、出力は runs/<run_id>/figures/
labkit fig figspecs/x.toml --data out/case1 --out figures/case1
labkit fig figspecs/anim.toml        # [animate] があれば動画（下の「アニメーション」）
```

```toml
# figspecs/sound_field.toml
template = "heatmap"
size = "single"                 # single | onehalf | double | square | slide | [幅, 高さ]
style = "paper"                 # paper（8 pt）| slide（16 pt）

[data]
file = "data/processed/field.h5"   # .h5 / .parquet / .csv / .npz
z = "p"
x = "x_mm"
y = "y_mm"

[labels]
x = "x [mm]"
y = "y [mm]"
colorbar = "Sound pressure [Pa]"

[options]                       # この図だけの指定
clim = [0.0, 1.2]
```

見た目は 3 段で決まる。会話で決めたことは、当てはまる範囲の段に書く（手順は skill `make-figure`）。

| 段 | 場所 | 例 |
|---|---|---|
| どの図でも | `src/labkit/figures/style.py` | 文字の大きさ、色の並び、線の太さ、図の大きさ |
| その型ならいつも | `src/labkit/figures/templates/<型>.py` の `defaults` と「見た目の決めごと」 | ヒートマップのカラーマップ、箱ひげ図の中央値の注記 |
| その図だけ | figspec の `[options]`・`[labels]`・`size` | 軸の範囲、注記、基準の線 |

いまある型: timeseries, band, spectrogram, psd, learning_curve, errorbar, bar, scatter, heatmap, histogram, boxplot, convergence, panels（複数パネル）。
新しい型は `templates/` にファイルを 1 つ足す。作った図の `.figmeta.json` には、型の既定値を入れた後の体裁・使ったデータの sha256・commit が残る。

### アニメーション（面を GPU で塗る）

heatmap の `z` を 3 次元 `z[フレーム, i, j]` にして `[animate]` を足すと、動画になる。

```toml
# figspecs/sound_field_anim.toml
template = "heatmap"
size = "slide"                  # 16:9。発表に貼るなら style も "slide"
style = "slide"

[data]
file = "data/processed/field_t.h5"
z = "p"                         # p[フレーム, x, y]
x = "x_mm"
y = "y_mm"
diverging = true

[labels]
x = "x [mm]"
y = "y [mm]"
colorbar = "Sound pressure [Pa]"

[animate]
fps = 30
t = "t_ms"                      # 任意: フレームごとの値
label = "t = {:.2f} ms"         # 任意: 軸の右上に出す書式（{} に値が入る。省くと t の値そのまま）
# ほかに width（横の画素数、既定 1920、320 以上）、axis（フレームの軸、既定 0）、encoder（"libx264" | "h264_nvenc"）
```

```bash
labkit fig figspecs/sound_field_anim.toml   # → figures/sound_field_anim.mp4（H.264）, .png（最初のフレーム）, .figmeta.json
```

- 軸・目盛り・カラーバー・文字は、止め絵と同じ型が matplotlib で **1 回だけ** 描く。型に書いた見た目の決めごとがそのまま動画にも効く。
- フレームごとに変わる面だけを GPU のシェーダー（wgpu）で塗る。塗った画素は matplotlib が同じフレームを描いたときと同じになる（テストが照合する）。
  ただし、半透明の線・帯・文字どうしが面の上で重なる画素（軸の角など）は 1〜2 階調、等間隔から 0.5 画素未満ずれる格子（float32 で丸めた座標など）では
  セルの境界が 1 画素ずれることがある。
  GPU が無い機械では同じ式を numpy で計算し、同じ画素の動画になる。どこで描いたかは figmeta の `animate` に残る。
- フレームごとの文字（`label`）は題と同じ高さに出る。題と重なれば、止め絵と同じく図の体裁の検査が知らせる（`overlap = "error"` なら作らない）。
- 速さ（1920×1080、400×400 の場。CPU が 100 % 使われている機械での実測）: 面を塗るところだけで matplotlib の描き直し 約 5 枚/秒 → numpy 約 47 枚/秒 → GPU 約 128 枚/秒。
  動画ファイルができるまでを通すと、matplotlib 約 2.4 枚/秒 → GPU 約 23 枚/秒（300 フレーム、libx264）。
- 圧縮は libx264（CPU）が既定。`encoder = "h264_nvenc"` で NVIDIA の GPU に替えられる（1 本あたり 8〜28 秒の立ち上げと後始末がかかる代わりに
  1 枚あたりは速く、1080p で 650 フレームより長い動画で得になる。この機械での実測）。
- 色の範囲は全フレームで共通（`options.clim` が無ければ全フレームの最小・最大、`diverging` は絶対値の最大）。
- 使えるのは等間隔の格子・線形の軸の heatmap（panels・under と over の色を持つカラーマップは不可）。止め絵（pdf・png）は今までどおり matplotlib だけで作る。
  PDF はベクタ形式で GPU の出番が無く、1 枚 1〜3 秒の大半は Python の起動と PDF の書き出しだからである（`docs/decisions/0004-gpu-animation.md`）。
- 同じ名前の図を止め絵と動画で切り替えると、labkit が前に作った種類の出力（pdf か mp4）は消える（手で置いたものは消さない）。

## 開発ログ

```bash
labkit devlog                        # docs/devlog/YYYY-MM-DD.md を作る / 自動ブロック（commit・未コミット・今日の run）を作り直す
labkit cite <run_id> snr_db --unit dB   # → 12.35 dB [run:<run_id>:snr_db]（数値を出どころつきで書く）
```

書く欄は 目的 / 結果・観察 / 判断と理由 / 未解決・次の作業。書き方は skill `write-devlog`（結論を先に、普通の文で、数値には単位と出どころ）。
置き場所を変えるなら `lab.toml` に `[devlog] dir = "notes/log"`。

## run の記録

```bash
labkit run configs/experiments/<name>.toml [key=value ...]   # 設定の entry = "pkg.module:func" を実行 → runs/<run_id>/
labkit run --head <config>                                    # 作業の途中でも HEAD のコードと設定で実行
labkit runs list | show <id> | mark <id> --to failed --reason "..." | verdict <id> --say hit
```

```python
from labkit import Run, load_config, runpath, log_metric, save, load, datapath

cfg = load_config("configs/experiments/example.toml")
with Run("example", cfg, inputs=[datapath("raw", "rec01.h5")]) as run:
    save(runpath(run, "signal.h5"), {"t": t, "x": x})        # .h5 / .parquet。来歴のサイドカーが付く
    log_metric(run, "snr_db", 12.3)
```

`runs/<run_id>/` に meta.json（commit・dirty・環境・seed・入力と出力の hash）、config.json、metrics.json、log.txt が残る。
未コミットの変更があっても run は始まり、差分が `dirty.patch` に残る。設定の `[prediction]`・`[[pass]]`・`[sweep]` の書き方は skill `new-experiment`。

## lab.toml（任意）

```toml
[devlog]
dir = "docs/devlog"
[fig]
overlap = "warn"      # "error" にすると、文字や凡例が重なる図を保存しない
[runs]
hash_max_gb = 2.0     # これより大きいファイルは sha256 を計算しない
```

`lab.toml` が無ければ git のルートをプロジェクトのルートとみなす。v2 までの `lab.toml` はそのまま読める（ほかの節は使われない）。

## 本体を直す

`CLAUDE.md` を読む。検査は `make test`（lint + テスト）。
