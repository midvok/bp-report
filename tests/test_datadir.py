"""
Unit tests for finding the data folder in datadir.py.

Each test sets BP_HOME with monkeypatch, which restores it afterwards. An
empty value counts as unset and keeps the .env files from filling it in.
"""

import sys
from pathlib import Path

import pytest

from bp_report import datadir
from bp_report.datadir import ENV_VAR, DataDir, DataDirError


def test_paths_inside_data_dir() -> None:
    folder = DataDir(Path("bp"))

    assert folder.master == Path("bp/data/bp.csv")
    assert folder.inbox == Path("bp/data/inbox")
    assert folder.imported == Path("bp/data/imported")
    assert folder.reports == Path("bp/reports")
    assert folder.profile == Path("bp/profile.toml")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ignores XDG_CACHE_HOME")
def test_demo_in_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

    assert DataDir.demo().root == tmp_path / "bp-report" / "demo"


def test_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, str(tmp_path))

    assert DataDir.from_env() == DataDir(tmp_path)


def test_from_env_expands_tilde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(ENV_VAR, "~/bp-data")

    assert DataDir.from_env(must_exist=False).root == tmp_path / "bp-data"


def test_from_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "")

    with pytest.raises(DataDirError, match="BP_HOME not set"):
        DataDir.from_env()


def test_from_env_missing_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing"
    monkeypatch.setenv(ENV_VAR, str(missing))

    with pytest.raises(DataDirError, match="Data folder not found"):
        DataDir.from_env()

    # The demo creates the folder itself, so it may not exist yet
    assert DataDir.from_env(must_exist=False).root == missing


def test_from_env_user_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    data.mkdir()
    env_file = tmp_path / ".env"
    env_file.write_text(f"{ENV_VAR}={data.as_posix()}\n")

    # Hide the shell value and the repo .env, so only the config file counts
    monkeypatch.delenv(ENV_VAR)
    monkeypatch.setattr(datadir, "_REPO_ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setattr(datadir, "user_env_file", lambda: env_file)

    assert DataDir.from_env() == DataDir(data)
