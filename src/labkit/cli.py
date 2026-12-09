"""labkit コマンド.

labkit fig <figspec.toml>... [--run ID | --data DIR] [--out DIR]    型から図を作る
labkit fig list [型]                                                型の一覧 / 1 つの型の説明・例・決めごと・既定値
labkit devlog [--date YYYY-MM-DD]                                   今日の開発ログを作る・自動ブロックを更新する
labkit cite <run_id> <key> [--digits N] [--unit U]                  run の数値を出どころつきで書く
labkit run [--head] <config.toml> [key=value ...]                   設定の entry を実行して run を記録する
labkit runs list | show <id> | mark <id> --to STATUS | verdict <id>
"""

from __future__ import annotations

import argparse
import json
import sys

from labkit._version import __version__


def cmd_fig(a) -> int:
    from labkit.figures import list_templates, render

    if a.spec[0] == "list":
        print(list_templates(a.spec[1] if len(a.spec) > 1 else None))
        return 0
    for spec in a.spec:
        for p in render(spec, run_id=a.run, out_dir=a.out, data_dir=a.data):
            print(p)
    return 0


def cmd_devlog(a) -> int:
    from labkit.config import find_root
    from labkit.devlog import empty_sections, update

    p = update(find_root(), a.date)
    print(p)
    if todo := empty_sections(p):
        print(f"まだ書かれていない欄: {'、'.join(todo)}", file=sys.stderr)
    return 0


def cmd_cite(a) -> int:
    from labkit.cite import cite

    print(cite(a.run_id, a.key, digits=a.digits, unit=a.unit))
    return 0


def cmd_run(a) -> int:
    from labkit.runner import run_config

    run_config(a.config, a.overrides, head=a.head)
    return 0


def cmd_runs(a) -> int:
    from labkit.runs import find_run, list_runs, mark_run, verdict_run

    if a.action == "list":
        for m in list_runs(include_archived=a.all):
            if a.status and m.get("status") != a.status:
                continue
            pr = m.get("prediction_result") or {}
            flags = " ".join(
                f
                for f, on in (
                    ("dirty", (m.get("git") or {}).get("dirty")),
                    ("archived", m.get("archived")),
                    (f"予想:{pr.get('verdict', '')}", pr),
                )
                if on
            )
            print(f"{m.get('run_id')}  {m.get('status', '?'):11s} {m.get('duration_s') or '-':>8}s  {flags}")
        return 0
    if not a.run_id:
        raise SystemExit(f"labkit runs {a.action} <run_id> の形で run を指定する")
    if a.action == "show":
        d = find_run(a.run_id)
        for name in ("meta.json", "metrics.json"):
            if (d / name).is_file():
                print(f"# {d.name}/{name}")
                print((d / name).read_text(encoding="utf-8").rstrip())
    elif a.action == "mark":
        if not a.to:
            raise SystemExit("labkit runs mark <run_id> --to finished|failed|interrupted [--reason ...]")
        m = mark_run(a.run_id, a.to, a.reason)
        print(f"{m['run_id']}  {m['status']}")
    elif a.action == "verdict":
        print(json.dumps(verdict_run(a.run_id, say=a.say, note=a.note), ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="labkit", description="図の型・開発ログ・run の記録")
    ap.add_argument("--version", action="version", version=f"labkit {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fig", help="型から図を作る（`labkit fig list` で型の一覧）")
    p.add_argument("spec", nargs="+", help="figspec の TOML（複数可）。`list [型]` で型の一覧・説明")
    p.add_argument("--run", help="runs/<run_id>/ のデータで作り、runs/<run_id>/figures/ に出す")
    p.add_argument("--data", help="[data] の file を探す場所（既定はプロジェクトのルート）")
    p.add_argument("--out", "--out-dir", dest="out", help="出力先（既定は <ルート>/figures）")
    p.set_defaults(func=cmd_fig)

    p = sub.add_parser("devlog", help="今日の開発ログを作る・自動ブロックを更新する")
    p.add_argument("--date", help="YYYY-MM-DD（既定は今日）")
    p.set_defaults(func=cmd_devlog)

    p = sub.add_parser("cite", help="run の数値を `値 単位 [run:<id>:<key>]` の書式で出す")
    p.add_argument("run_id")
    p.add_argument("key")
    p.add_argument("--digits", type=int)
    p.add_argument("--unit", default="")
    p.set_defaults(func=cmd_cite)

    p = sub.add_parser("run", help="設定の entry を実行して run を記録する")
    p.add_argument("--head", action="store_true", help="未コミットの変更があっても HEAD の写しのコードと設定で実行する")
    p.add_argument("config")
    p.add_argument("overrides", nargs="*", help="key=value（設定の上書き）")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("runs", help="run の一覧・詳細・状態の記録")
    p.add_argument("action", choices=["list", "show", "mark", "verdict"])
    p.add_argument("run_id", nargs="?")
    p.add_argument("--all", action="store_true", help="list: 隠した run（meta の archived）も出す")
    p.add_argument("--status", help="list: この状態の run だけ")
    p.add_argument("--to", choices=["finished", "failed", "interrupted"], help="mark: 記録する状態")
    p.add_argument("--reason", default="", help="mark: 理由")
    p.add_argument("--say", choices=["hit", "miss", "partial"], help="verdict: 自由記述の予想の自己申告")
    p.add_argument("--note", default="", help="verdict: 理由")
    p.set_defaults(func=cmd_runs)
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows（cp932）でもパイプ越しの日本語を壊さない
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (OSError, ValueError) as e:  # 利用者の誤りは 1 行で伝える。traceback は内部エラーにだけ残す
        print(f"labkit: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
