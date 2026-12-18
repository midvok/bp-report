# Agent Instructions

Guidance for AI coding agents working on **bp**. User docs are in `README.md`, developer docs in `docs/`.

## Health data

- The repository holds code only. Real readings live in the data folder named by `BP_HOME` (see `.env.example`).
- Reading the data folder is fine, e.g. to find the cause of a bug. **_Never write to it_**: no edits, moves, deletes, or **bp** commands that change it.
- Run and test commands on the synthetic demo folder instead: `uv run bp --demo import`, `uv run bp --demo stats`, `uv run bp demo` to start over.
- Tests point `BP_HOME` at a throwaway folder in `tests/conftest.py`; keep it that way.

## Commands

```bash
uv sync                               # Create or update .venv
uv run pytest -x                      # Run the tests
uv run ruff check src                 # Lint
uv run pyright                        # Check types
uv run yapf --diff --recursive src/   # Preview formatting
```

## Code style

- Format with **yapf** (`[tool.yapf]` in `pyproject.toml`), **_never black_**: black rewrites the layout and the `#---` dividers.
- Max line length 88, double quotes, type annotations on every function signature.
- Google-style docstrings (`Args:`, `Returns:`, `Raises:`); extra details go in a `#---` divider header (79 characters) above the function.
- Comments say what a block is for and why, in short imperative sentences.

## Project decisions

- `bp import` accepts any CSV or XLSX file in the import table format (`docs/data-format.md`). Omron exports are an example, not a special case.
- Terminal output uses only the 16 ANSI theme color names, chosen by role (headers, labels, faint text), never hex, RGB or 256-color values. Use `bright_black` for faint text, not `dim`.
- Rejected ideas, don't propose again:
  - A `bp rebuild` command: rebuilding `bp.csv` from `data/imported/` loses hand edits, so it stays a manual procedure in the README.
  - A `report --open` option: **bp** prints the absolute PDF path, which the terminal makes clickable.
  - `bp stats --csv` / `--xlsx` without a view or period: keep the error, because the default dashboard can't go into one file.

## Documentation

- When a command, option or file format changes, update `README.md` and the matching file in `docs/`:
  - `docs/data-format.md`: table formats
  - `docs/developer-notes.md`: setup, tooling, tests
  - `docs/code-guide.md`: data flow and libraries
