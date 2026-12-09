"""labkit: 図の型・開発ログ・run の記録.

from labkit import load_config, Run, runpath, log_metric, save, load, datapath, fig
"""

from labkit._version import __version__
from labkit.config import find_root, load_lab
from labkit.io import load, load_meta, save, writer
from labkit.paths import datapath, runs_root
from labkit.runconfig import load_config
from labkit.runs import Run, add_input, current_run, log_message, log_metric, runpath


def fig(spec: str, run: "Run | str | None" = None, *, data: str | None = None, out: str | None = None) -> list:
    """型から図を作る（labkit fig と同じ）."""
    from labkit.figures import render

    return render(spec, run_id=run.run_id if isinstance(run, Run) else run, data_dir=data, out_dir=out)


def cite(run_id: str, key: str, digits: int | None = None, unit: str = "") -> str:
    """run の指標を出どころつきの書式で返す（labkit cite と同じ）."""
    from labkit.cite import cite as _cite

    return _cite(run_id, key, digits=digits, unit=unit)


__all__ = [
    "fig",
    "cite",
    "log_message",
    "add_input",
    "__version__",
    "find_root",
    "load_lab",
    "load_config",
    "Run",
    "current_run",
    "runpath",
    "log_metric",
    "save",
    "load",
    "load_meta",
    "writer",
    "datapath",
    "runs_root",
]
