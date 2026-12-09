"""run の記録とデータの保存: 来歴が残る、始める条件は付けない、異常終了を片付けられる."""

import json
import os
import stat

import h5py
import numpy as np
import pandas as pd
import pytest

from labkit import (
    Run,
    add_input,
    datapath,
    load,
    load_config,
    load_meta,
    log_message,
    log_metric,
    runpath,
    save,
    writer,
)
from labkit.cite import CITE_RE, cite, num_matches, run_index
from labkit.compare import arm_conditions, canonical, chosen
from labkit.config import find_root, load_lab
from labkit.io import ReadOnlyAreaError
from labkit.runs import list_runs, mark_run, verdict_run

from .conftest import git


def meta(run) -> dict:
    return json.loads((run.dir / "meta.json").read_text(encoding="utf-8"))


def test_config_extends_and_overrides(project):
    (project / "configs" / "base.toml").write_text("seed = 0\n[filter]\ncutoff = 10\norder = 4\n", encoding="utf-8")
    (project / "configs" / "exp.toml").write_text('extends = "base.toml"\n[filter]\ncutoff = 50\n', encoding="utf-8")
    cfg = load_config(project / "configs" / "exp.toml", ["filter.order=8", "name=abc"])
    assert cfg["filter"] == {"cutoff": 50, "order": 8} and cfg["seed"] == 0 and cfg["name"] == "abc"
    assert len(cfg["_files"]) == 2


def test_root_without_lab_toml_is_the_git_root_and_old_sections_are_ignored(git_project, monkeypatch):
    (git_project / "src" / "deep").mkdir()
    monkeypatch.chdir(git_project / "src" / "deep")
    assert find_root() == git_project
    (git_project / "lab.toml").unlink()
    assert find_root() == git_project and load_lab(git_project)["devlog"]["dir"] == "docs/devlog"
    (git_project / "lab.toml").write_text(  # v2 の lab.toml はそのまま読める（関門の設定は使われない）
        '[runs]\nrequire_clean = true\nrequire_prediction = true\n[autonomy]\nmain_share = 0.7\n[check]\nmode = "strict"\n',
        encoding="utf-8",
    )
    assert load_lab(git_project)["runs"]["hash_max_gb"] == 2.0


def test_run_lifecycle_and_freeze(git_project):
    project = git_project
    (project / "configs" / "e.toml").write_text("a = 1\nseed = 3\n", encoding="utf-8", newline="\n")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "config")
    cfg = load_config(project / "configs" / "e.toml")
    with Run("My Exp", cfg) as run:
        log_metric(run, "loss", 1.0, step=0)
        log_metric(run, "loss", 0.5, step=1)
        runpath(run, "note.txt").write_text("x", encoding="utf-8", newline="\n")
        (project / "data" / "raw" / "in.bin").write_bytes(b"abc")
        add_input(run, project / "data" / "raw" / "in.bin")
        log_message(run, "hello")
    m = meta(run)
    assert m["status"] == "finished" and m["seed"] == 3 and m["git"]["dirty"] is False
    assert m["env"]["packages"]["numpy"] and "os" in m["env"] and m["pid"] == os.getpid()
    assert m["inputs"][0]["sha256_source"] == "computed" and m["labkit_source"]["mode"] in ("link", "release")
    assert json.loads((run.dir / "metrics.json").read_text(encoding="utf-8")) == {"loss": 0.5}
    outs = {o["path"]: o for o in m["outputs"]}
    assert {"note.txt", "metrics.jsonl", "config.json", "config/e.toml"} <= set(outs)
    assert len(outs["note.txt"]["sha256"]) == 64
    assert not (run.dir / "note.txt").stat().st_mode & stat.S_IWUSR and os.access(run.dir / "figures", os.W_OK)
    assert not (run.dir / "dirty.patch").exists()
    assert cite(run.run_id, "loss", digits=1, unit="dB") == f"0.5 dB [run:{run.run_id}:loss]"
    hit = CITE_RE.search(f"損失は {cite(run.run_id, 'loss', digits=1)} だった")
    assert hit["run"] == run.run_id and num_matches(hit["num"], 0.5) and not num_matches("0.50", 0.49)
    assert run_index(project)[run.run_id]["status"] == "finished"


def test_nothing_blocks_a_run_from_starting(git_project):
    """v2 の関門（require_clean・require_prediction・serves・比較の検査）は無い。未コミットでも始まり、dirty と差分が残る."""
    with open(git_project / "lab.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write("[runs]\nrequire_clean = true\nrequire_prediction = true\n")
    (git_project / "src" / "new.py").write_text("x = 1\n", encoding="utf-8", newline="\n")  # 未追跡
    cfg = {"seed": 0, "compare": {"c": {"vary": "method", "arms": {"a": {"method": "a", "extra": 1}}}}}
    with Run("d", cfg) as run:
        pass
    m = meta(run)
    assert m["status"] == "finished" and m["git"]["dirty"] is True and m["serves"] is None
    assert "src/new.py" in (run.dir / "dirty.patch").read_text(encoding="utf-8")
    assert not (run.dir / "comparisons.json").exists()


def test_prediction_and_pass_are_recorded(project):
    cfg = {
        "seed": 0,
        "serves": "M001",
        "prediction": {"basis": "理論値", "claims": [{"key": "snr", "range": [10, 20]}]},
        "pass": [{"key": "snr", "min": 15}],
    }
    with Run("p", cfg) as run:
        run.log_metric("snr", 12.0)
    m = meta(run)
    assert m["prediction_result"]["verdict"] == "hit" and m["serves"] == "M001"
    assert json.loads((run.dir / "metrics.json").read_text(encoding="utf-8")) == {
        "snr": 12.0,
        "pass_1": 0.0,
        "pass_all": 0.0,
    }
    with pytest.raises(ValueError, match="basis"):  # 書式の誤りは run を作る前に分かる
        Run("bad", {"prediction": {"claims": []}}).__enter__()
    with Run("free", {"seed": 0, "prediction": "たぶん 12 dB"}) as free:
        pass
    assert verdict_run(free.run_id, say="miss", note="15 dB だった")["self_reported"] is True


def test_run_failure_and_mark(project):
    with pytest.raises(RuntimeError):
        with Run("boom") as run:
            raise RuntimeError("bad")
    assert meta(run)["status"] == "failed" and "bad" in meta(run)["error"]
    r = Run("stuck", {"seed": 1})  # 異常終了（__exit__ が走らない）を模す
    r.__enter__()
    r.log_metric("acc", 0.9, step=0)
    from labkit.runs import _current

    _current.reset(r._token)
    m = mark_run(r.run_id, "failed", "OOM")
    assert m["status"] == "failed" and json.loads((r.dir / "metrics.json").read_text(encoding="utf-8")) == {"acc": 0.9}
    with pytest.raises(ValueError):
        mark_run(r.run_id, "failed")
    assert len(list_runs(project)) == 2
    shell = project / "runs" / "20261103-061807_atlas-table_b5fbf37_deb6"  # meta.json の無い殻
    (shell / "config").mkdir(parents=True)
    (shell / "config.json").write_text("{}", encoding="utf-8")
    m = mark_run(shell.name, "interrupted", "開始直後に停止")
    assert m["status"] == "interrupted" and m["name"] == "atlas-table" and "開始直後に停止" in m["error"]


def test_h5_parquet_roundtrip_sidecar_and_lineage(project):
    x = np.arange(12.0).reshape(3, 4)
    mask = np.array([True, False, True])
    with Run("a", {"seed": 0}) as a:
        p = save(
            datapath("processed", "a.h5"),
            {"x": x, "grp": {"y": np.ones(3)}, "label": "ok", "mask": mask},
            attrs={"fs": 1000.0},
        )
    d = load(p, verify=True)
    assert np.array_equal(d["x"], x) and d["grp"]["y"].shape == (3,) and d["label"] == "ok"
    assert d["mask"].dtype == np.bool_ and np.array_equal(d["mask"], mask)
    assert load_meta(p)["format"] == "hdf5" and load_meta(p)["attrs"]["fs"] == 1000.0
    df = pd.DataFrame({"m": ["a", "a", "b"], "v": [1.0, 2.0, 3.0]})
    assert load(save(datapath("processed", "t.parquet"), df), verify=True).equals(df)
    with Run("b", {"seed": 0}, inputs=[datapath("processed", "a.h5")]) as b:
        with writer(runpath(b, "big.h5")) as tmp:
            with h5py.File(tmp, "w") as f:
                f.create_dataset("x", data=np.zeros((10, 10)))
    mb = meta(b)
    assert mb["inputs"][0]["sha256_source"] == "sidecar" and mb["inputs"][0]["run_id"] == a.run_id
    assert any(o["path"] == "big.h5" and o["sha256"] for o in mb["outputs"]) and (b.dir / "big.h5.meta.json").exists()
    with pytest.raises(FileExistsError):  # 上書きは明示したときだけ
        save(p, {"x": x})
    save(p, {"x": x * 2}, overwrite=True)
    assert load_meta(p)["run_id"] is None  # run の外で作り直した
    with pytest.raises(ReadOnlyAreaError):  # 生データの原本には書かない
        save(datapath("raw", "x.h5"), {"x": np.ones(2)})
    with pytest.raises(FileNotFoundError, match=r"nope\.h5 がありません"):
        load(datapath("processed", "nope.h5"), verify=True)


def test_compare_helpers_for_entries(project):
    """entry が [compare] の表から腕の条件と掃引の最良を読む道具（検査はしない）."""
    cfg = {
        "seed": 0,
        "compare": {
            "design": {
                "common": {"dof": "PA", "bits": 8},
                "arms": {"ours": {"method": "ours"}, "flat": {"method": "flat", "bits": 4}},
                "sweep": [
                    {"arm": "ours", "param": "lr", "values": [0.1, 1.0], "metric": "g_lr{value}", "direction": "max"}
                ],
            }
        },
    }
    assert arm_conditions(cfg, "design") == {
        "ours": {"dof": "PA", "bits": 8, "method": "ours"},
        "flat": {"dof": "PA", "bits": 4, "method": "flat"},
    }
    assert canonical({"b": 1.0, "a": np.float64(2.5)}) == '{"a":2.5,"b":1}'
    with Run("cmp", cfg) as run:
        assert chosen(run, "design") == {"ours": {"lr": None}}  # まだ記録が無い
        run.log_metric("g_lr0.1", 3.0)
        run.log_metric("g_lr1.0", 5.0)
        assert chosen(run, "design") == {"ours": {"lr": 1.0}}
