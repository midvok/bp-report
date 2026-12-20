# Developer Notes

This document explains how **bp** is set up, run, checked, tested, and maintained: the **uv** workflow, code tools, test suite, versioning, upgrades, and optional data analysis setup.

## Project setup with uv

**uv** is a Python project manager. It installs Python itself, creates the virtual environment, resolves dependencies, and runs commands in that environment, replacing `pyenv`, `venv`, `pip`, and `pip-tools` with one fast tool.

The files **uv** works with, as they appear in **bp**:

```text
bp-report/
├── .venv/                  # Virtual environment, created by uv sync
│   ├── bin/                # python, bp and the other commands
│   ├── lib/                # Installed packages
│   └── pyvenv.cfg          # Which Python the venv was built from
├── src/
│   └── bp_report/          # The import package
│       ├── __init__.py
│       ├── cli.py
│       └── ...
├── .python-version         # Python version of the project
├── README.md
├── pyproject.toml          # Project definition
└── uv.lock                 # Exact versions of all dependencies
```

`uv init --package NAME` creates this skeleton for a new project. The first `uv sync` adds `.venv/` and `uv.lock`.

### What uv manages

| File              | Purpose                                                                 | Committed |
| :---------------- | :---------------------------------------------------------------------- | :-------- |
| `pyproject.toml`  | Project metadata, dependencies, the `bp` command, and tool config       | Yes       |
| `uv.lock`         | Exact versions of every dependency, including indirect ones             | Yes       |
| `.python-version` | Python version of the project                                           | Yes       |
| `.venv/`          | Virtual environment with Python, the dependencies, and **bp** itself    | No        |

- **Requirements and versions**: `pyproject.toml` declares what the project needs (e.g. `pandas>=3.1.2`), and `uv.lock` records what was actually installed. Committing the lock file gives **_the same versions on every machine_**.
- **Disposable venv**: `.venv/` can be deleted at any time; `uv sync` rebuilds it from the lock file.
- **Dependency groups**: `[dependency-groups] dev` holds tools needed only for development (**yapf**, **Ruff**, **Pyright**, **pytest**, and **spyder-kernels**; see [Data analysis with JupyterLab and Spyder](#data-analysis-with-jupyterlab-and-spyder)). `uv sync` installs them by default, and `uv sync --no-dev` leaves them out.

### Inside `pyproject.toml`

`uv add` and `uv remove` update the `dependencies` list automatically, so the file rarely needs editing by hand (the `[tool.*]` sections below it configure yapf, Ruff, Pyright, and pytest):

```toml
[project]
name = "bp-report"                       # Project name; the package is bp_report
version = "0.0.6"
description = "Blood pressure report generator"
readme = "README.md"
requires-python = ">=3.15"
dependencies = [                         # Needed to run bp
    "matplotlib>=3.11.2",
    "numpy>=2.5.5",
    "openpyxl>=3.1.5",
    "pandas>=3.1.2",
    "platformdirs>=4.14.10",
    "python-dotenv>=1.2.4",
    "rich>=15.0.0",
]

[project.scripts]
bp = "bp_report.cli:main"                # Command = module:function

[build-system]                           # How the package is built and installed
requires = ["uv_build>=0.13.9,<0.14.0"]
build-backend = "uv_build"

[dependency-groups]
dev = [                                  # Development tools only
    "pandas-stubs>=3.1.2.261202",
    "pyright>=1.1.414",
    "pytest>=9.2.0",
    "ruff>=0.17.7",
    "spyder-kernels>=3.1.7",
    "yapf>=0.43.0",
]
```

### Why `src/bp_report/`

Each folder level solves a different problem:

- **`src/`** keeps the raw code off Python's default search path. Python searches the current folder first, so a top-level `bp_report/` gets imported straight from disk instead of from `.venv`, hiding packaging mistakes until someone installs the project elsewhere.
- **`bp_report/`** is the installed Python package (using `_` instead of `-` because Python names can't contain hyphens). Having a real package avoids the usual import headaches—every module and test uses clean imports like `from bp_report import stats` instead of fragile relative paths or `sys.path` tweaks—and avoids naming the package `src`, which would clash with other projects.

### Why a uv project instead of a script

A standalone `script.py` (run with `python script.py`) is fine for a quick job. Once it needs third-party packages, you either rely on whatever is installed globally or juggle separate tools (**venv**, **virtualenv**, **pip-tools**, **Poetry**, or **Pipenv**). A **uv** project handles all of this explicitly in one tool:

- **One-command setup**: `uv sync` installs the right Python and all dependencies, so a new machine is ready in seconds.
- **Same versions everywhere**: the lock file pins every package, so code that works today still works next year and on another computer.
- **Isolated**: packages live in the project's `.venv/`, not in the system Python, so upgrading one project can't break another or the system's tools.
- **No manual activation**: `uv run` syncs and uses the project environment automatically, so **_no forgotten or stale venvs_**.
- **A real CLI**: run `bp` directly with subcommands and `--help` instead of `python path/to/script.py`.
- **Room to grow**: the code is split into modules that import each other (`from bp_report import stats`), which works reliably only in an installed package.

Running a module file directly (`python src/bp_report/cli.py`) therefore doesn't work: system Python lacks the dependencies, and internal imports will fail.

## Running and installing bp

**bp** runs in the project environment in `.venv/`, which **uv** creates and keeps up to date. You can either invoke commands via `uv run`, activate `.venv` in your shell, or install `bp` globally as a **uv tool**.

### Setting up the environment

The only requirement is **uv** (see [Installing uv](https://docs.astral.sh/uv/getting-started/installation/)). If the Python version set in `.python-version` is missing, **uv** downloads it automatically.

```bash
# 1. Go to the repository folder
cd bp-report

# 2. Create .env, then set BP_HOME in it to an existing data folder
cp .env.example .env

# 3. Create .venv with Python, dependencies, dev tools, and bp itself
uv sync

# 4. Check that it runs (uses synthetic data, no BP_HOME needed)
uv run bp --help
uv run bp --demo stats
```

`uv sync` installs the exact versions from `uv.lock`, so every machine gets the same environment. After pulling changes there is no need to rerun it when using `uv run`, because `uv run` syncs `.venv` before every run.

> [!warning]
> After moving or renaming the repository folder, recreate `.venv/`. The scripts in `.venv/bin/` embed the absolute path of the old interpreter, so commands like `uv run pyright` fail with **No such file or directory**, and `uv sync` alone skips already-installed packages.
>
> ```bash
> rm -rf .venv && uv sync
> ```
>
> A global **bp** tool needs a reinstall too (see [Installing bp as a global tool](#installing-bp-as-a-global-tool)).

### Running bp in the project environment

With `uv run` (no shell activation needed; syncs `.venv` automatically):

```bash
# Run against synthetic demo data (preferred during development)
uv run bp --demo stats

# Run against BP_HOME
uv run bp stats

# Run the module directly, e.g. under a debugger (.vscode/launch.json uses this)
uv run python -m bp_report.cli stats

# Open a Python shell with the project environment
uv run python
```

To avoid typing `uv run` before every command, activate `.venv` in your shell so `bp`, `pytest`, `ruff`, `pyright`, and `python` resolve directly from `.venv/bin/`:

```bash
# Linux / macOS (leave with `deactivate`)
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Then run commands directly
bp --demo stats
pytest -x
```

- **Automatic activation**: a shell hook such as **direnv** (a local `.envrc` containing `source .venv/bin/activate`, kept globally ignored in Git) or a shell `cd` hook can activate `.venv` automatically when you enter the repository and deactivate it when you leave.
- **Syncing manually**: activating `.venv` bypasses `uv run`, so run `uv sync` yourself after pulling changes that touch `pyproject.toml` or `uv.lock`.

> [!tip]
> `uv sync` installs **bp** into `.venv` as an **editable install**: the venv points to `src/` instead of holding a copy, so code changes take effect on the next run without reinstalling.

### From the `bp` command to `cli.main()`

The `bp` command is declared in `pyproject.toml`:

```toml
[project.scripts]
bp = "bp_report.cli:main"
```

1. `uv sync` installs the package and generates the launcher `.venv/bin/bp`.
2. Running `bp` executes `from bp_report.cli import main` and calls `main()`.
3. `main()` parses arguments with the **argparse** parser from `cli_args.py`, resolves the data folder via `datadir.py`, and dispatches to the matching `cmd_*` function (see [Code guide](code-guide.md) for how the modules work together).

### Installing bp as a global tool

To run `bp` from any folder without `uv run` or an active `.venv`, install it as a **uv tool** (the **uv** counterpart of **pipx**):

```bash
uv tool install --editable .
```

The install does three things:

1. Creates a separate environment under `~/.local/share/uv/tools/bp-report/`, with its own Python and the runtime dependencies from `pyproject.toml` (without the `dev` group).
2. Links that environment to the repo's `src/` folder instead of copying the code (`--editable`).
3. Puts a `bp` launcher into `~/.local/bin/`.

Because of the editable link, the tool always runs the current code in the repo. Whether a change needs a reinstall depends on what it touches (inside the repo, `uv run bp` needs none of this because it syncs `.venv` before every run):

| Change                                         | Reinstall | Why                                                   |
| :--------------------------------------------- | :-------- | :---------------------------------------------------- |
| Edit or add a module in `src/bp_report/`       | No        | The tool reads the code from `src/` on every run      |
| Edit `.env`                                    | No        | It is read on every run                               |
| Add or remove a dependency                     | Yes       | The tool environment has its own packages             |
| Upgrade Python or packages                     | Yes       | The tool environment has its own Python and packages  |
| Add or rename a command in `[project.scripts]` | Yes       | Launchers are created at install time                 |
| Move or rename the repo folder                 | Yes       | The editable link points to the old path              |
| Bump the version                               | Yes       | The version metadata is recorded at install time      |

```bash
# Reinstall after a dependency, Python, version, or command change
uv tool install --editable --reinstall .

# Show installed tools, or remove bp
uv tool list
uv tool uninstall bp-report
```

> [!note]
> Keep the install **_editable_** if you rely on the repo's `.env`. `datadir.py` looks for it two folders above `src/bp_report/`; a non-editable install copies the code into the tool environment, where no repo `.env` exists, so it falls back to `.env` in the user config folder (see [Setting BP_HOME](../README.md#setting-bp_home)).

## Checking and formatting code

Three development tools keep the code clean and consistent without running it: a **formatter** (**yapf**) and two **static-analysis** tools (**Ruff** and **Pyright**). All three are configured in `pyproject.toml` and installed via the `dev` dependency group:

| Tool        | Job                                                                                      | Config section   |
| :---------- | :--------------------------------------------------------------------------------------- | :--------------- |
| **yapf**    | **Formatter**: rewrites layout (line breaks, indentation, spacing)                       | `[tool.yapf]`    |
| **Ruff**    | **Linter**: finds unused imports, undefined names, and common bug patterns               | `[tool.ruff]`    |
| **Pyright** | **Type checker**: finds values of the wrong type, e.g. `None` where a `str` is required  | `[tool.pyright]` |

### Running the tools

Format first so the linter and type checker inspect the final layout:

```bash
# 1. Format one file: preview, then apply
uv run yapf --diff src/bp_report/cli.py
uv run yapf --in-place src/bp_report/cli.py

# 2. Lint
uv run ruff check src/bp_report/cli.py

# 3. Check types
uv run pyright src/bp_report/cli.py
```

For the whole codebase:

```bash
uv run yapf --diff --recursive src/
uv run yapf --in-place --recursive src/
uv run ruff check src tests
uv run pyright
```

`uv run pyright` without a path checks both `src/` and `tests/`.

> [!tip]
> Join commands with `;` to see lint and type errors together in one run:
>
> ```bash
> uv run ruff check src tests; uv run pyright
> # Or target a single file
> f=src/bp_report/cli.py; uv run ruff check "$f"; uv run pyright "$f"
> ```

More **Ruff** commands:

| Command                               | Purpose                                                 |
| :------------------------------------ | :------------------------------------------------------ |
| `uv run ruff check --fix src/`        | Fix issues Ruff can fix automatically (e.g. imports)    |
| `uv run ruff check --statistics src/` | Count issues per rule                                   |
| `uv run ruff rule B905`               | Explain a rule by its code                              |

### What the configuration does

- **yapf**: PEP 8 style with an 88-character line limit and closing brackets on their own line. `[tool.yapf]` takes precedence over a personal yapf config, so formatting matches across machines.
- **Ruff**: default rules (`E4`, `E7`, `E9`, `F`) plus **Bugbear** (`B`, likely bugs), import sorting (`I`), and syntax upgrades (`UP`) targeting the Python version in `requires-python` (`>=3.15`).
- **Pyright**: `basic` checking mode against `.venv`. **Pylance** in **VS Code** is built on Pyright and reads `[tool.pyright]`, though by default Pylance checks **_only files open in the editor_**—run `uv run pyright` to check all modules. **pandas-stubs** provides pandas type definitions so pandas code doesn't produce false errors.

> [!warning]
> Don't use `ruff format` or **black**. They **_undo the yapf layout_** (putting every argument on its own line and rewriting `#---` dividers).

## Testing

The test suite uses **pytest** (configured in `[tool.pytest.ini_options]` with `testpaths = ["tests"]` and `-ra` to summarize non-passing tests). Tests verify behavior and results—averages, parsing, merging, CLI flags, and exports—while PDF visual layout is checked by eye.

```bash
# Run all tests; -v lists every test, -x stops at the first failure
uv run pytest
uv run pytest -v
uv run pytest -x

# Run one file, or only tests matching a keyword
uv run pytest tests/test_data.py
uv run pytest -k merge
```

### Test files

| File               | Kind        | What it checks                                                                        |
| :----------------- | :---------- | :------------------------------------------------------------------------------------ |
| `conftest.py`      | Setup       | Points `BP_HOME` at a throwaway temporary folder for the whole run and cleans it up   |
| `test_stats.py`    | Unit tests  | Daily and period averages, percentiles, days over the limit, half-up rounding         |
| `test_data.py`     | Unit tests  | Header/date/time/flag parsing, plausibility, merging, manual dedup, backups, archive  |
| `test_datadir.py`  | Unit tests  | Data folder resolution from `BP_HOME` or cache, missing/unset folder, file paths      |
| `test_cli_args.py` | Unit tests  | Loose date argument parsing and rejection of invalid inputs                           |
| `test_export.py`   | Unit tests  | Stats export period tables and XLSX percent formatting                                |
| `test_cli.py`      | Smoke tests | End-to-end `bp` commands on demo data, `bp add`, stats exports, and `--demo` rebuilds |

- **Unit tests** call one function with hand-made rows so every expected value can be verified on paper; they finish in under a second.
- **Smoke tests** run the real `bp` CLI in a subprocess on synthetic data from `demo.py`; they take a few seconds, mostly starting Python and rendering PDFs.

> [!important]
> Tests **_never touch real health data_**: `conftest.py` overrides `BP_HOME` with a temporary folder for the whole run (printed in the pytest header), and smoke tests pass their own temporary folder to each command.

### Writing tests

- Write expected values as literals worked out by hand, never computed with the code under test.
- Use `@pytest.mark.parametrize` to test many inputs with one test function, and the `tmp_path` fixture for tests that write files.
- When intentionally changing a formula or rule, update the affected expected values in the same commit.

## Versioning and upgrades

### Bumping the version

The version lives in one place: `version` in `pyproject.toml`. `bp --version` reads it from installed package metadata (`importlib.metadata.version`), so there is **_no version string in the code_** to update.

The version follows **semantic versioning** (`MAJOR.MINOR.PATCH`):

| Bump    | When                                         | Example       |
| :------ | :------------------------------------------- | :------------ |
| `patch` | Bug fixes and small changes                  | 0.0.6 → 0.0.7 |
| `minor` | New features or commands                     | 0.0.6 → 0.1.0 |
| `major` | Changes that break existing data or commands | 0.1.0 → 1.0.0 |

```bash
# 1. Preview the new version without changing anything
uv version --bump patch --dry-run

# 2. Bump it: updates pyproject.toml and uv.lock, then syncs .venv
uv version --bump patch

# 3. Check that bp reports it
uv run bp --version

# 4. Commit pyproject.toml and uv.lock with the changes the bump belongs to
git add pyproject.toml uv.lock
git commit -m "Bump version"

# 5. Tag the commit with the new version, e.g. v0.0.7
git tag -a "v$(uv version --short)" -m "Version $(uv version --short)"

# 6. Push the commit and its tag
git push --follow-tags
```

### Upgrading Python and packages

An upgrade touches up to three project files, and **uv** edits only some of them automatically:

| Upgrade                                    | Command                                           | Changes                                        |
| :----------------------------------------- | :------------------------------------------------ | :--------------------------------------------- |
| Python patch release, e.g. 3.15.2 → 3.15.3 | `uv python upgrade 3.15`                          | Only uv's Python folder, no project file       |
| Python minor release, e.g. 3.15 → 3.16     | `uv python pin 3.16`, then edit `requires-python` | `.python-version`, `pyproject.toml`, `uv.lock` |
| Packages                                   | `uv sync --upgrade`                               | `uv.lock` and `.venv`, not `pyproject.toml`    |
| Minimum version of a package               | `uv add NAME` again                               | `pyproject.toml` and `uv.lock`                 |

Where versions are recorded:

- **Requirements** in `pyproject.toml`: the lowest package versions **bp** needs (`pandas>=3.1.2`) and supported Python versions (`requires-python`). These are lower bounds, not the installed versions.
- **Exact versions** in `uv.lock`: one pinned version of every package, including indirect dependencies, chosen within those bounds. `uv sync` installs exactly these.
- **Python version** in `.python-version`: the interpreter `.venv` is built from; it must satisfy `requires-python`.

What a package upgrade changes:

- `uv sync --upgrade` selects the newest allowed versions and updates **_only `uv.lock` and `.venv`_**, leaving `pyproject.toml` untouched.
- The `uv.lock` diff is easy to review and undo (`git restore uv.lock && uv sync`).
- Keeping old lower bounds in `pyproject.toml` is harmless because `uv.lock` controls what is installed; raise a minimum with `uv add NAME` only when **bp** starts relying on a newer feature.
- Because requirements have no upper bounds, an upgrade can cross a major version (e.g. pandas 3 → 4). Preview with `uv lock --upgrade --dry-run` and check release notes before applying.

What a Python upgrade changes:

- **Patch release**: `uv python upgrade 3.15` installs the newest `3.15.x` in uv's Python directory. `.venv` links to `cpython-3.15`, not a specific patch, so it picks up the new patch **_without a rebuild_**.
- **Minor release**: `uv python pin 3.16` updates `.python-version`, and the next `uv sync` rebuilds `.venv` on the new interpreter. Raise `requires-python` in `pyproject.toml` at the same time so Ruff enables new `UP` syntax rules, `uv.lock` drops wheels for older Pythons, and new syntax can't be installed on an older interpreter.

> [!warning]
> A new Python minor release works smoothly only once every dependency publishes a **wheel** (prebuilt binary) for it; otherwise **uv** builds from source, which is slow and often fails. Pass `--no-build` to fail fast if any wheel is missing.

Typical upgrade sequence:

```bash
# 1. Preview package upgrades (for a new Python minor release, add --python 3.16 --no-build)
uv sync --upgrade --dry-run
uv sync --python 3.16 --upgrade --no-build --dry-run

# 2. New Python minor release only: pin it, then raise requires-python in pyproject.toml
uv python pin 3.16

# 3. Upgrade packages in uv.lock and rebuild .venv
uv sync --upgrade --no-build

# 4. Run lint, type checks, tests, and a CLI check
uv run ruff check src tests && uv run pyright && uv run pytest && uv run bp --help
```

A global **bp** tool needs a reinstall after an upgrade (see [Installing bp as a global tool](#installing-bp-as-a-global-tool)).

## uv command reference

### Project and environment

| Command                   | Purpose                                                                              |
| :------------------------ | :----------------------------------------------------------------------------------- |
| `uv init --package NAME`  | Create a new project with the src layout                                             |
| `uv sync [--no-dev]`      | Create or update `.venv` to match `uv.lock`, excluding dev tools with `--no-dev`     |
| `uv run <CMD>`            | Run a command in the project environment                                             |
| `uv run python`           | Open a Python shell in the project environment                                       |
| `uv python list`          | Show installed and available Python versions                                         |
| `uv python install 3.15`  | Install another Python version                                                       |
| `uv python upgrade 3.15`  | Install the newest patch release of a Python version                                 |
| `uv python pin 3.15`      | Set the project's Python version in `.python-version`                                |
| `uv tool list`            | Show globally installed tools                                                        |
| `uv version [--short]`    | Show the project version                                                             |
| `uv version --bump patch` | Bump the version (`major`, `minor`, `patch`)                                         |

### Packages

| Command                          | Purpose                                                                                  |
| :------------------------------- | :--------------------------------------------------------------------------------------- |
| `uv add NAME`                    | Add a dependency to `pyproject.toml`, lock, and install it                               |
| `uv add --dev NAME`              | Add a development-only dependency                                                        |
| `uv remove NAME`                 | Remove a dependency                                                                      |
| `uv lock --upgrade --dry-run`    | Preview which dependencies an upgrade would change                                       |
| `uv lock --upgrade`              | Upgrade all dependencies in `uv.lock` to the newest allowed versions                     |
| `uv lock --upgrade-package NAME` | Upgrade one dependency                                                                   |
| `uv sync --upgrade`              | Upgrade all dependencies and sync `.venv` in one step                                    |
| `uv tree`                        | Show the dependency tree                                                                 |
| `uv tree --outdated --depth 1`   | Show outdated direct dependencies, e.g. `pandas v3.1.2 (latest: v3.2.0)`                 |
| `uv pip list`                    | List packages installed in `.venv` with their versions                                   |
| `uv pip show NAME`               | Show one installed package: version, location, requirements                              |
| `uv pip check`                   | Check that installed packages are compatible                                             |

The commands act on two different layers:

- **Project files**: `uv add`, `uv remove`, and `uv lock` edit `pyproject.toml` and `uv.lock`; `uv sync` then makes `.venv` match them.
- **Installed packages**: `uv pip` commands inspect what is **_actually installed_** in `.venv`, whatever the project files say.

> [!warning]
> Add packages with `uv add`, not `uv pip install`. `uv pip install` changes only `.venv`, so the next `uv sync` removes the package again.

## Data analysis with JupyterLab and Spyder

**JupyterLab** and **Spyder** are useful for questions the `bp` commands don't answer—such as morning vs. evening readings, the effect of a medication change, or prototyping a new statistic before adding it to `stats.py`.

Both split into an **app** (the UI) and a **kernel** (the Python process running the code). Only the kernel belongs in the project, while settings for both apps live in your home folder (`~/.jupyter`, `~/.config/spyder-py3`):

| Part               | Installed                  | Why                                                                                            |
| :----------------- | :------------------------- | :--------------------------------------------------------------------------------------------- |
| **JupyterLab**     | Globally, as a **uv tool** | Large, not needed to run **bp**, and one install serves every project                          |
| **Spyder**         | Globally, from the distro  | A Qt desktop app: the distro package brings a menu entry, system theme, and system updates     |
| **spyder-kernels** | In `.venv`, `dev` group    | Runs code with the project's `pandas` and `bp_report`; pulls in **ipykernel** for Jupyter      |

```bash
# Install both apps globally (zypper example is openSUSE)
uv tool install jupyterlab
sudo zypper install spyder
```

### JupyterLab notes

Register `.venv` as a Jupyter kernel once, then launch **JupyterLab** and select the `bp-report` kernel:

```bash
# 1. Register .venv as a Jupyter kernel (once)
uv run python -m ipykernel install --user --name bp-report --display-name "bp-report"

# 2. Start JupyterLab and pick the bp-report kernel
jupyter-lab
```

- **Moved repository**: the registered kernel stores the absolute path of `.venv/bin/python`, so re-run step 1 after moving or renaming the repo folder.
- **Extra `jupyter` command**: a uv tool exposes only its own package's executables (`jupyter-lab`, not `jupyter` from **jupyter-core**). Install with `uv tool install jupyterlab --with-executables-from jupyter-core` if you also want `jupyter`.
- **One-off session without global install**: `uv run --with jupyterlab jupyter lab` adds JupyterLab to a temporary environment on top of `.venv` without changing `pyproject.toml`.

> [!warning]
> Notebooks store their outputs—including tables and plots—inside the `.ipynb` file. Keep them in the data folder (e.g. `BP_HOME/notebooks/`), **_never in the repository_**.

### Spyder notes

- **Interpreter setup**: point **Preferences → Python interpreter** to `.venv/bin/python` inside the repository (update it again if you move or rename the repo folder).
- **Version matching**: **Spyder** can run on an older Python than `.venv` because the kernel runs in a separate process; only the **Spyder** and **spyder-kernels** major versions must match (Spyder 6 needs `spyder-kernels` 3).
