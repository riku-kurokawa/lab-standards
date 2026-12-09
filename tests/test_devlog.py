"""開発ログ: 雛形から作る、自動ブロックだけを作り直す、書かれていない欄を知らせる."""

import json

from labkit.cli import main
from labkit.devlog import AUTO_END, AUTO_START, empty_sections, section_bodies, update

from .conftest import git


def test_devlog_is_created_and_only_the_auto_block_is_rewritten(git_project):
    p = update(git_project, "2026-12-09")
    text = p.read_text(encoding="utf-8")
    assert p == git_project / "docs" / "devlog" / "2026-12-09.md" and "# 開発ログ 2026-12-09" in text
    assert empty_sections(p) == ["目的", "結果・観察", "判断と理由", "未解決・次の作業"]
    text = text.replace("## 目的\n", "## 目的\n\n速度を測る\n").replace("## 判断と理由\n", "## 判断と理由\n\n理由\n")
    p.write_text(text, encoding="utf-8", newline="\n")
    (git_project / "src" / "new.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    d = git_project / "runs" / "20261209-010203_exp_abcdef0_0a1b"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(
        json.dumps({"run_id": d.name, "status": "finished", "created": "2026-12-09T10:02:03+09:00", "duration_s": 1.5}),
        encoding="utf-8",
    )
    text = update(git_project, "2026-12-09").read_text(encoding="utf-8")
    assert "速度を測る" in text and text.count(AUTO_START) == text.count(AUTO_END) == 1  # 手で書いた欄は残る
    assert "未コミット: src/new.py" in text and f"- {d.name}  finished  1.5 s" in text
    assert empty_sections(p) == ["結果・観察", "未解決・次の作業"]
    assert section_bodies(text)["目的"] == "速度を測る\n"
    for i in range(12):  # 多いときは最上位のディレクトリごとの件数にまとめる（開発ログを読める長さに保つ）
        (git_project / "src" / f"m{i}.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    (git_project / "notes.md").write_text("メモ\n", encoding="utf-8", newline="\n")
    text = update(git_project, "2026-12-09").read_text(encoding="utf-8")
    assert "notes.md、src/ 13 件" in text and sum(x.startswith("- 未コミット") for x in text.splitlines()) == 1
    for i in range(200):  # まとめても多ければ、件数の多い順に 10 個と「ほか N 件」
        (git_project / f"top{i:03d}.txt").write_text("x\n", encoding="utf-8", newline="\n")
    line = next(
        x for x in update(git_project, "2026-12-09").read_text(encoding="utf-8").splitlines() if "未コミット" in x
    )
    assert (
        line.startswith("- 未コミット 215 件: src/ 13 件、")
        and line.endswith("、ほか 193 件")
        and line.count("、") == 10
    )


def test_devlog_dir_from_lab_toml_and_cli(git_project, capsys):
    with open(git_project / "lab.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write('[devlog]\ndir = "notes/log"\n')
    git(git_project, "commit", "-qam", "devlog dir")
    assert main(["devlog", "--date", "2026-12-01"]) == 0
    out, err = capsys.readouterr()
    assert (git_project / "notes" / "log" / "2026-12-01.md").is_file() and "2026-12-01.md" in out
    assert "まだ書かれていない欄" in err and "今日の run はありません" in (
        git_project / "notes" / "log" / "2026-12-01.md"
    ).read_text(encoding="utf-8")
