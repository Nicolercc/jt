"""The scheduled-job installer works for anyone, not just the original author.

    install-launchd.sh
      launchd/jt.<job>.plist.template ──render──► ~/Library/LaunchAgents/<prefix>.<job>.plist
                                                   Label = <prefix>.<job>
      prefix = $JT_LAUNCHD_PREFIX, default "local.jt"

It refuses to install a second copy of the jobs for the same checkout under a
different name, which would run every sync twice.
"""
from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "scripts/install-launchd.sh"
SHIPPED = [ROOT / "jt.py", ROOT / "README.md", *sorted((ROOT / "launchd").iterdir()),
           *sorted((ROOT / "scripts").glob("*.sh"))]


def install(home: Path, prefix: str | None = None):
    env = {**os.environ, "HOME": str(home)}
    env.pop("JT_HOME", None)
    env.pop("JT_LAUNCHD_PREFIX", None)
    if prefix is not None:
        env["JT_LAUNCHD_PREFIX"] = prefix
    return subprocess.run(["bash", str(INSTALL)], capture_output=True, text=True, env=env)


def agents(home: Path) -> list[str]:
    d = home / "Library/LaunchAgents"
    return sorted(p.name for p in d.glob("*.plist")) if d.exists() else []


def test_shipped_files_name_no_person_or_cohort():
    for path in SHIPPED:
        text = path.read_text().lower().replace("github.com/nicolercc/", "")  # the repo's own address
        assert "nicole" not in text, path
        assert "pursuit" not in text, path


def test_default_install_uses_a_neutral_prefix(tmp_path):
    r = install(tmp_path)
    assert r.returncode == 0, r.stderr
    assert agents(tmp_path) == ["local.jt.daily-stale.plist", "local.jt.sync.plist"]
    for name in agents(tmp_path):
        plist = plistlib.loads((tmp_path / "Library/LaunchAgents" / name).read_bytes())
        assert plist["Label"] == name.removesuffix(".plist")
        assert "__" not in (tmp_path / "Library/LaunchAgents" / name).read_text()
        assert plist["ProgramArguments"][0].startswith(str(ROOT))


def test_custom_prefix_names_the_jobs_and_their_logs(tmp_path):
    r = install(tmp_path, "com.example.jt")
    assert r.returncode == 0, r.stderr
    assert agents(tmp_path) == ["com.example.jt.daily-stale.plist", "com.example.jt.sync.plist"]
    plist = plistlib.loads((tmp_path / "Library/LaunchAgents/com.example.jt.sync.plist").read_bytes())
    assert plist["Label"] == "com.example.jt.sync"
    assert plist["StandardOutPath"].endswith("/logs/com.example.jt.sync.out.log")


def test_rejects_a_prefix_that_is_not_a_launchd_label(tmp_path):
    r = install(tmp_path, "bad prefix/../x")
    assert r.returncode != 0 and "JT_LAUNCHD_PREFIX" in r.stderr
    assert agents(tmp_path) == []


def test_reinstalling_with_the_same_prefix_is_fine(tmp_path):
    assert install(tmp_path).returncode == 0
    r = install(tmp_path)
    assert r.returncode == 0, r.stderr
    assert agents(tmp_path) == ["local.jt.daily-stale.plist", "local.jt.sync.plist"]


def test_refuses_a_second_copy_of_the_jobs_under_another_name(tmp_path):
    assert install(tmp_path, "old.name.jt").returncode == 0
    r = install(tmp_path)                       # default prefix, same checkout
    assert r.returncode != 0
    assert "JT_LAUNCHD_PREFIX=old.name.jt" in r.stderr
    assert agents(tmp_path) == ["old.name.jt.daily-stale.plist", "old.name.jt.sync.plist"]
