"""
Shared test setup: point BP_HOME at a throwaway folder.

bp commands read BP_HOME when they run and fall back to the repo's .env,
which points at real health data. Setting the variable here keeps every test
run away from it, even a test that forgets to pass its own folder.
"""

import os
import shutil
import tempfile

# Overwrite, not setdefault: a BP_HOME exported in the shell must not leak in
DATA_DIR = tempfile.mkdtemp(prefix="bp-tests-")
os.environ["BP_HOME"] = DATA_DIR


def pytest_report_header() -> str:
    """Show the sandbox data folder in the header of every test run."""
    return f"BP_HOME: {DATA_DIR}"


def pytest_unconfigure() -> None:
    """Remove the sandbox data folder after the test run."""
    shutil.rmtree(DATA_DIR, ignore_errors=True)
