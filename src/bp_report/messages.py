"""
Print status messages on stderr: errors, warnings, success notes and hints.

Messages go to stderr, so stdout stays clean for results that may be piped.
They use only the 16 theme colors, and none when stderr is redirected. Text
in backticks is shown as code, like in argparse help.

Usage:
    from bp_report import messages as msg

    msg.warning("2 files skipped")
    msg.hint("Run `bp import` to merge the inbox.")
    msg.die("Data folder not found")
"""

import re
import sys
from typing import NoReturn

from rich.console import Console
from rich.text import Text

# Prefix and style per level; success needs no label, its color says it
LEVELS = {
    "error": ("ERROR: ", "bold red"),
    "warning": ("WARNING: ", "yellow"),
    "success": ("", "green"),
    "hint": ("", ""),
}

CODE = re.compile(r"`([^`]+)`")
CODE_STYLE = "magenta"  # Same as inline code in argparse help

ERR = Console(
    stderr=True,
    color_system="standard" if sys.stderr.isatty() else None,
    highlight=False,
)


#------------------------------------------------------------------------------
# - Like argparse, drop the backticks only when colors are on, so code stays
#   marked in plain output.
# - Text never parses Rich markup, so brackets in messages print as they are.
#------------------------------------------------------------------------------
def _print(level: str, message: str) -> None:
    """Print a message with the prefix and style of its level."""
    prefix, style = LEVELS[level]
    colored = ERR.color_system is not None and not ERR.no_color

    # Split leaves the code spans at the odd positions
    parts = CODE.split(message) if colored else [message]
    body = [(part, CODE_STYLE if i % 2 else "") for i, part in enumerate(parts)]

    ERR.print(Text.assemble(prefix, *body, style=style), soft_wrap=True)


def error(message: str) -> None:
    """Print an error in red."""
    _print("error", message)


def warning(message: str) -> None:
    """Print a warning in yellow."""
    _print("warning", message)


def success(message: str) -> None:
    """Print a success message in green."""
    _print("success", message)


def hint(message: str) -> None:
    """Print a hint in the default color, e.g. the command that fixes a warning."""
    _print("hint", message)


def die(message: str, code: int = 1) -> NoReturn:
    """Print an error and exit with the given status; for CLI code only."""
    error(message)
    sys.exit(code)
