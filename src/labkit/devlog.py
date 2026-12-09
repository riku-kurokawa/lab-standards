"""開発ログ（docs/devlog/YYYY-MM-DD.md）。機械で埋まる欄は機械が埋め、人は 4 つの欄だけを書く.

`labkit devlog` は今日のファイルを雛形から作り、`<!-- labkit:auto -->` 〜 `<!-- /labkit:auto -->` の間
（今日の commit・未コミットのファイル・今日の run）を git と runs/ から作り直す。手で書いた欄には触らない。
置き場所は lab.toml の [devlog] dir（既定 docs/devlog）。
"""

from __future__ import annotations

import datetime as _dt
import re
from collections import Counter
from pathlib import Path

from labkit._util import git, git_status, read_json, write_text_atomic
from labkit.config import load_lab

AUTO_START, AUTO_END = "<!-- labkit:auto -->", "<!-- /labkit:auto -->"
HEADINGS = ("目的", "結果・観察", "判断と理由", "未解決・次の作業")
SKELETON = """---
date: {date}
tags: []
---

# 開発ログ {date}

<!-- 同じ日に複数セッションがある場合は、各見出しの下に「### HH:MM」で追記する。`labkit devlog` が自動ブロックを更新する -->

## 目的

## 結果・観察

<!-- 数値は `labkit cite <run_id> <key> --unit <単位>` の出力を貼る: 12.3 dB [run:<run_id>:snr_db]。事実と解釈を分ける -->

## 判断と理由

<!-- なぜその方法・パラメータを選んだか。試して捨てた方法も -->

## 未解決・次の作業
"""


def devlog_path(root: Path, date: str | None = None) -> Path:
    return root / load_lab(root)["devlog"]["dir"] / f"{date or _dt.date.today().isoformat()}.md"


def _runs_of(root: Path, date: str) -> list[dict]:
    """その日に作られた run の meta。run ID の先頭は UTC の日付なので、前後 1 日の名前だけを開く（run が千を超えても速い）."""
    from labkit.paths import runs_root

    base = runs_root(root)
    day = _dt.date.fromisoformat(date)
    near = {(day + _dt.timedelta(days=k)).strftime("%Y%m%d") for k in (-1, 0, 1)}
    out = []
    for d in sorted(base.iterdir()) if base.is_dir() else []:
        if d.name[:8] in near and (d / "meta.json").is_file():
            try:
                m = read_json(d / "meta.json")
            except ValueError:
                continue
            if str(m.get("created", "")).startswith(date):
                out.append(m)
    return out


def _uncommitted(paths: list[str]) -> list[str]:
    """未コミットのファイル。10 件までは 1 行ずつ、それより多ければ最上位のディレクトリごとに件数でまとめる（読める長さに保つ）.
    まとめても 10 個より多ければ、件数の多い順に 10 個と「ほか N 件」."""
    if len(paths) <= 10:
        return [f"- 未コミット: {p}" for p in paths]
    tops = Counter(p.split("/", 1)[0] + "/" if "/" in p else p for p in paths)
    items = tops.most_common() if len(tops) > 10 else list(tops.items())  # most_common は同じ件数なら元の順
    parts = [f"{top} {n} 件" if top.endswith("/") else top for top, n in items[:10]]
    rest = sum(n for _, n in items[10:])
    return [f"- 未コミット {len(paths)} 件: " + "、".join(parts) + (f"、ほか {rest} 件" if rest else "")]


def auto_block(root: Path, date: str) -> str:
    commits = git(root, "log", "--oneline", f"--since={date} 00:00", f"--until={date} 23:59:59") or ""
    status = git_status(root)
    lines = [AUTO_START, f"## 変更ファイル（自動、{_dt.datetime.now().strftime('%H:%M')} 時点）", ""]
    lines += [f"- commit: {c}" for c in commits.splitlines()] or ["- 今日の commit はありません"]
    lines += _uncommitted([p for _, p in status])
    lines += ["", "## 実行した run（自動）", ""]
    runs = _runs_of(root, date)
    for m in runs:
        dirty = " dirty" if (m.get("git") or {}).get("dirty") else ""
        pr = m.get("prediction_result") or {}
        verdict = f"  予想: {pr.get('verdict')}" + ("（自己申告）" if pr.get("self_reported") else "") if pr else ""
        lines.append(f"- {m['run_id']}  {m.get('status')}  {m.get('duration_s') or '-'} s{dirty}{verdict}")
    if not runs:
        lines.append("- 今日の run はありません")
    lines.append(AUTO_END)
    return "\n".join(lines)


def update(root: Path, date: str | None = None) -> Path:
    """その日の開発ログを作る（あれば自動ブロックだけを作り直す）."""
    date = date or _dt.date.today().isoformat()
    p = devlog_path(root, date)
    text = p.read_text(encoding="utf-8") if p.exists() else SKELETON.format(date=date)
    block = auto_block(root, date)
    pat = re.compile(re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), re.S)
    text = pat.sub(lambda _m: block, text, count=1) if pat.search(text) else text.rstrip("\n") + "\n\n" + block + "\n"
    write_text_atomic(p, text)
    return p


def section_bodies(text: str) -> dict[str, str]:
    """## 見出し → 本文（HTML コメントと自動ブロックを除いた、人が書いた部分）."""
    text = re.sub(re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END), "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    out: dict[str, str] = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, "")
        elif cur is not None:
            out[cur] += line.strip() + "\n" if line.strip() else ""
    return out


def empty_sections(path: Path) -> list[str]:
    """まだ何も書かれていない欄（見出しだけの殻を残さないための知らせ。止めはしない）."""
    body = section_bodies(path.read_text(encoding="utf-8"))
    return [h for h in HEADINGS if not body.get(h, "").strip()]
