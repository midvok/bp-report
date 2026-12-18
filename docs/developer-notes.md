# Developer Notes

This document explains how **bp** is set up, run and checked: the **uv** workflow, versioning, the code tools and the package layout.

## Project setup with uv

**uv** is a Python project manager. It installs Python itself, creates the virtual environment, resolves the dependencies and runs commands in that environment. It replaces `pyenv`, `venv`, `pip` and `pip-tools` with one fast tool.

The files **uv** works with, as they appear in **bp**:

```text
bp-report/
├── .venv/                  # Virtual environment, created by uv sync
│   ├── bin/                # python, bp and the other commands
│   ├── lib/                # Installed packages
│   └── pyvenv.cfg          # Which Python the venv was built from
├── src/
│   └── bp_report/          # The package (see Package layout)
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

| File              | Purpose                                                                | Committed |
| :---------------- | :--------------------------------------------------------------------- | :-------- |
| `pyproject.toml`  | Project metadata, dependencies, the `bp` command and the build backend | Yes       |
| `uv.lock`         | Exact versions of every dependency, including indirect ones            | Yes       |
| `.python-version` | Python version of the project                                          | Yes       |
| `.venv/`          | Virtual environment with Python, the dependencies and **bp** itself    | No        |

- **Requirements and versions**: `pyproject.toml` says what the project needs (e.g. `pandas>=3.1.2`), and `uv.lock` records what was actually installed. Committing the lock file gives **_the same versions on every machine_**.
- **Disposable venv**: `.venv/` can be deleted at any time; `uv sync` rebuilds it from the lock file.
- **Dependency groups**: `[dependency-groups] dev` holds tools that are only needed for development (the code tools **yapf**, **Ruff** and **Pyright**, the test runner **pytest**, and **spyder-kernels** for data analysis, see "Data analysis with JupyterLab and Spyder"). `uv sync` installs them by default, and `uv sync --no-dev` leaves them out.

#### pyproject.toml

The project definition. `uv add` and `uv remove` edit the `dependencies` list, so the file rarely needs editing by hand.

```toml
[project]
name = "bp-report"                       # Project name; the package is bp_report
version = "0.1.0"
description = "Import Omron blood pressure exports and generate PDF reports"
readme = "README.md"
requires-python = ">=3.13"
dependencies = [                         # Needed to run bp
    "matplotlib>=3.11.2",
    "openpyxl>=3.1.5",
    "pandas>=3.1.2",
    "python-dotenv>=1.2.4",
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
    "ruff>=0.17.7",
    "spyder-kernels>=3.1.7",
    "yapf>=0.43.0",
]
```

### Why a uv project instead of a script

A standalone `script.py` (run with `python script.py`) is fine for a quick job. Once it needs third-party packages, you either rely on whatever is installed globally or juggle separate tools (such as **venv**, **virtualenv**, **pip-tools**, **Poetry** or **Pipenv**). A **uv** project handles all of this explicitly in one tool:

- **One-command setup**: `uv sync` installs the right Python and all dependencies, so a new machine is ready in seconds.
- **Same versions everywhere**: the lock file pins every package, so code that works today still works next year and on another computer.
- **Isolated**: packages live in the project's `.venv/`, not in the system Python. Upgrading one project can't break another one or the system's own tools.
- **No manual activation**: `uv run` syncs and uses the project environment automatically, so **_no forgotten or stale venvs_**.
- **A real CLI**: Run `bp` directly with subcommands and `--help` instead of `python path/to/script.py`.
- **Room to grow**: the code is split into modules that import each other (`from bp_report import stats`), which works reliably only in an installed package.

Running a module file directly (`python src/bp_report/cli.py`) therefore doesn't work: system Python lacks the dependencies, and internal imports will fail.

## Running and installing bp

**bp** runs in the project environment in `.venv/`, which **uv** creates and keeps up to date. There is no need to activate it: `uv run` uses it for every command.

### Setting up the environment

The only requirement is **uv** (see [Installing uv](https://docs.astral.sh/uv/getting-started/installation/)). If the Python version set in `.python-version` is missing, uv downloads it.

```bash
# 1. Go to the repository folder
cd bp-report

# 2. Create .env, then set BP_HOME in it to the data folder
cp .env.example .env

# 3. Create .venv with Python, the dependencies, the dev tools and bp itself
uv sync

# 4. Check that it runs
uv run bp --help
```

`uv sync` installs the exact versions from `uv.lock`, so every machine gets the same environment. After pulling changes there is no need to rerun it: `uv run` syncs `.venv` before every run.

> [!warning]
> After moving or renaming the repo folder, recreate the venv. The scripts in `.venv/bin/` start with the absolute path of the old interpreter, so commands like `uv run pyright` fail with **No such file or directory**. `uv sync` alone doesn't fix this, because it skips packages that are already installed.
>
> ```bash
> rm -rf .venv && uv sync
> ```
>
> A global **bp** tool needs a reinstall too (see "Installing bp as a global tool").

### Running bp in the project environment

Ways to run **bp** in the project environment:

```bash
# Run the command (preferred)
uv run bp stats

# Run the module, e.g. under a debugger
uv run python -m bp_report.cli stats

# Open a Python shell with the project environment
uv run python
```

> [!tip]
> `uv sync` installs **bp** into `.venv` as an **editable install**: the venv points to `src/` instead of holding a copy. Code changes take effect on the next run, without reinstalling.

### Installing bp as a global tool

To run `bp` from any folder without `uv run`, install it as a **uv tool**, the uv counterpart of **pipx**:

```bash
uv tool install --editable .
```

The install does three things:

1. Creates a separate environment under `~/.local/share/uv/tools/bp-report/`, with its own Python and the dependencies from `pyproject.toml`, without the `dev` group.
2. Links that environment to the repo's `src/` folder instead of copying the code (that's what `--editable` means).
3. Puts a `bp` launcher into `~/.local/bin/`.

Because of the link, the tool always runs the current code in the repo. Whether a change needs a reinstall depends on what it touches:

| Change                                         | Reinstall | Why                                                  |
| :--------------------------------------------- | :-------- | :--------------------------------------------------- |
| Edit or add a module in `src/bp_report/`       | No        | The tool reads the code from `src/` on every run     |
| Edit `.env`                                    | No        | It is read on every run                              |
| Add or remove a dependency                     | Yes       | The tool environment has its own packages            |
| Upgrade Python or the packages                 | Yes       | The tool environment has its own Python and packages |
| Add or rename a command in `[project.scripts]` | Yes       | The launchers are created at install time            |
| Move or rename the repo folder                 | Yes       | The link points to the old path                      |
| Bump the version                               | Yes       | The version is recorded at install time              |

```bash
# Reinstall after a dependency or command change
uv tool install --editable --reinstall .

# Show installed tools, or remove bp
uv tool list
uv tool uninstall bp-report
```

> [!note]
> Keep the install **_editable_** to use the repo's `.env`. `datadir.py` finds it relative to its own file, two folders up from `src/bp_report/`. A regular install copies the code into the tool environment, where there is no repo `.env`; it falls back to `.env` in the user config folder (see [Install without cloning](../README.md#install-without-cloning)).

> [!note]
> Inside the repo, `uv run bp` needs none of this: it syncs `.venv` with `pyproject.toml` before every run.

### Data analysis with JupyterLab and Spyder

**JupyterLab** and **Spyder** are useful for questions the `bp` commands don't answer, e.g. morning vs evening readings, the effect of a medication change, or trying out a new statistic before it goes into `stats.py`.

Both split into an **app** (the user interface) and a **kernel** (the Python process that runs the code). Only the kernel belongs in the project:

| Part               | Installed                  | Why                                                                                           |
| :----------------- | :------------------------- | :-------------------------------------------------------------------------------------------- |
| **JupyterLab**     | Globally, as a **uv tool** | Large, not needed to run **bp**, and one install serves every project                         |
| **Spyder**         | Globally, from the distro  | A Qt desktop app: the distro package brings a menu entry, the system theme and system updates |
| **spyder-kernels** | In `.venv`, `dev` group    | Runs the code with the project's `pandas` and `bp_report`; pulls in **ipykernel** for Jupyter |

The settings of both apps live in the home folder (`~/.jupyter`, `~/.config/spyder-py3`), wherever the app is installed. A uv tool gets its own environment in `~/.local/share/uv/tools/` and puts its commands into `~/.local/bin/`.

```bash
# 1. Install the apps globally
uv tool install jupyterlab
sudo zypper install spyder

# 2. Register .venv as a Jupyter kernel named bp-report (once)
uv run python -m ipykernel install --user --name bp-report --display-name "bp-report"

# 3. Start JupyterLab and pick the bp-report kernel
jupyter-lab
```

> [!note]
> The apps may run on an older Python than the project. The kernel is a separate process that runs `.venv/bin/python`, so only the Spyder and **spyder-kernels** versions must match.

> [!tip]
> A uv tool exposes only the commands of the package it is named after. JupyterLab provides `jupyter-lab`, but not `jupyter`, which comes from **jupyter-core**. To get `jupyter` too, install with `uv tool install jupyterlab --with-executables-from jupyter-core`.

In **Spyder**, set **Preferences → Python interpreter** to `.venv/bin/python` of the repo.

For a one-off session without a global install, `uv run --with jupyterlab jupyter lab` adds JupyterLab to a temporary environment on top of `.venv`, without touching `pyproject.toml`.

> [!warning]
> Notebooks store their outputs, tables and plots included, inside the `.ipynb` file. Keep them in the data folder (e.g. `BP_HOME/notebooks/`), **_never in the repository_**.

> [!note]
> **spyder-kernels** must match the Spyder version (Spyder 6 needs spyder-kernels 3). The registered Jupyter kernel points to the absolute path of `.venv/bin/python`, so register it again after moving the repo folder.

### Bumping the version

The version lives in one place: `version` in `pyproject.toml`. `bp --version` reads it from the installed package metadata, so there is **_no version string in the code_** to update.

The version follows **semantic versioning** (`MAJOR.MINOR.PATCH`):

| Bump    | When                                         | Example       |
| :------ | :------------------------------------------- | :------------ |
| `patch` | Bug fixes and small changes                  | 0.0.1 → 0.0.2 |
| `minor` | New features or commands                     | 0.0.2 → 0.1.0 |
| `major` | Changes that break existing data or commands | 0.1.0 → 1.0.0 |

```bash
# 1. Preview the new version without changing anything
uv version --bump patch --dry-run

# 2. Bump it: updates pyproject.toml and uv.lock, then syncs .venv
uv version --bump patch

# 3. Check that bp reports it
uv run bp --version
```

Commit `pyproject.toml` and `uv.lock` together with the changes the bump belongs to. Then tag the commit and push both.

```bash
# 4. Commit the bump with its change
git add pyproject.toml uv.lock
git commit -m "Bump version"

# 5. Tag the commit with the new version, e.g. v0.1.0
git tag -a "v$(uv version --short)" -m "Version $(uv version --short)"

# 6. Push the commit and its tag
git push --follow-tags
```

### Upgrading Python and packages

An upgrade touches up to three project files, and **uv** edits only some of them by itself:

| Upgrade                                    | Command                                           | Changes                                        |
| :----------------------------------------- | :------------------------------------------------ | :--------------------------------------------- |
| Python patch release, e.g. 3.15.2 → 3.15.3 | `uv python upgrade 3.15`                          | Only uv's Python folder, no project file       |
| Python minor release, e.g. 3.15 → 3.16     | `uv python pin 3.16`, then edit `requires-python` | `.python-version`, `pyproject.toml`, `uv.lock` |
| Packages                                   | `uv sync --upgrade`                               | `uv.lock` and `.venv`, not `pyproject.toml`    |
| Minimum version of a package               | `uv add NAME` again                               | `pyproject.toml` and `uv.lock`                 |

#### Where versions are recorded

- **Requirements** in `pyproject.toml`: the lowest package versions **bp** needs (`pandas>=3.1.2`) and the Python versions it supports (`requires-python`). They are limits, not the installed versions.
- **Exact versions** in `uv.lock`: one version of every package, including indirect ones, picked within those limits. `uv sync` installs exactly these.
- **Python version** in `.python-version`: the interpreter `.venv` is built from. It must satisfy `requires-python`.

#### What a package upgrade changes

`uv sync --upgrade` picks the newest versions the requirements allow and writes them **_only to `uv.lock`_**, then syncs `.venv`. `pyproject.toml` stays as it is:

- **Reviewable**: the `uv.lock` diff shows every version that changed, and committing it gives every machine the same upgrade.
- **Easy to undo**: `git restore uv.lock && uv sync` brings back the previous versions.
- **Old minimums stay**: `pyproject.toml` still says `pandas>=3.1.2` after the lock moved to a newer pandas. This is harmless, because the lock decides what is installed. Raise a minimum only when **bp** starts to need a newer feature: `uv add NAME` again writes the locked version as the new minimum.
- **No upper limits**: the requirements have only lower bounds, so an upgrade can jump to a new major version (e.g. pandas 3 → 4). Preview it with `uv lock --upgrade --dry-run` and read the release notes of major jumps.

#### What a Python upgrade changes

- **Patch release**: `uv python upgrade 3.15` installs the newest 3.15.x in uv's own Python folder. `.venv` links to uv's `cpython-3.15` folder, not to one patch release, so it uses the new patch **_without a rebuild_**.
- **Minor release**: `uv python pin 3.16` writes `.python-version`, and the next `uv sync` rebuilds `.venv` with the new interpreter. Raise `requires-python` by hand at the same time:
  - **Ruff** takes its target Python from `requires-python`, so its `UP` rules allow the new syntax only after the raise.
  - `uv.lock` holds package files for every Python that `requires-python` allows. Raising it drops the files for older versions and shrinks the lock.
  - Code that uses new syntax can't be installed on an older Python by mistake.

> [!warning]
> A new Python minor release works only once every package offers a **wheel** (prebuilt package) for it. Without one, uv builds the package from source, which is slow and often fails. Check before pinning; the command prints an error if a wheel is missing:
>
> ```bash
> uv pip compile pyproject.toml --group dev --python-version 3.16 --only-binary :all: > /dev/null
> ```

#### Upgrade steps

```bash
# 1. Preview the package upgrades without changing anything
uv lock --upgrade --dry-run

# 2. New Python minor release only: check that every package has a wheel for it
uv pip compile pyproject.toml --group dev --python-version 3.16 --only-binary :all: > /dev/null

# 3. New Python minor release only: pin it, then raise requires-python in pyproject.toml
uv python pin 3.16

# 4. Upgrade the packages in uv.lock and rebuild .venv
uv sync --upgrade

# 5. Check the code and run bp
uv run ruff check src && uv run pyright && uv run bp --help
```

A global **bp** tool needs a reinstall after an upgrade (see "Installing bp as a global tool").

### uv command reference

#### Project and environment

| Command                   | Purpose                                                                              |
| :------------------------ | :----------------------------------------------------------------------------------- |
| `uv init --package NAME`  | Create a new project with the src layout                                             |
| `uv sync [--no-dev]`      | Create or update `.venv` to match `uv.lock`, excl. development tools with `--no-dev` |
| `uv run <CMD>`            | Run command in the project environment                                               |
| `uv run python`           | Open a Python shell in the project environment                                       |
| `uv python list`          | Show installed and available Python versions                                         |
| `uv python install 3.15`  | Install another Python version                                                       |
| `uv python upgrade 3.15`  | Install the newest patch release of a Python version                                 |
| `uv python pin 3.15`      | Set the project's Python version in `.python-version`                                |
| `uv tool list`            | Show globally installed tools                                                        |
| `uv version [--short]`    | Show the project version                                                             |
| `uv version --bump patch` | Bump the version (`major`, `minor`, `patch`)                                         |

#### Packages

| Command                          | Purpose                                                                                  |
| :------------------------------- | :--------------------------------------------------------------------------------------- |
| `uv add NAME`                    | Add a dependency to `pyproject.toml`, lock and install it                                |
| `uv add --dev NAME`              | Add a development-only dependency                                                        |
| `uv remove NAME`                 | Remove a dependency                                                                      |
| `uv lock --upgrade --dry-run`    | Show which dependencies an upgrade would change                                          |
| `uv lock --upgrade`              | Upgrade all dependencies to the newest allowed versions                                  |
| `uv lock --upgrade-package NAME` | Upgrade one dependency                                                                   |
| `uv sync --upgrade`              | Upgrade all dependencies and sync `.venv` in one step                                    |
| `uv tree`                        | Show the dependency tree                                                                 |
| `uv tree --outdated --depth 1`   | Show which direct dependencies have newer versions e.g. `pandas v3.1.2 (latest: v3.2.0)` |
| `uv pip list`                    | List the packages installed in `.venv` with their versions                               |
| `uv pip show NAME`               | Show one installed package: version, location, requirements                              |
| `uv pip check`                   | Check that the installed packages are compatible                                         |

The commands work on two different things:

- **Project files**: `uv add`, `uv remove` and `uv lock` change `pyproject.toml` and `uv.lock`; `uv sync` then makes `.venv` match them.
- **Installed packages**: the `uv pip` commands look at what is **_actually installed_** in `.venv`, whatever the project files say.

> [!warning]
> Add packages with `uv add`, not `uv pip install`. `uv pip install` changes only `.venv`, so the next `uv sync` removes the package again.

## Checking and formatting code

Three development tools keep the code consistent and catch mistakes. They use **static analysis**: they read the source code without running it. All three are configured in `pyproject.toml`:

| Tool        | Job                                                                                     | Config section   |
| :---------- | :-------------------------------------------------------------------------------------- | :--------------- |
| **yapf**    | **Formatter**: rewrites the layout (line breaks, indentation, spacing)                  | `[tool.yapf]`    |
| **Ruff**    | **Linter**: finds unused imports, undefined names and common bug patterns               | `[tool.ruff]`    |
| **Pyright** | **Type checker**: finds values of the wrong type, e.g. `None` where a `str` is required | `[tool.pyright]` |

All three are in the `dev` dependency group, so `uv sync` installs them and `uv run` runs them from `.venv`.

### Running the tools

Run them in this order: format first, so the linter and the type checker see the final code.

```bash
# 1. Format: preview the changes, then apply them
uv run yapf --diff src/bp_report/cli.py
uv run yapf --in-place src/bp_report/cli.py

# 2. Lint
uv run ruff check src/bp_report/cli.py

# 3. Check types
uv run pyright src/bp_report/cli.py
```

For the whole package, pass the folder instead of a file. **yapf** also needs `--recursive`:

```bash
uv run yapf --diff --recursive src/
uv run yapf --in-place --recursive src/
uv run ruff check src/
uv run pyright src/
```

> [!tip]
> Join commands with `;` to run every tool and see all problems at once:
>
> ```bash
> uv run ruff check src/; uv run pyright src/
> # Or specify a particular file
> f=src/; uv run ruff check "$f"; uv run pyright "$f"
> ```

More **Ruff** commands:

| Command                               | Purpose                                                 |
| :------------------------------------ | :------------------------------------------------------ |
| `uv run ruff check --fix src/`        | Fix the issues Ruff can fix itself, e.g. unused imports |
| `uv run ruff check --statistics src/` | Count the issues per rule                               |
| `uv run ruff rule B905`               | Explain a rule by its code                              |

### What the configuration does

- **yapf**: PEP 8 style with 88 columns and closing brackets on their own line. The project's `[tool.yapf]` takes precedence over a personal yapf style file, so the code is formatted the same way on every machine.
- **Ruff**: Ruff's default rules (syntax errors, unused and undefined names) plus **Bugbear** (`B`, likely bugs), import sorting (`I`) and syntax upgrades for Python 3.13 (`UP`).
- **Pyright**: the `basic` checking level, using the packages in `.venv`. **Pylance**, the Python extension in **VS Code**, is built on Pyright and reads the same section, so the editor and the command line report the same problems. **pandas-stubs** gives Pyright the pandas types; without it, most pandas code shows false errors.

> [!warning]
> Don't use `ruff format`. It formats like **black** and would **_undo the yapf layout_**, e.g. by putting every argument on its own line.

> [!note]
> By default, Pylance checks **_only the files open in the editor_**. Run `uv run pyright src/` to see the problems in all modules.

## Testing

The tests use **pytest** and live in `tests/`. They check results, not looks: averages, parsing and merging are compared with expected values, while the PDF layout is checked by eye.

```bash
# Run all tests; -v lists every test, -x stops at the first failure
uv run pytest
uv run pytest -v
uv run pytest -x

# Run one file, or only the tests whose names contain a word
uv run pytest tests/test_data.py
uv run pytest -k merge
```

### Test files

| File              | Kind        | What it checks                                                          |
| :---------------- | :---------- | :---------------------------------------------------------------------- |
| `conftest.py`     | Setup       | Points `BP_HOME` at a temporary folder for the whole run                |
| `test_stats.py`   | Unit tests  | Daily and period averages, percentiles, days over the limit             |
| `test_data.py`    | Unit tests  | Header, date, time and flag parsing, plausibility, merging, master file |
| `test_datadir.py` | Unit tests  | Data folder from `BP_HOME` or the cache, missing or unset folder, paths |
| `test_cli.py`     | Smoke tests | Every `bp` command on the demo data folder, `--demo` rebuilds           |

- **Unit tests** call one function with a few hand-made rows, so every expected value can be checked on paper. They run in under a second.
- **Smoke tests** run the real `bp` command in its own process on synthetic data from `demo.py`. They take a few seconds, mostly for starting Python and drawing the PDFs.

> [!important]
> Tests **_never use the real data folder_**: `conftest.py` points `BP_HOME` at a temporary folder for the whole run, and the smoke tests pass their own temporary folder to every command. The header of each run shows the folder in use.

### Writing tests

- Write expected values in the test as literals worked out by hand, never computed with the code under test.
- Use `@pytest.mark.parametrize` for the same check on many inputs, and the `tmp_path` fixture for a test that writes files.
- After an intended change to a formula or rule, update the affected expected values in the same commit.

## Package layout

### Why src/bp_report/

The code lives two folders deep, and each folder has its own job:

- **`bp_report/`** is the **import package**: its name is what code imports (`from bp_report import stats`).\
  It is the project name `bp-report` with `-` replaced by `_`, because Python names can't contain `-`. The **uv_build** backend looks for the package under exactly this name.
- **`src/`** keeps the package **_off the import path_** of the repo root. Python can import `bp_report` only from the install in `.venv`, so the code always runs the way the `bp` command runs it, never from a stray folder by accident.

> [!note]
> **Why not a flat `bp_report/` or a bare `src/`?**
>
> A flat `bp_report/` in the repo root (the "flat layout") works too, but Python then imports it straight from the current folder, which can hide packaging mistakes until the code runs somewhere else.
>
> A bare `src/` with the modules directly inside makes `src` the package name: imports would read `from src import stats`, and the installed package would be called `src`, clashing with any other project that does the same.

> [!tip]
> The **src layout** pays off once a `tests/` suite is added next to `src/`: tests import the installed `bp_report`, exactly as the `bp` command does. They can point `BP_HOME` at a temporary data folder, because an environment variable wins over `.env`.

### From the bp command to cli.main()

The `bp` command is declared in `pyproject.toml`:

```toml
[project.scripts]
bp = "bp_report.cli:main"
```

1. `uv sync` installs the project and generates a small launcher, `.venv/bin/bp`.
2. The launcher runs `from bp_report.cli import main` and calls `main()`.
3. `main()` parses the arguments with the **argparse** parser from `cli_args.py` and calls the matching `cmd_*` function.
4. Each `cmd_*` function calls the modules that do the work.
