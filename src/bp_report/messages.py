"""
Print status messages on stderr: errors, warnings, success, info, and debug.

Description:
- Output stream: writes to stderr so stdout stays clean for pipeable results.

- Colors: uses only the 16 ANSI theme colors when stderr is a TTY, and plain
  text when redirected. Respects `NO_COLOR` (disables) and `FORCE_COLOR`
  (enables even when piped; `NO_COLOR` wins if both are set).

- Inline code: when `HIGHLIGHT_CODE` is True and colors are active, text in
  backticks is stripped of backticks and styled with `CODE_STYLE` (default
  magenta). Otherwise backticks stay literal in the message color.

Usage:
    import messages as msg

    msg.error("Cannot read `config.toml`")
    msg.error("Cannot read `config.toml`", hint="Check file permissions.")
    msg.warning("2 files skipped")
    msg.warning("2 files skipped", hint="Run `app import` to retry.")
    msg.success("Saved 42 records to `data.csv`")
    msg.info("Using cache in `~/.cache/app`")

    msg.DEBUG = True
    msg.debug("Loaded 3 plugins in 12 ms")

    msg.die("Data folder not found")
    msg.die("Invalid option `--foo`", code=2, hint="Run `app -h` for help.")
"""

import os
import re
import sys
from typing import NoReturn

from rich.console import Console
from rich.text import Text

__all__ = [
    "CODE_STYLE",
    "DEBUG",
    "HIGHLIGHT_CODE",
    "debug",
    "die",
    "error",
    "info",
    "success",
    "warning",
]

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
# Toggle debug() output, e.g. set `msg.DEBUG = True` from a --debug CLI flag
DEBUG = False

# Parse `backticks` as inline code styled with CODE_STYLE when colors are on
HIGHLIGHT_CODE = False
CODE_STYLE: str | None = "magenta"  # Same as inline code in argparse help
CODE = re.compile(r"`([^`]+)`")

# Prefix and 16-color ANSI style per level; unprefixed levels rely on color
LEVELS = {
    "error": ("ERROR: ", "bold red"),
    "warning": ("WARNING: ", "yellow"),
    "success": ("", "green"),
    "info": ("", "cyan"),
    "debug": ("DEBUG: ", "bright_black"),
}


#------------------------------------------------------------------------------
# INTERNALS
#------------------------------------------------------------------------------
def _console() -> Console:
    """Return a stderr Console, with 16-color output enabled for TTYs or FORCE_COLOR."""
    use_color = bool(os.environ.get("FORCE_COLOR")) or sys.stderr.isatty()
    return Console(
        stderr=True,
        color_system="standard" if use_color else None,
        highlight=False,
    )


def _spans(text: str, highlight_code: bool) -> list[tuple[str, str]]:
    """Split text into plain and backtick code spans for Text.assemble()."""
    # Split leaves the code spans at the odd positions
    parts = CODE.split(text) if highlight_code else [text]
    style = CODE_STYLE or ""
    return [(part, style if i % 2 else "") for i, part in enumerate(parts)]


#------------------------------------------------------------------------------
# - Backticks: drop only when colored and HIGHLIGHT_CODE is on.
# - Markup: Text never parses Rich markup, so literal brackets stay intact.
# - Wrapping: continuation lines and hints align under the level prefix.
#------------------------------------------------------------------------------
def _print(level: str, message: str, hint: str | None = None) -> None:
    """Print a styled message (and optional hint) on stderr."""
    prefix, style = LEVELS[level]
    indent = " " * len(prefix)
    err = _console()
    colored = err.color_system is not None and not err.no_color
    highlight = colored and HIGHLIGHT_CODE and bool(CODE_STYLE)

    for i, line in enumerate(message.splitlines() or [""]):
        lead = prefix if i == 0 else indent
        err.print(
            Text.assemble(lead, *_spans(line, highlight), style=style),
            soft_wrap=True,
        )

    if hint:
        for line in hint.splitlines():
            err.print(
                Text.assemble(indent, *_spans(line, highlight), style=style),
                soft_wrap=True,
            )


#------------------------------------------------------------------------------
# PUBLIC API
#------------------------------------------------------------------------------
def error(message: str, hint: str | None = None) -> None:
    """
    Print an error in bold red on stderr.

    Args:
        message: Error description; backticks highlight inline code.
        hint:    Optional follow-up line indented below the error, e.g. a fix.
    """
    _print("error", message, hint)


def warning(message: str, hint: str | None = None) -> None:
    """
    Print a warning in yellow on stderr.

    Args:
        message: Warning description; backticks highlight inline code.
        hint:    Optional follow-up line indented below the warning, e.g. a fix.
    """
    _print("warning", message, hint)


def success(message: str, hint: str | None = None) -> None:
    """
    Print a success note in green on stderr.

    Args:
        message: Status message; backticks highlight inline code.
        hint:    Optional follow-up line printed below the message.
    """
    _print("success", message, hint)


def info(message: str, hint: str | None = None) -> None:
    """
    Print an informational note in cyan on stderr.

    Args:
        message: Status message; backticks highlight inline code.
        hint:    Optional follow-up line printed below the message.
    """
    _print("info", message, hint)


def debug(message: str) -> None:
    """Print a debug message in faint grey on stderr when DEBUG is enabled."""
    if DEBUG:
        _print("debug", message)


def die(message: str, code: int = 1, hint: str | None = None) -> NoReturn:
    """
    Print an error on stderr and exit with the given status code.

    Args:
        message: Error description; backticks highlight inline code.
        code:    Process exit status (default: 1).
        hint:    Optional follow-up line indented below the error.
    """
    error(message, hint)
    sys.exit(code)
