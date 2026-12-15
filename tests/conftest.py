"""
Shared test setup: point BP_HOME at a throwaway folder.

data.py reads BP_HOME when it is imported and falls back to the repo's .env,
which points at real health data. Setting the variable here, before any test
module imports bp_report, keeps every test run away from it.
"""

import os
import shutil
import tempfile

# Overwrite, not setdefault: a BP_HOME exported in the shell must not leak in
BP_HOME = tempfile.mkdtemp(prefix="bp-tests-")
os.environ["BP_HOME"] = BP_HOME


def pytest_report_header() -> str:
    """Show the sandbox data folder in the header of every test run."""
    return f"BP_HOME: {BP_HOME}"


def pytest_unconfigure() -> None:
    """Remove the sandbox data folder after the test run."""
    shutil.rmtree(BP_HOME, ignore_errors=True)
