import subprocess
from pathlib import Path

import pytest


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True, encoding="utf-8"
    ).stdout.strip()


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    """最小のプロジェクト（lab.toml といくつかのディレクトリ）を作り、そこへ cd する."""
    (tmp_path / "lab.toml").write_text('[lab]\nproject = "t"\n', encoding="utf-8", newline="\n")
    for d in ["src", "configs", "data/raw", "data/processed", "runs", "figspecs"]:
        (tmp_path / d).mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    for k in ("LAB_PROJECT_ROOT", "LAB_ENV", "SLURM_JOB_ID"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


@pytest.fixture
def git_project(project: Path) -> Path:
    """project を git リポジトリにして 1 commit 入れる（ブランチ main）."""
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.email", "t@example.com")
    git(project, "config", "user.name", "t")
    (project / ".gitignore").write_text("/runs/*\n/data/*/*\n/figures/\n", encoding="utf-8", newline="\n")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "init")
    return project
