"""
Locate the data folder and the files in it.

The data folder holds the readings, import inbox, reports, and patient profile;
its layout is specified in `docs/data-format.md`.

Folder locations:
- Regular data folder: Set by `BP_HOME`, taken from the first of:
  - The `BP_HOME` environment variable.
  - `.env` in the repository root (only in a clone).
  - `.env` in the user's config directory, see `user_env_file()`:
    - Linux: `~/.config` (overridden by `XDG_CONFIG_HOME`)
    - macOS: `~/Library/Application Support` (overridden by `XDG_CONFIG_HOME`)
    - Windows: `%APPDATA%`
- Demo data folder: Stored in the user's cache directory depending on the OS:
  - Linux: `~/.cache` (overridden by `XDG_CACHE_HOME`)
  - macOS: `~/Library/Caches` (overridden by `XDG_CACHE_HOME`)
  - Windows: `%LOCALAPPDATA%`
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from dotenv import load_dotenv
from platformdirs import user_cache_path, user_config_path

APP_NAME = "bp-report"
ENV_VAR = "BP_HOME"
IMPORT_SUFFIXES = {".csv", ".xlsx"}  # Files in the inbox that `bp import` reads

# Repo root: src/bp_report/datadir.py -> parents[2]; exists only in a clone
_REPO_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def user_env_file() -> Path:
    """Return the path of .env in the user's config folder."""
    return user_config_path(APP_NAME, appauthor=False) / ".env"


class DataDirError(Exception):
    """The data folder is not set or doesn't exist."""


@dataclass(frozen=True)
class DataDir:
    """Paths of the files and folders inside one data folder."""

    root: Path

    @property
    def master(self) -> Path:
        """Master table with all readings."""
        return self.root / "data" / "bp.csv"

    @property
    def inbox(self) -> Path:
        """Exports waiting for `bp import`."""
        return self.root / "data" / "inbox"

    def inbox_files(self) -> list[Path]:
        """Return the import files waiting in the inbox, sorted by name."""
        if not self.inbox.is_dir():
            return []

        return sorted(
            p for p in self.inbox.iterdir() if p.suffix.lower() in IMPORT_SUFFIXES
        )

    @property
    def imported(self) -> Path:
        """Archive of every imported export."""
        return self.root / "data" / "imported"

    @property
    def manual(self) -> Path:
        """Journal of readings added with `bp add`, kept for rebuilds."""
        return self.imported / "manual.csv"

    @property
    def backups(self) -> Path:
        """Daily copies of bp.csv."""
        return self.root / "data" / "backups"

    @property
    def reports(self) -> Path:
        """Output folder of the PDF reports."""
        return self.root / "reports"

    @property
    def profile(self) -> Path:
        """Patient details for the report header."""
        return self.root / "profile.toml"

    @classmethod
    def demo(cls) -> Self:
        """Return the demo data folder in the user's cache folder."""
        return cls(user_cache_path(APP_NAME, appauthor=False) / "demo")

    @classmethod
    def from_env(cls, must_exist: bool = True) -> Self:
        """
        Return the data folder set by BP_HOME, loading the .env files first.

        Variables already set in the environment take precedence over .env
        (the default dotenv behavior), allowing tests and commands like
        `BP_HOME=... bp ...` to override it.

        Args:
            must_exist: Also fail if the folder doesn't exist yet.
        Returns:
            The data folder.
        Raises:
            DataDirError: If BP_HOME is unset, or the folder is missing.
        """
        # The repo .env wins: load_dotenv never overrides a variable already set
        load_dotenv(_REPO_ENV_FILE)
        load_dotenv(user_env_file())

        value = os.environ.get(ENV_VAR)
        if not value:
            raise DataDirError(
                f"{ENV_VAR} not set: export it or add it to {user_env_file()}"
            )

        root = Path(value).expanduser()
        if must_exist and not root.is_dir():
            raise DataDirError(
                f"Data folder not found: {root} (create it or check {ENV_VAR})"
            )

        return cls(root)
