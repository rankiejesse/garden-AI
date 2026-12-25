from datetime import datetime, timezone

from flower_garden import db, engine, server


def _make_pot_and_plants(conn):
    now=datetime(2026,6,1,tzinfo=timezone.utc).isoformat()
    pot_id=conn.execute(
        """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
           VALUES('pot_medium',8,8,100,900)"""
    ).lastrowid
    short_id=conn.execute(
        """INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
           height_cm,canopy_cm,root_volume_l)
           VALUES('daisy',?,?,?,?,?,?)""",
        (pot_id,now,now,20,40,3)
    ).lastrowid
    tall_id=conn.execute(
        """INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
           height_cm,canopy_cm,root_volume_l)
           VALUES('rose',?,?,?,?,?,?)""",
        (pot_id,now,now,60,40,12)
    ).lastrowid
    return pot_id,short_id,tall_id


def test_shared_pot_canopy_reports_crowding_and_shades_shorter_plant(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"canopy.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id,short_id,tall_id=_make_pot_and_plants(conn)
        status=engine.shared_pot_canopy_status(conn,pot_id)

    assert status["plant_count"]==2
    assert status["canopy_cover_ratio"]>1.0
    assert status["overcrowded"] is True
    plants={p["plant_id"]:p for p in status["plants"]}
    assert plants[short_id]["light_factor"] < plants[tall_id]["light_factor"]
    assert plants[short_id]["shade_pressure"] > 0
    assert plants[tall_id]["light_factor"] < 1.0


def test_uprooted_and_dead_plants_do_not_cast_canopy_shade(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"canopy_removed.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id,short_id,tall_id=_make_pot_and_plants(conn)
        conn.execute("UPDATE plants SET uprooted=1 WHERE id=?",(tall_id,))
        status=engine.shared_pot_canopy_status(conn,pot_id)

    assert status["plant_count"]==1
    assert status["plants"][0]["plant_id"]==short_id
    assert status["plants"][0]["light_factor"]==1.0


def test_canopy_status_mcp_reports_each_plant(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"canopy_mcp.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id,short_id,tall_id=_make_pot_and_plants(conn)
    status=server.get_pot_canopy_status(pot_id)
    assert status["ok"]
    assert status["plant_count"]==2
    assert {p["plant_id"] for p in status["plants"]}=={short_id,tall_id}


def test_species_have_distinct_height_and_canopy_growth_profiles():
    from flower_garden.catalog import SPECIES

    assert SPECIES["marigold"]["height_growth_cm_day"] > SPECIES["tulip"]["height_growth_cm_day"]
    assert SPECIES["rose"]["canopy_growth_cm_day"] > SPECIES["tulip"]["canopy_growth_cm_day"]
    assert SPECIES["hydrangea"]["canopy_growth_cm_day"] > 0
