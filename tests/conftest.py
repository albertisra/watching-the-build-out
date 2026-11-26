"""Suite-wide rules.

* The long Phase 4 dry runs are marked ``slow`` (`make test` skips them, `make test-all` runs them). A test is slow
  if it uses a module-scoped dry-run fixture of the Phase 4 or development-sensitivity runs.
* No test may touch the registered fold-0 run log `results/timeline/fold0_runs.csv` (review r3 n12). The path is
  fixed here from the repository root, so a test that redirects `bo.paths.RESULTS` is still checked against the
  real file. Every test fails if the file's existence or content changed during it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from bo import paths

SLOW_FIXTURES = ("dry", "dev_run")
REAL_RUN_LOG = Path(paths.REPO_ROOT) / "results" / "timeline" / "fold0_runs.csv"


def pytest_collection_modifyitems(config, items):
    for item in items:
        if any(f in getattr(item, "fixturenames", ()) for f in SLOW_FIXTURES):
            item.add_marker(pytest.mark.slow)


def _state(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


@pytest.fixture(autouse=True)
def _real_run_log_untouched():
    before = _state(REAL_RUN_LOG)
    yield
    if _state(REAL_RUN_LOG) != before:
        pytest.fail(f"this test wrote to the registered run log {REAL_RUN_LOG} (review r3 n12); redirect "
                    "bo.paths.RESULTS to a temporary directory", pytrace=False)
