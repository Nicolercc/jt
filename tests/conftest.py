"""Keep the test suite away from the user's real ~/.jobtrack.

jt, sync and classify default to ~/.jobtrack for the database, logs and the
Gmail token. A test that forgets to override one of them would open real data.

Two layers (ASCII):

  conftest import ──► JT_LOG_DIR, GOOGLE_TOKEN_PATH → session temp dir
  (before classify.py / sync.py compute LOG_PATH at import time)

  every test ──► JT_DB → tmp_path/jobs.db   (autouse; a test may still
                                              monkeypatch its own JT_DB)

JT_REAL_DB (the read-only real-name guard) is deliberately left alone.
"""
import os
import tempfile
from pathlib import Path

import pytest

_SESSION_HOME = Path(tempfile.mkdtemp(prefix="jt-tests-"))
os.environ["JT_LOG_DIR"] = str(_SESSION_HOME / "logs")
os.environ["GOOGLE_TOKEN_PATH"] = str(_SESSION_HOME / "token.json")
os.environ["JT_DB"] = str(_SESSION_HOME / "jobs.db")


@pytest.fixture(autouse=True)
def _isolated_jt_db(tmp_path, monkeypatch):
    monkeypatch.setenv("JT_DB", str(tmp_path / "jobs.db"))
