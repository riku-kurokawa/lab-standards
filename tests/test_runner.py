"""labkit run: 設定の entry で実験を回す共通の入口."""

import json

import pytest

from labkit.runner import run_config
from labkit.runs import find_run


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def pkg(project):
    d = project / "src" / "mypkg"
    write(d / "__init__.py", "")
    write(
        d / "exp.py",
        "import numpy as np\n\n\n"
        "def run(cfg):\n"
        "    g = cfg['gain']\n"
        "    return {'snr_db': 10.0 * g, 'note': 'ok', 'x': np.arange(3) * g, 'tab': __import__('pandas').DataFrame({'a': [g]})}\n\n\n"
        "def curve(cfg, run):\n"
        "    for i in range(3):\n"
        "        run.log_metric('loss', 1.0 / (i + 1), step=i)\n"
        "    return {'final': 1.0 / 3}\n",
    )
    return project


def test_run_entry_saves_by_type_and_records_entry(pkg):
    write(
        pkg / "configs" / "experiments" / "e.toml",
        'entry = "mypkg.exp:run"\nname = "e"\nseed = 0\ngain = 2\n[[pass]]\nkey = "snr_db"\nmin = 15\n',
    )
    rid = run_config(str(pkg / "configs" / "experiments" / "e.toml"), ["gain=3"], root=pkg)
    d = find_run(rid, pkg)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    metrics = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
    assert meta["tags"]["entry"] == "mypkg.exp:run" and meta["status"] == "finished"
    assert metrics["snr_db"] == 30.0 and metrics["pass_1"] == 1.0 and metrics["pass_all"] == 1.0
    assert (
        (d / "tab.parquet").is_file()
        and (d / "arrays.h5").is_file()
        and "note: ok" in (d / "log.txt").read_text(encoding="utf-8")
    )


def test_run_sweep_writes_results_table(pkg):
    import pandas as pd

    write(
        pkg / "configs" / "experiments" / "s.toml",
        'entry = "mypkg.exp:run"\nseed = 0\ngain = 1\n[sweep]\ngain = [1, 2]\nseed = [0, 1]\n',
    )
    rid = run_config(str(pkg / "configs" / "experiments" / "s.toml"), root=pkg)
    d = find_run(rid, pkg)
    df = pd.read_parquet(d / "results.parquet")
    assert (
        len(df) == 4
        and set(df.columns) == {"gain", "seed", "snr_db"}
        and df["snr_db"].tolist() == [10.0, 10.0, 20.0, 20.0]
    )
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    assert meta["tags"]["sweep"] == ["gain", "seed"] and meta["name"] == "s"
    assert (d / "tab_1.parquet").is_file() and (d / "arrays_4.h5").is_file()


def test_run_entry_with_run_argument_and_errors(pkg):
    write(pkg / "configs" / "experiments" / "c.toml", 'entry = "mypkg.exp:curve"\nseed = 0\n')
    rid = run_config(str(pkg / "configs" / "experiments" / "c.toml"), root=pkg)
    lines = (find_run(rid, pkg) / "metrics.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4 and json.loads(lines[0])["step"] == 0
    write(pkg / "configs" / "experiments" / "bad.toml", "seed = 0\n")
    with pytest.raises(ValueError, match="entry"):
        run_config(str(pkg / "configs" / "experiments" / "bad.toml"), root=pkg)
    write(pkg / "configs" / "experiments" / "bad2.toml", 'entry = "mypkg.exp:nope"\nseed = 0\n')
    with pytest.raises(ValueError, match="nope"):
        run_config(str(pkg / "configs" / "experiments" / "bad2.toml"), root=pkg)
    write(pkg / "configs" / "experiments" / "bad3.toml", 'entry = "mypkg.exp"\nseed = 0\n')
    with pytest.raises(ValueError, match="pkg.module:func"):
        run_config(str(pkg / "configs" / "experiments" / "bad3.toml"), root=pkg)


def test_run_head_uses_committed_code_while_worktree_is_dirty(git_project, monkeypatch):
    """別の作業の途中でも、HEAD の写しのコードと設定で clean な run を回せる（プロジェクトの外に何も作らない）."""
    import sys

    from .conftest import git

    p = git_project
    write(p / "src" / "snappkg" / "__init__.py", "")
    write(p / "src" / "snappkg" / "exp.py", "def run(cfg):\n    return {'v': 1.0 * cfg['k']}\n")
    write(p / "configs" / "experiments" / "s.toml", 'name = "s"\nentry = "snappkg.exp:run"\nk = 1\n')
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "exp")
    head = git(p, "rev-parse", "HEAD")
    # 作業中の変更: コードも設定も commit と違う
    write(p / "src" / "snappkg" / "exp.py", "def run(cfg):\n    return {'v': 99.0}\n")
    write(p / "configs" / "experiments" / "s.toml", 'name = "s"\nentry = "snappkg.exp:run"\nk = 7\n')
    write(p / "configs" / "experiments" / "new.toml", 'name = "n"\nentry = "snappkg.exp:run"\nk = 1\n')
    monkeypatch.setattr(sys, "path", list(sys.path))
    # --head 無しなら作業ツリーのコードで回り、dirty として記録される（止めない）
    d = find_run(run_config(str(p / "configs" / "experiments" / "s.toml"), root=p), p)
    assert json.loads((d / "metrics.json").read_text(encoding="utf-8")) == {"v": 99.0}
    assert json.loads((d / "meta.json").read_text(encoding="utf-8"))["git"]["dirty"] is True
    # 同じプロセスで作業ツリーのコードを import 済みだと、写しではなくそれを拾う。黙って clean と記録せず止める
    with pytest.raises(ValueError, match="写し"):
        run_config(str(p / "configs" / "experiments" / "s.toml"), root=p, head=True)
    for m in [m for m in sys.modules if m.startswith("snappkg")]:  # CLI は毎回新しいプロセス
        monkeypatch.delitem(sys.modules, m)
    with pytest.raises(ValueError, match="HEAD"):  # commit していない設定は写しに無い
        run_config(str(p / "configs" / "experiments" / "new.toml"), root=p, head=True)
    rid = run_config(str(p / "configs" / "experiments" / "s.toml"), root=p, head=True)
    d = find_run(rid, p)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    assert json.loads((d / "metrics.json").read_text(encoding="utf-8")) == {"v": 1.0}  # commit のコードと設定
    assert meta["git"]["commit"] == head and meta["git"]["dirty"] is False and meta["git"]["snapshot"] is True
    assert "src/snappkg/exp.py" in meta["git"]["worktree_dirty_paths"]
    assert "写しから実行" in (d / "log.txt").read_text(encoding="utf-8")
    assert (p / ".lab" / "snapshots" / head[:12] / ".complete").is_file()
    assert ".lab/snapshots" not in git(p, "status", "--porcelain", "--untracked-files=all")  # git には見えない
    for m in [m for m in sys.modules if m.startswith("snappkg")]:
        monkeypatch.delitem(sys.modules, m)
