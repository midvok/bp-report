"""
Print status messages on stderr and build clickable file links for Rich.

Description:
- Output stream: status functions write to stderr so stdout stays clean for
  pipeable results.

- Colors: uses only the 16 ANSI theme colors when stderr is a TTY, and plain
  text when redirected. Respects `NO_COLOR` (disables) and `FORCE_COLOR`
  (enables even when piped; `NO_COLOR` wins if both are set).

- Inline code: when `HIGHLIGHT_CODE` is True and colors are active, text in
  backticks in plain strings is stripped of backticks and styled with
  `CODE_STYLE` (default magenta). Otherwise backticks stay literal.

- File links: `file_link()` returns a `rich.text.Text` with an OSC 8 `file://`
  hyperlink (stripped automatically when piped). Render it via `msg.*()` or a
  Rich `Console` — plain `print()` and f-strings drop the link.

Examples - Status messages (printed directly to stderr):
    import messages as msg

    msg.error("Cannot read `config.toml`")
    msg.error("Cannot read `config.toml`", hint="Check file permissions.")
    msg.warning("2 files skipped", hint="Run `app import` to retry.")
    msg.success("Saved 42 records to `data.csv`")
    msg.info("Using cache in `~/.cache/app`")

    msg.DEBUG = True
    msg.debug("Loaded 3 plugins in 12 ms")

    msg.die("Data folder not found")
    msg.die("Invalid option `--foo`", code=2, hint="Run `app -h` for help.")

Examples - File links (return Text; render via msg.* or a Rich Console):
    from pathlib import Path
    from rich.console import Console
    from rich.text import Text

    out = Path("report.pdf")

    # Inside a status message (inherits the message color, e.g. green)
    msg.success(Text.assemble("Saved report to ", msg.file_link(out)))

    # Printed standalone to stdout (soft_wrap keeps long paths unbroken)
    Console().print(msg.file_link(out), soft_wrap=True)

    # With custom label and explicit style (e.g. inside a Rich table)
    link = msg.file_link(out, label=out.name, style="bright_blue")
"""

import os
import re
import sys
from pathlib import Path
from typing import NoReturn

from rich.console import Console
from rich.style import Style
from rich.text import Text

__all__ = [
    "CODE_STYLE",
    "DEBUG",
    "HIGHLIGHT_CODE",
    "debug",
    "die",
    "error",
    "file_link",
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


def _lines(text: str | Text, highlight_code: bool) -> list[Text]:
    """Split a message into lines, highlighting backtick code in plain strings."""
    if isinstance(text, Text):
        return list(text.split("\n"))

    return [
        Text.assemble(*_spans(line, highlight_code))
        for line in (text.splitlines() or [""])
    ]


#------------------------------------------------------------------------------
# - Backticks: drop only when colored and HIGHLIGHT_CODE is on (plain strings).
# - Markup: Text never parses Rich markup, so literal brackets stay intact.
# - Wrapping: continuation lines and hints align under the level prefix.
#------------------------------------------------------------------------------
def _print(level: str, message: str | Text, hint: str | Text | None = None) -> None:
    """Print a styled message (and optional hint) on stderr."""
    prefix, style = LEVELS[level]
    indent = " " * len(prefix)
    err = _console()
    colored = err.color_system is not None and not err.no_color
    highlight = colored and HIGHLIGHT_CODE and bool(CODE_STYLE)

    for i, line in enumerate(_lines(message, highlight)):
        lead = prefix if i == 0 else indent
        err.print(Text.assemble(lead, line, style=style), soft_wrap=True)

    if hint:
        for line in _lines(hint, highlight):
            err.print(Text.assemble(indent, line, style=style), soft_wrap=True)


#------------------------------------------------------------------------------
# PUBLIC API
#------------------------------------------------------------------------------
def file_link(path: Path, label: str | None = None, style: str | None = None) -> Text:
    """
    Return a clickable terminal hyperlink for a file or folder path.

    Args:
        path:  Filesystem path to link to (resolved to an absolute URI).
        label: Visible text; defaults to the resolved path string.
        style: Optional Rich style (e.g. "bright_blue"); None inherits the
               surrounding style.
    Returns:
        A Rich Text with an OSC 8 `file://` link.
    """
    resolved = path.resolve()
    link_style = Style(link=resolved.as_uri())
    if style:
        link_style = Style.parse(style) + link_style

    return Text(str(resolved) if label is None else label, style=link_style)


def error(message: str | Text, hint: str | Text | None = None) -> None:
    """
    Print an error in bold red on stderr.

    Args:
        message: Error description; backticks highlight inline code.
        hint:    Optional follow-up line indented below the error, e.g. a fix.
    """
    _print("error", message, hint)


def warning(message: str | Text, hint: str | Text | None = None) -> None:
    """
    Print a warning in yellow on stderr.

    Args:
        message: Warning description; backticks highlight inline code.
        hint:    Optional follow-up line indented below the warning, e.g. a fix.
    """
    _print("warning", message, hint)


def success(message: str | Text, hint: str | Text | None = None) -> None:
    """
    Print a success note in green on stderr.

    Args:
        message: Status message; backticks highlight inline code.
        hint:    Optional follow-up line printed below the message.
    """
    _print("success", message, hint)


def info(message: str | Text, hint: str | Text | None = None) -> None:
    """
    Print an informational note in cyan on stderr.

    Args:
        message: Status message; backticks highlight inline code.
        hint:    Optional follow-up line printed below the message.
    """
    _print("info", message, hint)


def debug(message: str | Text) -> None:
    """Print a debug message in faint grey on stderr when DEBUG is enabled."""
    if DEBUG:
        _print("debug", message)


def die(message: str | Text, code: int = 1, hint: str | Text | None = None) -> NoReturn:
    """
    Print an error on stderr and exit with the given status code.

    Args:
        message: Error description; backticks highlight inline code.
        code:    Process exit status (default: 1).
        hint:    Optional follow-up line indented below the error.
    """
    error(message, hint)
    sys.exit(code)
