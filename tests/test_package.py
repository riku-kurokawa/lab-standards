"""配布物の整合: 版がそろっている、CHANGELOG に節がある、plugin の skills が読める、CLI が動く."""

import json
import re
import tomllib
from pathlib import Path

from labkit import __version__
from labkit.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_versions_match_and_changelog_has_the_release():
    plugin = json.loads((ROOT / "claude-plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert plugin["version"] == __version__, "版は src/labkit/_version.py と plugin.json の 2 か所"
    assert re.search(
        rf"^## v{re.escape(__version__)} — \d{{4}}-\d\d-\d\d$",
        (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
        re.M,
    )
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["name"] == plugin["name"] and (ROOT / market["plugins"][0]["source"]).is_dir()
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dynamic"] == ["version"]


def test_skills_have_name_and_description_and_name_real_commands():
    skills = sorted((ROOT / "claude-plugin" / "skills").glob("*/SKILL.md"))
    assert [p.parent.name for p in skills] == ["make-figure", "new-experiment", "write-devlog"]
    known = {"fig", "devlog", "cite", "run", "runs"}
    for p in skills:
        text = p.read_text(encoding="utf-8")
        head = re.match(r"^---\nname: (\S+)\ndescription: (.+)\n---\n", text)
        assert head and head.group(1) == p.parent.name and len(head.group(2)) > 30, p
        used = set(re.findall(r"`(?:uv run )?labkit ([a-z]+)", text))  # ` で始まるコマンドだけ（import 文は除く）
        assert used <= known, f"{p.parent.name}: 無いコマンド {used - known}"


def test_cli_fig_list_cite_runs(project, capsys):
    from labkit import Run

    assert main(["fig", "list"]) == 0 and "heatmap" in capsys.readouterr().out
    assert main(["fig", "list", "boxplot"]) == 0 and "median_label" in capsys.readouterr().out
    with Run("c", {"seed": 0}) as run:
        run.log_metric("snr_db", 12.345)
    assert main(["cite", run.run_id, "snr_db", "--digits", "1", "--unit", "dB"]) == 0
    assert capsys.readouterr().out.strip() == f"12.3 dB [run:{run.run_id}:snr_db]"
    assert main(["runs", "list"]) == 0 and run.run_id in capsys.readouterr().out
    assert main(["runs", "show", run.run_id]) == 0 and '"snr_db": 12.345' in capsys.readouterr().out
    assert main(["cite", run.run_id, "nokey"]) == 1 and "nokey" in capsys.readouterr().err
    assert main(["fig", "nofile.toml"]) == 1
