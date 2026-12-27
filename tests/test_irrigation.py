from datetime import datetime, timedelta, timezone
import math

import pytest

from flower_garden import db, engine, server, irrigation

WEATHER = {"temperature": 22, "light": .8, "rain_to_pot": 0}


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "garden.sqlite3")
    time = [datetime(2027, 1, 31, 8, tzinfo=timezone.utc)]
    monkeypatch.setattr(engine, "now_utc", lambda: time[0])
    monkeypatch.setattr(server, "now_utc", lambda: time[0])
    monkeypatch.setattr(engine, "environment_at", lambda *a, **k: WEATHER)
    db.init_db()
    with db.connect() as c:
        c.execute("UPDATE account SET coins=2000")
    return time


def build_pot():
    assert server.buy_item("pot_medium")["ok"]
    # Use nonoverlapping positions.
    with db.connect() as c:
        count=c.execute("SELECT COUNT(*) FROM pots").fetchone()[0]
    assert server.buy_item("soil_basic",8)["ok"]
    pid=server.create_pot("pot_medium",x_cm=35*count,y_cm=0)["pot_id"]
    assert server.fill_pot(pid,8)["ok"]
    return pid


def plant(pot, water=30, species="mini_rose"):
    assert server.buy_item("seed_"+species)["ok"]
    result=server.plant_seed(species,pot)
    assert result["ok"], result
    pid=result["plant_id"]
    with db.connect() as c:
        c.execute("UPDATE plants SET water=? WHERE id=?", (water,pid))
    return pid


def setup(pot_ids, fill_ml=3000, tank_item="water_tank_3l"):
    assert server.buy_item(tank_item)["ok"]
    tank=server.install_water_tank(tank_item)["tank_id"]
    if fill_ml:
        assert server.refill_water_tank(tank,fill_ml)["ok"]
    assert server.buy_item("drip_kit",len(pot_ids))["ok"]
    for pot in pot_ids:
        assert server.install_drip(pot,tank)["ok"]
    return tank


def state():
    with db.connect() as c:
        return ([tuple(p) for p in c.execute("SELECT id,water,age_hours FROM plants ORDER BY id")],
                [tuple(t) for t in c.execute("SELECT water_ml,total_used_ml FROM irrigation_tanks ORDER BY id")])


def test_separate_catalog_and_inventory(garden):
    shop = {x["item_id"]:x for x in server.get_shop_catalog()}
    for litres, price in [(3,30),(8,65),(20,130),(50,280)]:
        assert shop[f"water_tank_{litres}l"]["price"]==price
        assert shop[f"water_tank_{litres}l"]["capacity_ml"]==litres*1000
    assert shop["drip_kit"]["price"]==20
    before=server.get_garden_status()["coins"]
    assert not server.buy_item("drip_kit",.5)["ok"]
    assert not server.buy_item("water_tank_3l",math.inf)["ok"]
    assert not server.install_water_tank("water_tank_3l")["ok"]
    pot=build_pot()
    before=server.get_garden_status()["coins"]
    tank=setup([pot],fill_ml=0)
    assert server.get_garden_status()["coins"]==before-50
    assert not server.install_drip(pot,tank)["ok"]
    snap=server.get_irrigation_status()
    assert snap["tanks"][0]["water_ml"]==0
    assert snap["drips"][0]["status"]=="empty_tank"
    assert server.refill_water_tank(tank,10000)["water_ml"]==3000
    assert server.get_garden_status()["coins"]==before-50


def test_five_calendar_months_and_replacement(garden):
    pot=build_pot()
    tank=setup([pot])
    first=server.get_irrigation_status()["drips"][0]
    expiry=engine.parse_dt(first["expires_at"])
    assert expiry==datetime(2027,6,30,8,tzinfo=timezone.utc)
    assert server.configure_drip(pot,trigger_pct=30,target_pct=60)["expires_at"]==first["expires_at"]
    assert server.buy_item("drip_kit")["ok"]
    assert not server.install_drip(pot,tank)["ok"]
    garden[0]=expiry
    assert server.get_irrigation_status()["drips"][0]["status"]=="expired"
    assert not server.configure_drip(pot,enabled=True)["ok"]
    renewed=server.install_drip(pot,tank)
    assert renewed["ok"]
    assert engine.parse_dt(renewed["expires_at"])==datetime(2027,11,30,8,tzinfo=timezone.utc)


def test_metered_shared_tank_and_same_pot(garden):
    pot=build_pot()
    p1=plant(pot)
    p2=plant(pot,species="marigold")
    tank=setup([pot],fill_ml=600)
    garden[0]+=timedelta(hours=1)
    snap=server.get_irrigation_status()
    plants,tanks=state()
    assert plants[0][1]==pytest.approx(65)
    assert plants[1][1]==pytest.approx(65)
    assert 0 < tanks[0][1] < 600
    assert snap["drips"][0]["total_used_ml"] == pytest.approx(tanks[0][1], abs=.001)
    assert tanks[0][0] + tanks[0][1] == pytest.approx(600)
    server.get_irrigation_status()
    assert state()==(plants,tanks)


def test_chronological_shared_supply_independent_of_inspection(garden):
    p1,p2=build_pot(),build_pot()
    a,b=plant(p1,45),plant(p2,30)
    tank=setup([p1,p2],fill_ml=400)
    garden[0]+=timedelta(hours=20)
    server.inspect_plant(a)
    plants,tanks=state()
    # Lower water in the second pot crosses threshold first, irrespective of inspected id.
    assert plants[1][1]>plants[0][1]
    assert tanks[0]==pytest.approx((0,400))
    assert plants[0][2]==plants[1][2]==20


def test_refill_after_offline_does_not_retroactively_water(garden):
    pot=build_pot()
    p=plant(pot)
    tank=setup([pot],fill_ml=0)
    garden[0]+=timedelta(hours=20)
    assert server.refill_water_tank(tank)["water_ml"]==3000
    assert state()[0][0][1]<30
    assert state()[1][0]==pytest.approx((3000,0))
    garden[0]+=timedelta(hours=1)
    server.get_irrigation_status()
    assert state()[0][0][1]==pytest.approx(65)
    assert state()[1][0][0]<3000


def test_disable_and_expiry_stop_water(garden):
    pot=build_pot()
    p=plant(pot)
    tank=setup([pot])
    assert server.configure_drip(pot,enabled=False)["status"]=="disabled"
    garden[0]+=timedelta(hours=2)
    assert server.get_irrigation_status()["tanks"][0]["water_ml"]==3000
    assert server.configure_drip(pot,enabled=True)["ok"]
    # Isolate the expiry boundary without advancing the entire season.
    with db.connect() as c:
        c.execute("UPDATE pot_drips SET expires_at=?",((garden[0]+timedelta(hours=1)).isoformat(),))
    garden[0]+=timedelta(hours=1)
    assert server.get_irrigation_status()["tanks"][0]["water_ml"]==3000
    assert server.get_irrigation_status()["drips"][0]["status"]=="expired"


def test_invalid_config_does_not_consume_items(garden):
    pot=build_pot()
    tank=setup([pot])
    before=server.get_irrigation_status()
    assert not server.configure_drip(pot,trigger_pct=75,target_pct=65)["ok"]
    assert not server.configure_drip(pot,trigger_pct=float("nan"))["ok"]
    assert not server.configure_drip(pot,tank_id=999)["ok"]
    assert not server.refill_water_tank(tank,-1)["ok"]
    assert not server.install_drip(999,tank)["ok"]
    assert server.get_irrigation_status()==before


def test_legacy_save_additive_migration(garden):
    pot=build_pot()
    p=plant(pot)
    before=state()[0]
    coins=server.get_garden_status()["coins"]
    with db.connect() as c:
        c.execute("DROP TABLE pot_drips")
        c.execute("DROP TABLE irrigation_tanks")
    db.init_db()
    assert server.get_garden_status()["coins"]==coins
    assert state()[0]==before
    assert server.get_irrigation_status()=={"ok":True,"tanks":[],"drips":[]}


def test_one_catchup_matches_hourly_water_use(garden, tmp_path):
    a,b=build_pot(),build_pot()
    plant(a,42)
    plant(b,36)
    setup([a,b],fill_ml=1200)
    start=garden[0]
    with db.connect() as c:
        import sqlite3
        with sqlite3.connect(tmp_path/"baseline.sqlite3") as backup:
            c.backup(backup)
    garden[0]=start+timedelta(hours=72)
    server.get_irrigation_status()
    full=state()
    with sqlite3.connect(tmp_path/"baseline.sqlite3") as backup, db.connect() as c:
        backup.backup(c)
    for hour in range(1,73):
        garden[0]=start+timedelta(hours=hour)
        server.get_irrigation_status()
    incremental=state()
    for actual, expected in zip(incremental[0],full[0]):
        assert actual==pytest.approx(expected)
    for actual, expected in zip(incremental[1],full[1]):
        assert actual==pytest.approx(expected)
