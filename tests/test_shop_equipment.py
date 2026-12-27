from datetime import datetime, timezone

import pytest
from flower_garden import db, server, engine


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"shop_logic.sqlite3")
    db.init_db()
    now=datetime(2026,6,1,tzinfo=timezone.utc).isoformat()
    with db.connect() as conn:
        batch=conn.execute(
            """INSERT INTO soil_batches(name,volume_l,ph,organic_matter,drainage,aeration,
               nitrogen,phosphorus,potassium,salinity,disease_load,created_at)
               VALUES('测试营养土',8,6.2,35,65,70,50,45,50,5,0,?)""",(now,)
        ).lastrowid
        pot=conn.execute(
            """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,soil_batch_id)
               VALUES('pot_large',15,8,100,1600,?)""",(batch,)
        ).lastrowid
        plant=conn.execute(
            """INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,stage,
               health,water,nutrients,alive,root_volume_l)
               VALUES('jasmine',?,?,?,'vegetative',90,65,50,1,8)""",
            (pot,now,now)
        ).lastrowid
        return pot,plant,batch


def test_shop_catalog_includes_new_balcony_equipment_and_fertilizers():
    from flower_garden.catalog import ITEMS
    expected={"pot_hanging","trellis_small","trellis_large","plant_stakes","shade_cloth",
              "frost_cover","insect_net","fertilizer_slow","fertilizer_bloom",
              "fertilizer_iron","soil_meter","seedling_tray","plant_labels","spray_bottle"}
    assert expected.issubset(ITEMS)
    assert ITEMS["pot_hanging"]["capacity_l"]==5
    assert ITEMS["fertilizer_iron"]["kind"]=="solid_fertilizer"


def test_watering_can_targets_plants_and_charges_once_per_pot(tmp_path, monkeypatch):
    pot, first, _ = _setup(tmp_path, monkeypatch)
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    monkeypatch.setattr(engine, "now_utc", lambda: now)
    with db.connect() as conn:
        second_pot = conn.execute(
            "INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2) VALUES('pot_small',2,1,100,225)"
        ).lastrowid
        for pid, water in ((pot, 45), (pot, 90), (second_pot, 40)):
            conn.execute("INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,water) "
                         "VALUES('marigold',?,?,?,?)", (pid, now.isoformat(), now.isoformat(), water))

    assert server.buy_item("watering_can")["ok"]
    assert server.water_plant(first, 12.5)["water"] == 66
    assert next(item for item in server.get_inventory() if item["item_id"] == "watering_can")["durability"] == 100
    result = server.water_with_can(pot_id=pot)
    assert result["pots_watered"] == [pot]
    assert len(result["watered"]) == 2
    assert result["durability"] == 99
    assert result["watered"][0]["amount_ml"] == 112.5
    assert server.water_with_can(pot_id=pot)["durability_spent"] == 0
    assert server.water_with_can(target_pct=0)["durability_spent"] == 0
    assert not server.water_with_can(target_pct=101)["ok"]

    with db.connect() as conn:
        conn.execute("UPDATE watering_can_state SET durability=1")
    batch = server.water_with_can(target_pct=100)
    assert batch["pots_watered"] == [pot]
    assert batch["skipped_pot_ids"] == [second_pot]
    assert batch["broken_cans"] == 1 and batch["durability"] == 0
    assert not server.water_with_can(target_pct=100)["ok"]
    assert server.buy_item("watering_can")["ok"]
    assert server.water_with_can(target_pct=100)["durability"] == 99


def test_install_pot_cover_and_plant_support_consumes_inventory(tmp_path, monkeypatch):
    pot,plant,_=_setup(tmp_path,monkeypatch)
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('shade_cloth',1)")
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('insect_net',1)")
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('trellis_large',1)")
    shade=server.install_pot_cover(pot,"shade_cloth")
    net=server.install_pot_cover(pot,"insect_net")
    support=server.install_plant_support(plant,"trellis_large")
    assert shade["ok"] and net["ok"] and support["ok"]
    assert server.install_pot_cover(pot,"shade_cloth")["ok"] is False
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM pot_equipment WHERE pot_id=?",(pot,)).fetchone()[0]==2
        assert conn.execute("SELECT COUNT(*) FROM plant_equipment WHERE plant_id=?",(plant,)).fetchone()[0]==1


def test_solid_fertilizer_updates_soil_and_all_live_plants(tmp_path, monkeypatch):
    pot,plant,batch=_setup(tmp_path,monkeypatch)
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('fertilizer_bloom',1)")
    result=server.apply_solid_fertilizer(pot,"fertilizer_bloom",50)
    assert result["ok"] and result["plants_fed"]==1
    assert result["used_g"]==50
    with db.connect() as conn:
        soil=conn.execute("SELECT phosphorus,potassium,salinity FROM soil_batches WHERE id=?",(batch,)).fetchone()
        row=conn.execute("SELECT nutrients FROM plants WHERE id=?",(plant,)).fetchone()
        inv=conn.execute("SELECT quantity FROM inventory WHERE item_id='fertilizer_bloom'").fetchone()
    assert soil["phosphorus"]>45 and soil["potassium"]>50 and soil["salinity"]>5
    assert row["nutrients"]>50
    assert inv["quantity"]==pytest.approx(5/6)


def test_soil_meter_reads_existing_soil_without_consuming_it(tmp_path, monkeypatch):
    pot,plant,batch=_setup(tmp_path,monkeypatch)
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES('soil_meter',1)")
    result=server.inspect_soil_with_meter(pot)
    assert result["ok"] and result["soil"]["ph"]==6.2
    assert result["plants"][0]["plant_id"]==plant
    with db.connect() as conn:
        assert conn.execute("SELECT quantity FROM inventory WHERE item_id='soil_meter'").fetchone()[0]==1
