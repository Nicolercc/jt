"""Lanes are the user's own tags, not a fixed list (schema v9).

    jt add ... --lane design        any short tag: a-z, 0-9, dashes, up to 24
    jt lanes                        tags in use, with counts and focus marks
    jt lanes --focus swe,design     these rank higher in priority and Today
                                    (stored in sync_state, so the CLI, the
                                    panel and notifications all agree)

Upgrading a v8 database rebuilds `applications` and `application_candidates`
without the old CHECK (lane IN ('swe','ops','comms')), keeping every row, id,
index and trigger. A database that already used `swe` keeps `swe` as its
focus lane, so its ranking doesn't change.
"""
from __future__ import annotations

import sqlite3

import pytest

import jt

OLD_APP_CHECK = "CHECK (lane IN ('swe','ops','comms'))"
OLD_CAND_CHECK = "CHECK (lane IS NULL OR lane IN ('swe','ops','comms'))"


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("JT_DB", str(tmp_path / "jobs.db"))
    c = jt.connect()
    yield c
    c.close()


def run(argv, capsys):
    jt.main_args(argv)
    return capsys.readouterr().out


def schema_objects(c) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in c.execute(
        "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


# ---------------------------------------------------------------- any tag

def test_add_accepts_any_short_tag_and_normalizes_it(conn, capsys):
    run(["add", "Globex", "Product Designer", "--lane", " Design "], capsys)
    run(["add", "Initech", "Data Analyst", "--lane", "data-2"], capsys)
    lanes = [r[0] for r in conn.execute("SELECT lane FROM applications ORDER BY id")]
    assert lanes == ["design", "data-2"]


@pytest.mark.parametrize("bad", ["", "my lane", "a/b", "-lead", "x" * 25, "café"])
def test_add_rejects_a_tag_that_is_not_short_and_plain(conn, capsys, bad):
    with pytest.raises(SystemExit):
        run(["add", "Globex", "Designer", "--lane", bad], capsys)
    assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0


def test_the_database_itself_enforces_the_tag_shape(conn):
    with jt.write_txn(conn):
        conn.execute("INSERT INTO applications (company, role, lane, applied_on) "
                     "VALUES ('Globex', 'Designer', 'design', '2026-12-01')")
    for bad in ("Design", "my lane", "", "-x"):
        with pytest.raises(sqlite3.IntegrityError):
            with jt.write_txn(conn):
                conn.execute("INSERT INTO applications (company, role, lane, applied_on) "
                             "VALUES ('Globex', 'Designer', ?, '2026-12-01')", (bad,))


def test_list_and_export_filter_by_a_custom_tag(conn, capsys, tmp_path):
    run(["add", "Globex", "Designer", "--lane", "design"], capsys)
    run(["add", "Initech", "Engineer", "--lane", "swe"], capsys)
    out = run(["list", "--lane", "design"], capsys)
    assert "Globex" in out and "Initech" not in out
    dest = tmp_path / "out.csv"
    run(["export", "--lane", "design", "--out", str(dest)], capsys)
    assert "Globex" in dest.read_text() and "Initech" not in dest.read_text()


# ---------------------------------------------------------------- jt lanes

def test_lanes_lists_tags_in_use_with_counts(conn, capsys):
    for company, lane in [("A Co", "design"), ("B Co", "design"), ("C Co", "pm")]:
        run(["add", company, "Role", "--lane", lane], capsys)
    out = run(["lanes"], capsys)
    assert out.index("design") < out.index("pm")
    assert "2" in out.splitlines()[[i for i, l in enumerate(out.splitlines()) if "design" in l][0]]
    assert jt.lanes_in_use(conn) == ["design", "pm"]


def test_focus_lanes_are_stored_and_can_be_cleared(conn, capsys):
    run(["lanes", "--focus", "Design, pm"], capsys)
    assert jt.focus_lanes(conn) == {"design", "pm"}
    with pytest.raises(SystemExit):
        run(["lanes", "--focus", "bad lane"], capsys)
    assert jt.focus_lanes(conn) == {"design", "pm"}
    run(["lanes", "--focus", ""], capsys)
    assert jt.focus_lanes(conn) == set()


def test_focus_lanes_get_the_higher_priority_base(conn, capsys):
    run(["add", "Globex", "Designer", "--lane", "design"], capsys)
    app = conn.execute("SELECT * FROM applications").fetchone()
    d = jt.derive(conn, app)
    plain = dict(jt.priority_terms(app, d, jt.focus_lanes(conn)))["base"]
    run(["lanes", "--focus", "design"], capsys)
    focused = dict(jt.priority_terms(app, d, jt.focus_lanes(conn)))["base"]
    assert (plain, focused) == (jt.WEIGHTS["other_base"], jt.WEIGHTS["focus_base"])


def test_today_json_lists_the_lanes_in_use(conn, capsys):
    import json
    run(["add", "Globex", "Designer", "--lane", "design"], capsys)
    snap = json.loads(run(["today", "--json"], capsys))
    assert snap["lanes"] == ["design"]


def test_with_no_applications_new_app_choices_offer_a_general_lane(conn):
    assert jt.lane_choices(conn) == ["general"]


# ---------------------------------------------------------------- v8 -> v9

def make_v8_db(path):
    """A database exactly as schema v8 left it: old CHECKs, real rows."""
    c = sqlite3.connect(path)
    c.executescript(jt.KINDS_DDL)
    c.row_factory = sqlite3.Row
    jt._seed_kinds(c)
    c.executescript(jt.SCHEMA.replace(jt.APP_LANE_CHECK, OLD_APP_CHECK)
                             .replace(jt.CANDIDATE_LANE_CHECK, OLD_CAND_CHECK))
    c.execute("INSERT INTO applications (id, company, role, lane, applied_on) "
              "VALUES (7, 'Globex', 'Backend Engineer', 'swe', '2026-11-01')")
    c.execute("INSERT INTO applications (id, company, role, lane, applied_on) "
              "VALUES (9, 'Harbor Bank', 'Analyst', 'ops', '2026-11-02')")
    c.execute("INSERT INTO events (application_id, kind, occurred_on) "
              "VALUES (7, 'confirmed', '2026-11-03')")
    c.execute("INSERT INTO application_candidates (raw_input, company, role, lane) "
              "VALUES ('pasted', 'Initech', 'Engineer', 'comms')")
    c.execute("INSERT OR REPLACE INTO sync_state (key, value) VALUES ('schema_version', '8')")
    c.commit()
    assert OLD_APP_CHECK in c.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'applications'").fetchone()[0]
    c.close()


def test_upgrading_v8_keeps_every_row_id_index_and_trigger(tmp_path, monkeypatch):
    fresh_path, old_path = tmp_path / "fresh.db", tmp_path / "old.db"
    monkeypatch.setenv("JT_DB", str(fresh_path))
    fresh = jt.connect()
    expected_objects = schema_objects(fresh)
    fresh.close()

    make_v8_db(old_path)
    monkeypatch.setenv("JT_DB", str(old_path))
    c = jt.connect()
    assert [tuple(r) for r in c.execute("SELECT id, company, lane FROM applications ORDER BY id")] == \
        [(7, "Globex", "swe"), (9, "Harbor Bank", "ops")]
    assert c.execute("SELECT application_id, kind FROM events").fetchall()[0][:] == (7, "confirmed")
    assert c.execute("SELECT lane FROM application_candidates").fetchone()[0] == "comms"
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert schema_objects(c) == expected_objects
    assert c.execute("SELECT value FROM sync_state WHERE key = 'schema_version'").fetchone()[0] == "9"
    for name in ("applications", "application_candidates"):
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
        assert "'comms'" not in sql
    with jt.write_txn(c):
        c.execute("INSERT INTO applications (company, role, lane, applied_on) "
                  "VALUES ('Northwind Labs', 'Designer', 'design', '2026-12-01')")
    # events stay append-only after the rebuild
    with pytest.raises(sqlite3.DatabaseError):
        with jt.write_txn(c):
            c.execute("DELETE FROM events")
    c.close()


def test_upgrade_carries_the_old_swe_boost_over_as_a_focus_lane(tmp_path, monkeypatch):
    make_v8_db(tmp_path / "old.db")
    monkeypatch.setenv("JT_DB", str(tmp_path / "old.db"))
    c = jt.connect()
    assert jt.focus_lanes(c) == {"swe"}
    c.close()


def test_upgrade_runs_once_and_respects_a_later_focus_choice(tmp_path, monkeypatch, capsys):
    make_v8_db(tmp_path / "old.db")
    monkeypatch.setenv("JT_DB", str(tmp_path / "old.db"))
    jt.connect().close()
    run(["lanes", "--focus", ""], capsys)
    c = jt.connect()
    assert jt.focus_lanes(c) == set()
    c.close()


def test_a_new_database_has_no_focus_lane(conn):
    assert jt.focus_lanes(conn) == set()
