"""Isolate the standard test run from retained, potentially inaccessible artifacts."""
from pathlib import Path
from tempfile import mkdtemp


def pytest_configure(config):
    base = config.option.basetemp
    if base and Path(base) == Path(".tmp/pytest"):
        # Keep explicitly named acceptance directories unchanged; never delete old runs.
        config.option.basetemp = mkdtemp(prefix="pytest-run-", dir=".tmp")
