"""
Locate the data folder and the files in it.

The data folder holds the readings, the import inbox, the reports and the
patient profile; its layout is specified in docs/data-format.md. Its path is
set as BP_HOME in the environment or in .env in the repository root.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from dotenv import load_dotenv

ENV_VAR = "BP_HOME"

# Repo root: src/bp_report/datadir.py -> parents[2]
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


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

    @property
    def imported(self) -> Path:
        """Archive of every imported export."""
        return self.root / "data" / "imported"

    @property
    def reports(self) -> Path:
        """Output folder of the PDF reports."""
        return self.root / "reports"

    @property
    def profile(self) -> Path:
        """Patient details for the report header."""
        return self.root / "profile.toml"

    @classmethod
    def from_env(cls, must_exist: bool = True) -> Self:
        """
        Return the data folder set by BP_HOME, loading .env first.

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
        load_dotenv(_ENV_FILE)
        value = os.environ.get(ENV_VAR)
        if not value:
            raise DataDirError(f"{ENV_VAR} not set (see .env.example)")

        root = Path(value).expanduser()
        if must_exist and not root.is_dir():
            raise DataDirError(
                f"Data folder not found: {root} (create it or check {ENV_VAR})"
            )

        return cls(root)
