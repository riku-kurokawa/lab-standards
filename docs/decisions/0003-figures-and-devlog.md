# 0003: 図の型・開発ログ・run の記録だけにする

- 日付: 2026-12-09
- 状態: 採用（0001「成果物優先」・0002「完全自律と主線・芽」を置き換える。両方ともタグ `v2.6.1` にある）

## 背景

v2.6.1 の lab-standards は、copier の雛形、labkit（約 9,200 行）、hooks・11 の skills・2 つの agent からなり、
承認の廃止（v2.0.0）の後も、主線と芽の関門・拍の記録・主張の台帳・比較の照合・DIGEST・人間への投稿・レビュー・check の 40 以上のルールが残っていた。
使う人の判断は次のとおり: 開発はエージェントとの対話だけで成り立っており、こうした仕組みは開発を遅くする。この標準に求めるのは、
(1) 図の型を保存して使い回し、会話で決めた見た目を覚えさせて育てること、(2) 読みやすい開発ログを残すこと、の 2 つである。

## 決定

1. 残すのは 3 つ: **図の型**（`labkit fig`）、**開発ログ**（`labkit devlog`・`labkit cite`）、**run の記録**（`labkit run`・`Run`・`save`/`load`）。
2. 無くすもの: hooks と agent、copier の雛形、check（L001〜L050）、主線・芽・拍・DIGEST・投稿とフィード・queue・flow・レビュー記録・主張の台帳・
   比較の照合（L027・comparisons.json）・文献管理・mirror・raw freeze・standards link/template、run を始める条件（require_clean・require_prediction・serves）。
3. 図の型は 1 ファイル 1 つにし、型ごとの見た目の既定値（`defaults`）と決めごと（docstring）を持たせる。会話で決めた見た目は、
   当てはまる範囲に応じて 共通（style.py）/ 型 / その図（figspec）のどこかに書く。figmeta には既定値を入れた後の体裁を残す。
4. パッケージをリポジトリの直下に移す（`labkit/python/` → `src/labkit/`）。clone を editable で参照すれば、型の変更がすぐ全プロジェクトに効く。

## 理由と検討した代替案

- **run の記録を残した理由**: 求められた機能は図と開発ログの 2 つだが、既存の 3 プロジェクトのコード約 430 ファイルが
  `Run`・`save`・`load`・`datapath`・`load_config` を import し、設定約 1,400 本が `labkit run` の `entry` で動いている。これを消すと研究のコードを
  全部書き直すことになり、得るものが無い。関門はすべて外し、記録するだけの部品として残した。
- **比較・主張・引用の照合を消した理由**: 仕組みの大半（compare 730 行・check 950 行・claims）がここにあり、開発を止める側の機能だった。
  entry が使う小さな道具（`labkit.compare` の `arm_conditions`・`canonical`・`chosen`、`labkit.cite`）だけを残した。
- **雛形を消した理由**: 新しいプロジェクトに要るのは依存 1 行で、ディレクトリは使うときにできる。雛形と `copier update` の追従が複雑さの元だった。
- **代替案: v2 を保ったまま既定を緩める**: 設定で関門を切れるようにしても、コード・文書・skills の量は減らず、読む側の負担が残る。

## 影響

- 互換を壊す（メジャー版）。移行の手順は `CHANGELOG.md` の v3.0.0。v2 の `lab.toml`・figspec・run の meta.json・開発ログはそのまま読める。
- 成果物の検証（引用した数値と run の照合、原本の hash の台帳）を機械は行わなくなる。必要なプロジェクトは `labkit.cite` の道具で自分の検査を書く。
