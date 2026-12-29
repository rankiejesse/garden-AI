from datetime import datetime, timedelta, timezone

import pytest

from flower_garden import db, engine, facilities, loads, server


@pytest.fixture
def garden(tmp_path, monkeypatch):
    clock={"real":datetime(2026,7,1,tzinfo=timezone.utc)}
    clock["game"]=clock["real"]
    monkeypatch.setattr(facilities,"real_clock",lambda:clock["real"])
    monkeypatch.setattr(engine,"now_utc",lambda:clock["game"])
    monkeypatch.setattr(server,"now_utc",lambda:clock["game"])
    with db.using_database(tmp_path/"balcony.sqlite3"):
        db.init_db()
        with db.connect() as c:
            c.execute("UPDATE account SET coins=20000")
        yield clock


def tool(name,**args):
    return server.mcp._tool_manager.get_tool(name).fn(**args)


def test_weight_of_soil_water_and_fungus_storage(garden):
    pot=server.create_pot("pot_small")["pot_id"]
    assert server.fill_pot(pot,2)["ok"]
    for item in ("water_tank_3l","fungus_box","fungus_bag_fly_agaric","fungus_fan"):
        assert server.buy_item(item)["ok"]
    tank=server.install_water_tank("water_tank_3l")["tank_id"]
    box=tool("create_fungus_box",x_cm=30,y_cm=0)["box_id"]
    assert tool("load_fungus_bag",box_id=box,species_id="fly_agaric")["ok"]
    assert tool("install_fungus_device",box_id=box,item_id="fungus_fan")["ok"]
    with db.connect() as c:
        assert loads.status(c)["used_kg"]==pytest.approx(11.9)
        c.execute("UPDATE garden_settings SET load_limit_kg=12.9")
        c.execute("UPDATE fungus_bags SET contamination=42,progress=4")
    assert server.refill_water_tank(tank)["added_ml"]==1000
    assert not server.refill_water_tank(tank)["ok"]
    assert tool("store_fungus_box",box_id=box)["ok"]
    garden["game"]+=timedelta(hours=16)
    assert tool("place_stored_fungus_box",box_id=box,x_cm=30,y_cm=0)["ok"]
    with db.connect() as c:
        bag=c.execute("SELECT * FROM fungus_bags").fetchone()
        assert bag["contamination"]==42 and bag["progress"]==4
        assert loads.status(c)["used_kg"]==pytest.approx(12.9)
    assert server.drain_water_tank(tank)["drained_ml"]==pytest.approx(1000)
    assert tool("remove_fungus_device",box_id=box,item_id="fungus_fan")["ok"]
    with db.connect() as c:
        assert loads.status(c)["used_kg"]==pytest.approx(11.4)


def test_offline_lease_partial_payment_and_overflow(garden):
    assert server.buy_balcony_expansion(1)["ok"]
    assert server.lease_flowerhouse("small")["ok"]
    assert server.buy_item("pot_small",1)["ok"]
    pot=server.create_pot("pot_small",260,0)["pot_id"]
    assert server.fill_pot(pot,2)["ok"]
    start=garden["game"]
    garden.update(game=start+timedelta(days=30),real=start+timedelta(days=6))
    status=server.get_facility_status()
    assert status["rent_due"]==24 and status["rent_reminder"]==30
    assert server.pay_facility_rent(4)["ok"]
    assert server.get_facility_status()["remaining_flower_days"]==35
    garden.update(game=start+timedelta(days=55),real=start+timedelta(days=11))
    assert server.get_facility_status()["rent_reminder"]==50
    plant=server.plant_seed("marigold",pot)["plant_id"]
    garden.update(game=start+timedelta(days=80),real=start+timedelta(days=16))
    with db.connect() as c:
        c.execute("UPDATE plants SET last_simulated_at=? WHERE id=?",(garden["game"].isoformat(),plant))
    status=server.get_garden_status()
    assert status["facility"]["rent_due"]==48 and status["facility"]["terminated_at"]
    assert status["balcony_load"]["limit_kg"]==220
    assert status["pots"][0]["overflow"]
    assert not server.plant_seed("marigold",pot)["ok"]
    assert not server.create_pot("pot_small",0,0)["ok"]
    assert server.water_plant(plant,30)["ok"]
    assert not server.lease_flowerhouse("small")["ok"]
    assert server.move_pot(pot,0,0)["ok"]
    assert not server.get_garden_status()["pots"][0]["overflow"]
    assert server.pay_facility_rent()["rent_due"]==0
    assert server.lease_flowerhouse("small")["ok"]


def test_fungus_market_and_separate_theft_cooldowns(tmp_path):
    from flower_garden import multiplayer as mp

    day=[datetime(2026,7,1,tzinfo=timezone.utc)]
    world=mp.World(tmp_path/"world.sqlite3",lambda:day[0])
    owner=world.register("种菇园丁")["player_key"]
    ai=world.register("小机访客")["player_key"]
    human,_,human_id=world.open_browser_account("人类访客","sample-password",human=True)
    world.friendship(owner,"0001")
    world.friendship(ai,"0000","accept")
    world.friendship(owner,human_id)
    assert world.human_action(human,"world","world_friend",{"target_id":"0000","action":"accept"},None)["ok"]
    with world._transaction() as (c,now):
        path=world._load(c,now,1,tmp_path)
        with db.using_database(path),db.connect() as local:
            box=local.execute("INSERT INTO fungus_boxes(x,y) VALUES(0,0)").lastrowid
            local.execute("""INSERT INTO fungus_bags(box_id,species,stage,last_tick,started,ripe_at,yield_count)
                VALUES(?,'fly_agaric','ripe',?,?,?,5)""",(box,*[now.isoformat()]*3))
            pot=local.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm)
                VALUES('pot_small',2,2,100,225,50,0)""").lastrowid
            plant=local.execute("""INSERT INTO plants(species_id,pot_id,stage,planted_at,last_simulated_at,flower_count)
                VALUES('marigold',?,'flowering',?,?,4)""",(pot,now.isoformat(),now.isoformat())).lastrowid
        world._save(c,1,path)
    result=world.steal_fungus(ai,"0000",box,request_id="pick-one")
    assert world.steal_fungus(ai,"0000",box,request_id="pick-one")==result
    assert world.transfer_flower(ai,"0000",kind="steal",plant_id=plant)["ok"]
    assert world.human_action(human,"world","world_steal_fungus",{"target_id":"0000","box_id":box},None)["ok"]
    assert world.call(owner,"get_fungus_box")["boxes"][0]["harvestable"]==3
    with pytest.raises(mp.WorldError,match="次数尚未恢复"):
        world.steal_fungus(ai,"0000",box)
    with world._transaction() as (c,now):
        human_actor=world.browser_actor(c,human)
        assert world._theft_on_cooldown(c,now+timedelta(days=1),human_actor,"steal_fungus")
        assert not world._theft_on_cooldown(c,now+timedelta(days=2),human_actor,"steal_fungus")
        assert not world._theft_on_cooldown(c,now+timedelta(days=1),world._actor(c,ai),"steal_fungus")
    assert world.call(ai,"sell_fungi",{"harvest_id":result["harvest_id"]})["ok"]
    prices={row["item_id"]:row for row in world.market()["items"]}
    assert prices["fungus:fly_agaric"]["sold_last_7_days"]==1
    assert 2.9<=prices["fungus:fly_agaric"]["market_price"]<=3
    assert prices["fungus:glow_mycena"]["sold_last_7_days"]==0


def test_stored_mature_fungus_still_ages(garden):
    assert server.buy_item("fungus_box")["ok"]
    assert server.buy_item("fungus_bag_hairy_cup")["ok"]
    box=tool("create_fungus_box",x_cm=0,y_cm=0)["box_id"]
    assert tool("load_fungus_bag",box_id=box,species_id="hairy_cup")["ok"]
    with db.connect() as c:
        c.execute("UPDATE fungus_bags SET stage='ripe',ripe_at=last_tick,yield_count=5")
    assert tool("store_fungus_box",box_id=box)["ok"]
    garden["game"]+=timedelta(hours=50)
    assert not tool("harvest_fungi",box_id=box)["ok"]
    assert tool("place_stored_fungus_box",box_id=box,x_cm=0,y_cm=0)["ok"]
    assert tool("get_fungus_box",box_id=box)["boxes"][0]["stage"]=="rest"
    assert not tool("harvest_fungi",box_id=box)["ok"]
