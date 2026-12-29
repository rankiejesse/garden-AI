from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import pytest

from flower_garden import db, market, multiplayer as mp


def test_bell_restart_cooldown_and_messaging(tmp_path):
    real=[datetime(2026,7,1,tzinfo=timezone.utc)]
    path=tmp_path/"world.sqlite3"
    world=mp.World(path,lambda:real[0])
    key=world.register("拨钟园丁")["player_key"]
    with world._transaction() as (c,now):
        local_path=world._load(c,now,1,tmp_path)
        with db.using_database(local_path),db.connect() as local:
            local.execute("UPDATE account SET coins=5000")
        world._save(c,1,local_path)
    for n in range(5):
        assert world.bell_message(key,str(n))["ok"]
    with pytest.raises(mp.WorldError,match="最多留言"):
        world.bell_message(key,"第六条")
    start=datetime.fromisoformat(world.calendar()["game_time"])
    assert world.ring_bell(key,9,True,"once")["balance"]==3000
    assert world.ring_bell(key,9,True,"once")["balance"]==3000
    with world._transaction() as (c,now):
        local_path=world._load(c,now,1,tmp_path)
        with db.using_database(local_path),db.connect() as local:
            bouquet=local.execute("""INSERT INTO bouquets(created_at,score,market_price,actual_price,status)
                VALUES(?,90,10,10,'listed')""",(start.isoformat(),)).lastrowid
            local.execute("INSERT INTO consignments(bouquet_id,due,bonus) VALUES(?,?,0)",
                          (bouquet,(start+timedelta(hours=113)).isoformat()))
        world._save(c,1,local_path)
    listed=world.call(key,"get_warehouse")["bouquets"][0]
    assert datetime.fromisoformat(listed["estimated_real_sale_at"])==real[0]+timedelta(hours=13)
    with pytest.raises(mp.WorldError,match="冷却"):
        world.ring_bell(key,3,True)
    real[0]+=timedelta(hours=13)
    world=mp.World(path,lambda:real[0])
    status=world.calendar()
    assert status["speed"]==5
    assert datetime.fromisoformat(status["game_time"])==start+timedelta(hours=113)
    assert world.golden_bell(key)["cooldown_seconds"]==11*3600
    assert len(world.notifications(key)["events"])==2


@pytest.mark.parametrize("active",[0,5,40,200])
def test_market_scale(active):
    item="fungus:fly_agaric"
    capacity=market.demand(item,active)
    assert capacity>=12 and market.multiplier(capacity,capacity)==1
    assert market.quote(2,0,capacity)==3
    assert 2.7<market.quote(2,5,capacity)<=3
    assert market.quote(2,0,capacity,capacity*3)<3*capacity*3
    assert market.quote(2,capacity*100,capacity)==1.1


def test_simultaneous_human_and_ai_ring_only_debits_one(tmp_path):
    world=mp.World(tmp_path/"race.sqlite3",lambda:datetime(2026,7,1,tzinfo=timezone.utc))
    ai=world.register("AI园丁")["player_key"]
    human,_,_=world.open_browser_account("人类园丁","example-password",human=True)
    with world._transaction() as (c,now):
        for pid in (1,2):
            local_path=world._load(c,now,pid,tmp_path)
            with db.using_database(local_path),db.connect() as local:
                local.execute("UPDATE account SET coins=5000")
            world._save(c,pid,local_path)
    assert world.human_action(human,"world","world_bell_message",{"body":"想试六倍速"},None)["ok"]
    assert world.human_action(human,"world","world_golden_bell",{},None)["messages"]
    def attempt(token):
        try:
            return world.ring_bell(token,6,True)
        except mp.WorldError:
            return {"ok":False}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,[ai,mp.HumanSession(human)]))
    assert sum(row["ok"] for row in results)==1
    assert world.call(ai,"get_garden_status")["coins"]+world.human_scene(human,"world")["coins"]==8000


def test_solo_market_sales_are_isolated(tmp_path):
    from flower_garden import server
    world=mp.World(tmp_path/"isolation.sqlite3")
    key=world.register("养蜂园丁")["player_key"]
    with world._transaction() as (c,now),world._solo_snapshot(c,1,tmp_path) as path:
        with db.connect() as local:
            local.execute("INSERT INTO bee_honey_stock VALUES('wildflower',10,10)")
        world._save(c,1,path,private=True)
    estimate=world.solo_call(key,"quote_honey",{"honey_type":"wildflower","quantity":5})
    total=world.solo_call(key,"sell_honey",{"honey_type":"wildflower","quantity":5})
    assert estimate["estimated_revenue"]==total["revenue"]<75
    solo=world.solo_call(key,"get_market_prices")
    assert next(row for row in solo["items"] if row["item_id"]=="honey:wildflower")["sold_last_7_days"]==5
    assert next(row for row in world.market()["items"] if row["item_id"]=="honey:wildflower")["sold_last_7_days"]==0
