from datetime import datetime, timezone

from flower_garden import db, server


def _prepare_medium_pot(conn):
    now=datetime(2026,6,1,tzinfo=timezone.utc).isoformat()
    batch=conn.execute(
        """INSERT INTO soil_batches(name,volume_l,ph,organic_matter,drainage,aeration,
           nitrogen,phosphorus,potassium,salinity,disease_load,created_at)
           VALUES('通用营养土',8,6.5,35,65,65,65,55,60,5,0,?)""",(now,)
    ).lastrowid
    pot=conn.execute(
        """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,soil_batch_id)
           VALUES('pot_medium',8,8,100,900,?)""",(batch,)
    ).lastrowid
    conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('seed_daisy',10)")
    return pot


def test_medium_pot_supports_multiple_plants_until_root_space_is_full(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"multi_pot.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id=_prepare_medium_pot(conn)

    first=server.plant_seed("daisy",pot_id)
    second=server.plant_seed("daisy",pot_id)
    third=server.plant_seed("daisy",pot_id)
    fourth=server.plant_seed("daisy",pot_id)

    assert first["ok"] and second["ok"] and third["ok"]
    assert first["pot_plant_count"] == 1
    assert third["pot_plant_count"] == 3
    assert not fourth["ok"]
    assert "根系空间不足" in fourth["error"]
    garden=server.get_garden_status()
    pot=next(x for x in garden["pots"] if x["id"]==pot_id)
    assert pot["plant_count"]==3
    assert len(pot["plants"])==3
    assert pot["root_space_used_l"]==6.3


def test_top_dressing_allowed_with_plants_and_soil_status_lists_each_species(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"top_dressing.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id=_prepare_medium_pot(conn)
        conn.execute("UPDATE pots SET item_id='pot_large',capacity_l=15 WHERE id=?",(pot_id,))
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('soil_basic',2)")
    planted=server.plant_seed("daisy",pot_id)
    assert planted["ok"]
    topped=server.fill_pot(pot_id,1,"soil_basic")
    assert topped["ok"]
    status=server.get_soil_status(pot_id)
    assert status["ok"]
    assert status["plant_count"]==1
    assert status["plants"][0]["plant_id"]==planted["plant_id"]
    assert status["soil_volume_l"]==9


def test_uprooted_plant_no_longer_consumes_pot_space_or_blocks_soil_replacement(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"uprooted.sqlite3")
    db.init_db()
    with db.connect() as conn:
        pot_id=_prepare_medium_pot(conn)
        conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
            alive,stage,root_volume_l,uprooted) VALUES('daisy',?,?,?,0,'dead',3,1)""",
            (pot_id,datetime.now(timezone.utc).isoformat(),datetime.now(timezone.utc).isoformat()))
        used,count=server._pot_root_space(conn,pot_id)
        assert used==0 and count==0
    replaced=server.replace_soil(pot_id)
    assert replaced["ok"]
    assert replaced["ready_for_new_substrate"]
