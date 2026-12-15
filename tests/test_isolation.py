"""The suite must never open the real ~/.jobtrack database or write its logs.

A test that calls jt without setting JT_DB used to open the user's own
database read-write (found 2026-12-15 via test_version_reports_commit_and_schema).
conftest.py points every default path at a per-test temp directory.
"""
import os
from pathlib import Path

import jt

REAL_HOME_JT = Path.home() / ".jobtrack"


def test_default_database_is_not_the_users_real_one():
    assert not jt.db_path().resolve().is_relative_to(REAL_HOME_JT.resolve())


def test_default_log_dir_is_not_the_users_real_one():
    log_dir = Path(os.environ.get("JT_LOG_DIR", str(REAL_HOME_JT / "logs")))
    assert not log_dir.resolve().is_relative_to(REAL_HOME_JT.resolve())


def test_a_command_without_jt_db_leaves_the_real_database_untouched(capsys):
    real = REAL_HOME_JT / "jobs.db"
    before = real.stat().st_mtime_ns if real.exists() else None
    jt.main_args(["version", "--json"])
    capsys.readouterr()
    after = real.stat().st_mtime_ns if real.exists() else None
    assert before == after
