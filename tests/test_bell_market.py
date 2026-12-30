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


@pytest.mark.parametrize("item,flow",[
    ("flower:marigold", 1.6 * market.sqrt(14/market.SPECIES["marigold"]["days_to_maturity"])
     / market.sqrt(market.SPECIES["marigold"]["base_seed_price"]/5)),
    ("fungus:fly_agaric", 1.8 * market.sqrt(sum(market.FUNGI["fly_agaric"].yields)/10)
     * market.sqrt(45/sum(market.FUNGI["fly_agaric"].hours))
     / market.sqrt(market.FUNGI["fly_agaric"].bag_price/10)),
    ("honey:wildflower", .65),
    ("honey:marigold", .35),
])
def test_world_demand_scales_before_rounding(item,flow):
    for active in (0,1,40,121,137,200,601):
        raw=12+active*flow
        coefficient=.4 if item.startswith("flower:") else .25
        assert market.demand(item,active,world=True)==max(18,round(coefficient*raw))
        if item.startswith("flower:") and active>=121:
            assert market.demand(item,active,world=True)>max(18,round(.25*raw))
        assert market.demand(item,active)==round(raw)


def test_world_linear_price_bands_leave_solo_unchanged():
    for sold,factor in [(0,1.30),(9,1.15),(18,1),(36,.775)]:
        assert market.multiplier(sold,18,world=True)==pytest.approx(factor)
    assert market.multiplier(180000,18,world=True)==pytest.approx(.55)
    assert market.multiplier(0,18)==1.5
    assert market.multiplier(9,18)==1.375
    assert market.multiplier(36,18)==.775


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


def test_world_market_uses_old_sales_and_new_curve(tmp_path):
    real=lambda:datetime(2026,7,1,tzinfo=timezone.utc)
    path=tmp_path/"market.sqlite3"
    world=mp.World(path,real)
    key=world.register("老花商")["player_key"]
    item="honey:wildflower"
    with world._transaction() as (c,now):
        # Old-format sales are counted without migrating or rewriting their rows.
        for ref,age,qty in ((1,timedelta(days=15),50),(2,timedelta(days=15,seconds=-1),3),
                            (3,timedelta(days=8),4),(4,timedelta(days=2),2)):
            c.execute("""INSERT INTO market_sales(seller,source,ref,item,qty,sold_at)
                VALUES(1,'honey',?,?,?,?)""",(100+ref,item,qty,(now-age).isoformat()))
        local_path=world._load(c,now,1,tmp_path)
        with db.using_database(local_path),db.connect() as local:
            local.execute("INSERT INTO bee_honey_stock VALUES('wildflower',40,40)")
        world._save(c,1,local_path)
    world=mp.World(path,real)
    rows=world.market()
    entry=next(row for row in rows["items"] if row["item_id"]==item)
    assert rows["window_flower_days"]==15 and rows["maximum_multiplier"]==1.3
    assert rows["demand_factor"]==.25 and rows["minimum_demand_capacity"]==18
    assert rows["demand_factors"]=={"flower":.4,"fungus":.25,"honey":.25}
    from flower_garden.dashboard import render_market
    assert "鲜花需求系数为0.4，菌菇和蜂蜜为0.25" in render_market(rows)
    assert (entry["sold_last_7_days"],entry["sold_last_15_days"])==(2,9)
    demand=market.demand(item,1,world=True)
    assert demand==18
    assert market.demand(item,0,world=True)==18
    assert market.multiplier(0,demand,world=True)==1.3
    assert market.multiplier(demand,demand,world=True)==1
    assert market.multiplier(demand*2,demand,world=True)==.775
    estimate=world.call(key,"quote_honey",{"honey_type":"wildflower","quantity":20})
    sale=world.call(key,"sell_honey",{"honey_type":"wildflower","quantity":20})
    assert estimate["estimated_revenue"]==sale["revenue"]==market.quote(10,9,demand,20,world=True)
    after=next(row for row in world.market()["items"] if row["item_id"]==item)
    assert after["sold_last_15_days"]==29 and after["sold_last_7_days"]==22
