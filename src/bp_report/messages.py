"""
Print status messages on stderr: errors, warnings and success notes.

Messages go to stderr, so stdout stays clean for results that may be piped.
They use only the 16 theme colors, and none when stderr is redirected.

Usage:
    from bp_report import messages as msg

    msg.warning("2 files skipped")
    msg.die("Data folder not found")
"""

import sys
from typing import NoReturn
from rich.console import Console

# Prefix and style per level; success needs no label, its color says it
LEVELS = {
    "error": ("ERROR: ", "bold red"),
    "warning": ("WARNING: ", "yellow"),
    "success": ("", "green"),
}

ERR = Console(
    stderr=True,
    color_system="standard" if sys.stderr.isatty() else None,
    highlight=False,
)


def _print(level: str, message: str) -> None:
    """Print a message with the prefix and style of its level."""
    prefix, style = LEVELS[level]
    ERR.print(f"{prefix}{message}", style=style, markup=False, soft_wrap=True)


def error(message: str) -> None:
    """Print an error in red."""
    _print("error", message)


def warning(message: str) -> None:
    """Print a warning in yellow."""
    _print("warning", message)


def success(message: str) -> None:
    """Print a success message in green."""
    _print("success", message)


def die(message: str, code: int = 1) -> NoReturn:
    """Print an error and exit with the given status; for CLI code only."""
    error(message)
    sys.exit(code)
