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
        last_accrued_at TEXT, rent_due REAL, rent_fraction REAL NOT NULL DEFAULT 0)""")
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    conn.execute("INSERT INTO facility_lease VALUES(1,'small',1,?,?,0,0)",
                 (start.isoformat(),start.isoformat()))
    later=start+timedelta(days=1.5)
    assert accrue_facility_rent(conn,later) == 6.0
    assert accrue_facility_rent(conn,later) == 0.0
    status=facility_status(conn)
    assert status["rent_due"] == 6.0
    assert status["rent_per_day"] == 4.0


def test_frequent_status_polling_does_not_lose_subcent_rent():
    conn=sqlite3.connect(":memory:")
    conn.row_factory=sqlite3.Row
    conn.execute("""CREATE TABLE facility_lease(
        id INTEGER PRIMARY KEY, tier TEXT, active INTEGER, started_at TEXT,
        last_accrued_at TEXT, rent_due REAL, rent_fraction REAL NOT NULL DEFAULT 0)""")
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    conn.execute("INSERT INTO facility_lease VALUES(1,'small',1,?,?,0,0)",
                 (start.isoformat(),start.isoformat()))
    total=0.0
    for minute in range(1,11):
        total += accrue_facility_rent(conn,start+timedelta(minutes=minute))
    status=facility_status(conn)
    assert total == 0.03
    assert status["rent_due"] == 0.03


def test_legacy_garden_rows_survive_additive_migrations(tmp_path, monkeypatch):
    path=tmp_path/"legacy.sqlite3"
    raw=sqlite3.connect(path)
    raw.executescript("""
        CREATE TABLE account(id INTEGER PRIMARY KEY, coins REAL NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE inventory(item_id TEXT PRIMARY KEY, quantity REAL NOT NULL DEFAULT 0);
        CREATE TABLE pots(
            id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, capacity_l REAL NOT NULL,
            soil_l REAL NOT NULL DEFAULT 0, durability REAL NOT NULL,
            footprint_cm2 REAL NOT NULL, occupied_by INTEGER);
        CREATE TABLE plants(
            id INTEGER PRIMARY KEY, species_id TEXT NOT NULL, pot_id INTEGER NOT NULL,
            planted_at TEXT NOT NULL, last_simulated_at TEXT NOT NULL,
            age_hours REAL NOT NULL DEFAULT 0, stage TEXT NOT NULL DEFAULT 'seed',
            health REAL NOT NULL DEFAULT 100, water REAL NOT NULL DEFAULT 55,
            nutrients REAL NOT NULL DEFAULT 60, stress_hours REAL NOT NULL DEFAULT 0,
            severe_stress_hours REAL NOT NULL DEFAULT 0, alive INTEGER NOT NULL DEFAULT 1,
            flower_count INTEGER NOT NULL DEFAULT 0, death_reason TEXT);
        CREATE TABLE flowers(
            id INTEGER PRIMARY KEY, plant_id INTEGER NOT NULL, species_id TEXT NOT NULL,
            harvested_at TEXT NOT NULL, score REAL NOT NULL, freshness REAL NOT NULL DEFAULT 100,
            status TEXT NOT NULL DEFAULT 'inventory', bouquet_id INTEGER);
        CREATE TABLE bouquets(
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, score REAL NOT NULL,
            market_price REAL NOT NULL, actual_price REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'inventory');
        CREATE TABLE transactions(
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, kind TEXT NOT NULL,
            description TEXT NOT NULL, amount REAL NOT NULL, balance_after REAL NOT NULL);
        CREATE TABLE events(
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, plant_id INTEGER,
            event_type TEXT NOT NULL, detail TEXT NOT NULL);
        INSERT INTO account VALUES(1,222.5,'2026-01-01T00:00:00+00:00');
        INSERT INTO pots VALUES(7,'pot_small',2,1.5,80,225,9);
        INSERT INTO plants(id,species_id,pot_id,planted_at,last_simulated_at,age_hours,stage,health,water,nutrients,stress_hours,severe_stress_hours,alive,flower_count)
            VALUES(9,'marigold',7,'2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00',48,'seedling',88,60,55,2,0,1,0);
    """)
    raw.commit()
    raw.close()
    monkeypatch.setattr(db,"DB_PATH",path)

    db.init_db()
    with db.connect() as conn:
        assert conn.execute("SELECT coins FROM account WHERE id=1").fetchone()["coins"] == 222.5
        pot=conn.execute("SELECT * FROM pots WHERE id=7").fetchone()
        plant=conn.execute("SELECT * FROM plants WHERE id=9").fetchone()
        assert pot["occupied_by"] == 9
        assert pot["soil_batch_id"] is None
        assert plant["health"] == 88
        assert plant["root_health"] == 100
        assert plant["branch_count"] == 1
        bouquet_columns={row["name"] for row in conn.execute("PRAGMA table_info(bouquets)")}
        assert {"recipe_id","recipe_name"} <= bouquet_columns
