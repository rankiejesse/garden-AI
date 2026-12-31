from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from flower_garden import db, multiplayer, server
from flower_garden.environment import balcony_settings


def action(name, **args):
    return server.mcp._tool_manager.get_tool(name).fn(**args)


def test_permanent_tiers_debit_and_extend_existing_placement(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path/"expansion.sqlite3")
    now = [datetime(2026,4,1,tzinfo=timezone.utc)]
    monkeypatch.setattr(server, "now_utc", lambda:now[0])
    db.init_db()
    assert not server.buy_balcony_expansion(1)["ok"]
    assert not server.buy_balcony_expansion(2)["ok"]
    with db.connect() as c:
        c.execute("UPDATE account SET coins=15500")
    assert server.buy_item("pot_small",3)["ok"]
    original = server.create_pot("pot_small",x_cm=20,y_cm=10)["pot_id"]
    assert not server.create_pot("pot_small",x_cm=220,y_cm=60)["ok"]
    assert not server.buy_balcony_expansion(2)["ok"]
    before = server.get_garden_status()["coins"]
    level_one = server.buy_balcony_expansion(1)
    assert level_one["balance"] == before-3000
    assert (level_one["floor_area_m2"],level_one["load_limit_kg"]) == (6,280)
    assert not server.buy_balcony_expansion(1)["ok"]
    assert server.create_pot("pot_small",x_cm=220,y_cm=60)["ok"]
    assert not server.create_pot("pot_small",x_cm=250,y_cm=60)["ok"]
    assert server.buy_item("fungus_box")["ok"]
    assert action("create_fungus_box",x_cm=200,y_cm=0)["ok"]
    level_two = server.buy_balcony_expansion(2)
    assert level_two["cost"] == 7000 and level_two["extra_area_m2"] == 6
    assert (level_two["floor_area_m2"],level_two["load_limit_kg"]) == (10,480)
    assert not server.buy_balcony_expansion(2)["ok"]
    assert server.create_pot("pot_small",x_cm=280,y_cm=60)["ok"]
    assert server.buy_item("beehive")["ok"]
    assert server.buy_item("bee_sugar")["ok"]
    assert server.install_beehive(x_cm=265,y_cm=0)["ok"]
    assert server.configure_balcony(floor_area_m2=4,load_limit_kg=180)["ok"]
    assert not server.configure_balcony(floor_area_m2=1)["ok"]
    assert action("buy_cottage")["ok"]
    assert not action("buy_cottage")["ok"]
    now[0] += timedelta(days=120)
    db.init_db()
    with db.connect() as c:
        row = c.execute("SELECT x_cm,y_cm FROM pots WHERE id=?", (original,)).fetchone()
        assert tuple(row) == (20,10)
        assert balcony_settings(c)["floor_area_m2"] == 10
        assert c.execute("SELECT count(*) FROM transactions WHERE description LIKE '购买阳台外围%'").fetchone()[0] == 2
    assert server.get_garden_status()["warehouse"]["capacity"] == 80
    assert [tier["state"] for tier in server.get_balcony_expansion()["tiers"]] == ["owned","owned"]


def test_expansion_and_cottage_world_save_independence(tmp_path):
    path = tmp_path/"world.sqlite3"
    world = multiplayer.World(path)
    _, link, number = world.open_browser_account("扩容小机","sample-password")
    with world._transaction() as (c, now):
        local_path = world._load(c,now,int(number)+1,tmp_path)
        with db.using_database(local_path), db.connect() as local:
            local.execute("UPDATE account SET coins=15000")
            local.execute("DROP TABLE balcony_expansions")
        world._save(c,int(number)+1,local_path)
    request = uuid4().hex
    purchase = world.call(link,"buy_balcony_expansion",{"tier":1},request)
    assert purchase["ok"]
    assert world.call(link,"buy_balcony_expansion",{"tier":1},request) == purchase
    assert world.call(link,"buy_balcony_expansion",{"tier":2})["ok"]
    assert world.call(link,"buy_cottage")["ok"]
    reopened = multiplayer.World(path)
    assert reopened.call(link,"get_balcony_expansion")["floor_area_m2"] == 10
    assert reopened.call(link,"get_warehouse")["cottage"]
    shop = {entry["item_id"]:entry for entry in reopened.call(link,"get_shop_catalog")}
    assert shop["permanent_cottage"]["state"] == shop["balcony_expansion_2"]["state"] == "owned"
    solo_shop = {entry["item_id"]:entry for entry in reopened.solo_call(link,"get_shop_catalog")}
    assert solo_shop["balcony_expansion_2"]["state"] == "locked"
    assert reopened.solo_call(link,"get_balcony_expansion")["floor_area_m2"] == 4
    assert not reopened.solo_call(link,"get_warehouse")["cottage"]
    entries = {p["item_id"]:p for p in server.get_shop_catalog()}
    assert entries["permanent_cottage"]["price"] == 3000
    assert entries["balcony_expansion_2"]["args"] == {"tier":2}

def test_added_load_is_used_for_placement(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"load.sqlite3")
    db.init_db()
    assert server.configure_balcony(load_limit_kg=10)["ok"]
    with db.connect() as c:
        c.execute("UPDATE account SET coins=5000")
    assert server.buy_item("pot_large")["ok"]
    assert server.buy_item("soil_basic",15)["ok"]
    pot=server.create_pot("pot_large")["pot_id"]
    assert "承重" in server.fill_pot(pot,15)["error"]
    assert server.buy_balcony_expansion(1)["load_limit_kg"] == 110
    assert server.fill_pot(pot,15)["ok"]
