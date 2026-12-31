from datetime import datetime, timezone

import pytest
from flower_garden import db, server, engine


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"shop_logic.sqlite3")
    db.init_db()
    now=datetime(2026,6,1,tzinfo=timezone.utc).isoformat()
    monkeypatch.setattr(server, "now_utc", lambda: datetime.fromisoformat(now))
    monkeypatch.setattr(engine, "now_utc", lambda: datetime.fromisoformat(now))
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


def test_all_shop_items_have_real_discoverable_actions():
    from flower_garden import multiplayer
    for item in server.get_shop_catalog():
        assert item["purpose"] and item["effects"] and item["limits"] and item["consumption_unit"]
        names = {action["action"] for action in item["use_actions"]}
        assert names and all(server.mcp._tool_manager.get_tool(name) for name in names), item
        found = multiplayer.world_actions(item["item_id"], balcony="solo")["actions"]
        assert names <= {action["action"] for action in found}, item


def test_audit_slow_release_is_incremental_and_idempotent(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import care
    pot, _, batch_id = _setup(tmp_path, monkeypatch)
    assert server.buy_item("fertilizer_slow")["ok"]
    before = server.inspect_plant(1)
    assert server.apply_solid_fertilizer(pot, "fertilizer_slow", 100)["per_plant_nutrient_gain"] == 0
    with db.connect() as c:
        batch = dict(c.execute("SELECT * FROM soil_batches WHERE id=?", (batch_id,)).fetchone())
        initial = batch["nitrogen"]
        start = server.now_utc()
        care.release_feed(c, batch, start+timedelta(days=5))
        assert batch["nitrogen"] == pytest.approx(initial+.6)
        care.release_feed(c, batch, start+timedelta(days=5))
        assert batch["nitrogen"] == pytest.approx(initial+.6)
        care.release_feed(c, batch, start+timedelta(days=30))
        assert batch["nitrogen"] == pytest.approx(initial+3)
        assert not care.feed_status(c, batch_id)
    assert before["alive"]


def test_audit_equipment_and_soil_recovery(tmp_path, monkeypatch):
    from flower_garden import care, soil, plant_health
    pot, plant, batch = _setup(tmp_path, monkeypatch)
    tool = lambda name: server.mcp._tool_manager.get_tool(name).fn
    assert server.buy_item("plant_stakes")["ok"]
    assert server.install_plant_support(plant, "plant_stakes")["ok"]
    assert next(x for x in server.get_inventory() if x["item_id"]=="plant_stakes")["stakes_available"] == 4
    assert tool("remove_equipment")("support", plant)["recovered"]
    assert next(x for x in server.get_inventory() if x["item_id"]=="plant_stakes")["stakes_available"] == 5
    assert server.buy_item("shade_cloth")["ok"]
    assert server.install_pot_cover(pot, "shade_cloth")["ok"]
    assert server.get_pot_equipment(pot)["equipment"]
    assert tool("remove_equipment")("cover", pot, "shade_cloth")["recovered"]
    assert not server.get_pot_equipment(pot)["equipment"]
    assert server.buy_item("sticky_traps")["ok"]
    assert tool("install_sticky_trap")(pot)["open_pack_remaining"] == 9
    assert not tool("install_sticky_trap")(pot)["ok"]
    assert server.get_pot_equipment(pot)["sticky_trap"]["active"]
    with db.connect() as c:
        assert plant_health.sticky_trap_risk(c, pot, "2026-06-02T00:00:00+00:00", 40) == 22
        assert plant_health.sticky_trap_risk(c, pot, "2026-06-09T00:00:00+00:00", 40) == 40
    original_drainage = server.get_soil_status(pot)["soil_batch"]["drainage"]
    assert tool("loosen_soil")(pot)["drainage"] > original_drainage
    assert not tool("loosen_soil")(pot)["ok"]
    assert server.buy_item("perlite", .5)["ok"]
    assert tool("amend_soil")(pot, .5)["ok"]
    with db.connect() as c:
        c.execute("UPDATE plants SET water=99 WHERE id=?", (plant,))
        c.execute("UPDATE soil_batches SET ph=7.5 WHERE id=?", (batch,))
    assert care.drainage(99, {"drainage":90}) < care.drainage(99, {"drainage":30})
    assert tool("rescue_waterlogged_pot")(pot)["ok"]
    assert server.inspect_plant(plant)["water"] <= 68
    untreated = soil.iron_risk(server.get_soil_status(pot)["soil_batch"], "gardenia")
    assert server.buy_item("fertilizer_iron")["ok"]
    assert server.apply_solid_fertilizer(pot, "fertilizer_iron", 100)["ok"]
    assert soil.iron_risk(server.get_soil_status(pot)["soil_batch"], "gardenia") < untreated


def test_audit_hanging_and_label_reuse(tmp_path, monkeypatch):
    pot, plant, _ = _setup(tmp_path, monkeypatch)
    tool = lambda name: server.mcp._tool_manager.get_tool(name).fn
    assert server.buy_item("pot_hanging", 2)["ok"]
    assert server.create_pot("pot_hanging", hang_height_cm=120)["hang_height_cm"] == 120
    assert not server.create_pot("pot_hanging", hang_height_cm=140)["ok"]
    assert server.create_pot("pot_hanging", x_cm=80, hang_height_cm=140)["ok"]
    assert server.buy_item("plant_labels")["ok"]
    assert tool("label_garden_item")("plant", plant, "试种")["ok"]
    assert tool("label_garden_item")("plant", plant, "已开花")["ok"]
    assert server.inspect_plant(plant)["label"] == "已开花"
    with db.connect() as c:
        assert c.execute("SELECT remaining FROM opened_supplies WHERE item_id='plant_labels'").fetchone()[0] == 19


def test_audit_support_changes_wind_damage_and_training():
    from flower_garden.care import support_effect
    bare, _ = support_effect(None, 105, .92, "jasmine")
    staked, stake_guide = support_effect("plant_stakes", 105, .92, "jasmine")
    small, small_guide = support_effect("trellis_small", 105, .92, "jasmine")
    large, large_guide = support_effect("trellis_large", 105, .92, "jasmine")
    assert large < staked < small < bare
    assert stake_guide == 0 < small_guide < large_guide


def test_audit_spray_preserves_manual_watering(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert server.buy_item("seedling_tray")["ok"]
    tray = server.create_seedling_tray()["tray_id"]
    assert server.buy_item("soil_seedling", 1.5)["ok"]
    assert server.fill_seedling_tray(tray)["ok"]
    seed = server.sow_seedling(tray, "marigold", 1)["seedling_id"]
    spray = server.mcp._tool_manager.get_tool("mist_seedlings").fn
    assert not spray(tray, [seed])["ok"]
    assert server.buy_item("spray_bottle")["ok"]
    with db.connect() as c:
        c.execute("UPDATE seedlings SET moisture=50 WHERE id=?", (seed,))
    assert spray(tray, [seed], 2)["seedlings"][0]["moisture"] == 55
    assert server.water_seedling(seed, 2)["moisture"] == 60


def test_legacy_sticky_traps_migrate_only_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    with db.connect() as c:
        c.execute("CREATE TABLE medicine_bottles(id INTEGER PRIMARY KEY,item_id TEXT,expires TEXT,opened TEXT,uses_left INTEGER,status TEXT)")
        c.execute("UPDATE inventory SET quantity=1 WHERE item_id='sticky_traps'")
        c.executemany("INSERT INTO medicine_bottles VALUES(?, 'sticky_traps','2099-01-01',NULL,?,?)",
                      [(1, 3, "sealed"), (2, 2, "open")])
    db.init_db()
    db.init_db()
    trap = next(i for i in server.get_inventory() if i["item_id"] == "sticky_traps")
    assert trap["quantity"] == 1 and trap["opened_units"] == 2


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
