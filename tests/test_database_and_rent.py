import sqlite3
from datetime import datetime, timedelta, timezone

from flower_garden import db
from flower_garden.server import accrue_facility_rent, facility_status

def test_database_initialization_is_repeatable_and_preserves_account(tmp_path, monkeypatch):
    path=tmp_path/"garden.sqlite3"
    monkeypatch.setattr(db,"DB_PATH",path)
    db.init_db()
    with db.connect() as conn:
        conn.execute("UPDATE account SET coins=123.45 WHERE id=1")
    db.init_db()
    with db.connect() as conn:
        assert conn.execute("SELECT coins FROM account WHERE id=1").fetchone()["coins"] == 123.45
        tables={r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"plants","pots","soil_batches","soil_history","facility_lease","transactions"} <= tables

def test_rent_accrues_by_elapsed_time_without_double_counting():
    conn=sqlite3.connect(":memory:")
    conn.row_factory=sqlite3.Row
    conn.execute("""CREATE TABLE facility_lease(
        id INTEGER PRIMARY KEY, tier TEXT, active INTEGER, started_at TEXT,
        last_accrued_at TEXT, rent_due REAL)""")
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    conn.execute("INSERT INTO facility_lease VALUES(1,'small',1,?,?,0)",
                 (start.isoformat(),start.isoformat()))
    later=start+timedelta(days=1.5)
    assert accrue_facility_rent(conn,later) == 6.0
    assert accrue_facility_rent(conn,later) == 0.0
    status=facility_status(conn)
    assert status["rent_due"] == 6.0
    assert status["rent_per_day"] == 4.0
