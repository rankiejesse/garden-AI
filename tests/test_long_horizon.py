from datetime import datetime, timedelta, timezone

from flower_garden import db
from flower_garden import engine


def _make_plant(conn, species_id, start):
    pot_id = conn.execute(
        """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
           VALUES('pot_medium',8,8,100,900)"""
    ).lastrowid
    soil_id = conn.execute(
        """INSERT INTO soil_batches(name,volume_l,ph,organic_matter,drainage,aeration,
           nitrogen,phosphorus,potassium,salinity,disease_load,created_at)
           VALUES('三年压力测试基质',8,6.3,42,68,70,85,80,85,4,0,?)""",
        (start.isoformat(),),
    ).lastrowid
    conn.execute("UPDATE pots SET soil_batch_id=? WHERE id=?", (soil_id, pot_id))
    plant_id = conn.execute(
        """INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,stage,
           health,water,nutrients,alive,root_health,leaf_count)
           VALUES(?,?,?,?,'vegetative',100,85,85,1,100,8)""",
        (species_id, pot_id, start.isoformat(), start.isoformat()),
    ).lastrowid
    return plant_id, soil_id


def test_three_year_perennial_cycle_survives_winter_and_recovers(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "three_year_garden.sqlite3")
    db.init_db()
    monkeypatch.setattr(engine, "advance_plant_health", lambda *args: args[-1])

    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    end = datetime(2029, 6, 1, tzinfo=timezone.utc)
    with db.connect() as conn:
        plant_id, soil_id = _make_plant(conn, "rose", start)
        current = start
        days = 0
        while current < end:
            next_day = min(current + timedelta(days=1), end)
            # Care policy: daily watering/nutrition checks and monthly soil amendment.
            conn.execute("UPDATE plants SET water=85,nutrients=85 WHERE id=?", (plant_id,))
            if days and days % 30 == 0:
                conn.execute(
                    """UPDATE soil_batches SET nitrogen=MAX(nitrogen,70),
                       phosphorus=MAX(phosphorus,65),potassium=MAX(potassium,70),
                       organic_matter=MAX(organic_matter,30) WHERE id=?""",
                    (soil_id,),
                )
            plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
            engine.simulate_plant(conn, plant, now=next_day)
            current = next_day
            days += 1

        final = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        soil = conn.execute("SELECT * FROM soil_batches WHERE id=?", (soil_id,)).fetchone()
        wakeups = conn.execute(
            "SELECT COUNT(*) n FROM events WHERE plant_id=? AND event_type='spring_wakeup'",
            (plant_id,),
        ).fetchone()["n"]
        dormancies = conn.execute(
            "SELECT COUNT(*) n FROM events WHERE plant_id=? AND event_type='dormancy'",
            (plant_id,),
        ).fetchone()["n"]

        print({
            "scenario": "rose_3_year_balcony",
            "days": days,
            "alive": final["alive"],
            "health": round(final["health"], 2),
            "root_health": round(final["root_health"], 2),
            "resilience": round(final["resilience"], 2),
            "soil_npk": [round(soil[k], 2) for k in ("nitrogen", "phosphorus", "potassium")],
            "soil_organic_matter": round(soil["organic_matter"], 2),
            "winter_entries": dormancies,
            "spring_wakeups": wakeups,
            "last_wakeup_year": final["last_season_year"],
        })
        assert final["alive"] == 1, final["death_reason"]
        assert final["health"] > 50
        assert final["root_health"] > 40
        assert wakeups >= 2, f"expected repeated spring recovery, got {wakeups}"
        assert dormancies >= 2, f"expected repeated winter dormancy, got {dormancies}"
        assert final["last_season_year"] >= 2028
        assert final["age_hours"] >= 3 * 365 * 24 - 24
        assert min(soil["nitrogen"], soil["phosphorus"], soil["potassium"],
                   soil["organic_matter"]) >= 0


def test_annual_plant_does_not_survive_past_its_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "annual_lifecycle.sqlite3")
    db.init_db()
    monkeypatch.setattr(engine, "advance_plant_health", lambda *args: args[-1])
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    with db.connect() as conn:
        pot_id = conn.execute(
            """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
               VALUES('pot_small',2,2,100,225)"""
        ).lastrowid
        plant_id = conn.execute(
            """INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,stage,
               health,water,nutrients,alive) VALUES('marigold',?,?,?,'vegetative',100,85,85,1)""",
            (pot_id, start.isoformat(), start.isoformat()),
        ).lastrowid
        current = start
        while current < start + timedelta(days=45):
            next_day = current + timedelta(days=1)
            conn.execute("UPDATE plants SET water=85,nutrients=85 WHERE id=?", (plant_id,))
            plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
            engine.simulate_plant(conn, plant, now=next_day)
            current = next_day
        final = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        assert final["alive"] == 0
        assert final["stage"] == "dead"

# CI regression coverage for multi-year plant lifecycle stability.
