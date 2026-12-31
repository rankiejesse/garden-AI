from datetime import datetime,timedelta,timezone
import json
import pytest
from flower_garden import db,engine,server,bees,discovery
from flower_garden.fair import PALETTES
from flower_garden.seasons import genes

WEATHER={"temperature":22,"light":.8,"rain_to_pot":0,"humidity":55}

@pytest.fixture
def garden(tmp_path,monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"bees.sqlite3")
    now=[datetime(2027,4,1,8,tzinfo=timezone.utc)]
    monkeypatch.setattr(engine,"now_utc",lambda:now[0])
    monkeypatch.setattr(server,"now_utc",lambda:now[0])
    monkeypatch.setattr(engine,"environment_at",lambda *a,**k:WEATHER)
    db.init_db()
    with db.connect() as c:c.execute("UPDATE account SET coins=1000")
    return now

def plant(species="marigold"):
    assert server.buy_item("pot_medium")["ok"]
    with db.connect() as c:n=c.execute("SELECT COUNT(*) FROM pots").fetchone()[0]
    pot=server.create_pot("pot_medium",x_cm=0,y_cm=40*n)["pot_id"]
    assert server.buy_item("soil_basic",8)["ok"]
    assert server.fill_pot(pot,8)["ok"]
    assert server.buy_item("seed_"+species)["ok"]
    return server.plant_seed(species,pot)["plant_id"],pot

def bloom_fixture(species="mini_rose"):
    pid,pot=plant(species)
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=3,age_hours=720 WHERE id=?",(pid,))
    return pid,pot

def install(sugar=True):
    assert server.buy_item("beehive")["ok"]
    if sugar:assert server.buy_item("bee_sugar")["ok"]
    r=server.install_beehive()
    assert r["ok"],r
    return r

def stock(wild=0,raised=0):
    with db.connect() as c:
        bees.ensure_stock(c)
        c.execute("UPDATE bee_stock SET wild_bees=?,raised_bees=? WHERE id=1",(wild,raised))

def state():
    return server.get_bee_status()

def test_prices_and_invalid_purchase(garden):
    shop={x["item_id"]:x for x in server.get_shop_catalog()}
    assert shop["beehive"]["price"]==120
    assert shop["bee_sugar"]["price"]==6
    assert not server.buy_item("bee_sugar",.5)["ok"]
    assert not server.buy_item("beehive",2)["ok"]
    assert server.buy_item("beehive")["ok"]
    assert not server.install_beehive()["ok"]
    assert not server.buy_item("beehive")["ok"]
    assert server.buy_item("bee_sugar")["ok"]
    assert server.install_beehive()["used_sugar"]
    assert not server.install_beehive()["ok"]
    assert server.get_garden_status()["coins"]==874

def test_capture_requires_actual_flower_and_failed_attempt_cooldown(garden,monkeypatch):
    pid,_=plant("mini_rose")
    assert not server.capture_bee()["ok"]
    assert state()["capture_attempts"]==0
    with db.connect() as c:c.execute("UPDATE plants SET stage='flowering',flower_count=3,age_hours=720 WHERE id=?",(pid,))
    monkeypatch.setattr(bees,"capture_roll",lambda c,n:False)
    failed=server.capture_bee()
    assert failed["ok"] and not failed["caught"] and failed["wild_bees"]==0
    assert failed["receipt"]["wild_bees_delta"]==failed["receipt"]["queen_delta"]==0
    assert state()["capture_attempts"]==1
    assert not server.capture_bee()["ok"]
    db.init_db() # reload must preserve failed attempt
    garden[0]+=timedelta(hours=119)
    assert not server.capture_bee()["ok"]
    garden[0]+=timedelta(hours=1)
    monkeypatch.setattr(bees,"capture_roll",lambda c,n:True)
    monkeypatch.setattr(bees,"capture_queen_roll",lambda c,n:False)
    success=server.capture_bee()
    assert success["caught"] and success["wild_bees"]==1
    assert success["receipt"]["wild_bees_delta"]==1 and success["receipt"]["queen_delta"]==0
    assert state()["capture_attempts"]==2
    assert not server.capture_bee()["ok"]

def test_sugar_five_days_and_departure(garden):
    first=install()
    assert first["hive"]["sugar_remaining_hours"]==120
    garden[0]+=timedelta(hours=119)
    assert state()["raised_bees"]==0
    garden[0]+=timedelta(hours=1)
    r=state()
    assert r["raised_bees"]==1 and r["hive"]["produced_total"]==1
    assert r["hive"]["active"]
    assert state()["raised_bees"]==1 # no duplicate production
    garden[0]+=timedelta(hours=1)
    r=state()
    assert not r["hive"]["active"] and r["raised_bees"]==0
    assert r["hive"]["departed_at"] is not None
    assert not server.feed_bees()["ok"]

def test_sugar_renewal_batch_capacity_and_no_partial_deduction(garden):
    install()
    assert server.buy_item("bee_sugar",8)["ok"]
    initial=engine.parse_dt(state()["hive"]["sugar_until"])
    result=server.feed_bees(4)
    assert result["sugar_used"]==4
    assert engine.parse_dt(result["sugar_until"])==initial+timedelta(days=20)
    assert not server.feed_bees(2)["ok"]
    for invalid in (0,-1,True,1.5):
        assert not server.feed_bees(invalid)["ok"]
    assert server.feed_bees()["sugar_feed_capacity"]==0
    assert not server.feed_bees()["ok"]
    assert next(row["quantity"] for row in server.get_inventory() if row["item_id"]=="bee_sugar")==3
    assert state()["hive"]["sugar_remaining_hours"]==720
    garden[0]+=timedelta(days=5)
    assert server.feed_bees()["ok"]
    garden[0]+=timedelta(days=5)
    assert state()["raised_bees"]==2
    assert state()["hive"]["produced_total"]==2
    assert state()["honey"]==[]


def test_sugar_renewal_after_expiry_starts_from_current_time(garden):
    bloom_fixture()
    install(sugar=False)
    assert server.buy_item("bee_sugar",2)["ok"]
    assert server.feed_bees()["ok"]
    garden[0]+=timedelta(days=5,hours=1)
    result=server.feed_bees()
    assert result["ok"]
    assert engine.parse_dt(result["hive"]["sugar_until"])==garden[0]+timedelta(days=5)

def test_nectar_only_and_harvested_stems_do_not_feed(garden):
    pid,_=bloom_fixture()
    r=install(sugar=False)
    assert r["has_nectar"] and not r["used_sugar"]
    garden[0]+=timedelta(days=5)
    assert state()["raised_bees"]==1
    assert server.harvest_flowers(pid,3)["ok"]
    garden[0]+=timedelta(hours=1)
    assert not state()["hive"]["active"]
    assert not state()["has_nectar"]

def test_offline_gap_before_later_bloom_not_backfilled(garden):
    pid,_=plant()
    start=garden[0]
    install()
    garden[0]+=timedelta(days=12)
    r=state()
    assert not r["hive"]["active"]
    assert r["hive"]["departed_at"]==(start+timedelta(hours=121)).isoformat()
    assert r["hive"]["produced_total"]==1 and r["raised_bees"]==0
    assert server.inspect_plant(pid)["stage"]=="flowering"

def test_restart_reuses_box_but_needs_queen_and_food(garden):
    install()
    garden[0]+=timedelta(days=6)
    assert not state()["hive"]["active"]
    assert not server.restart_beehive()["ok"]
    stock(wild=1)
    assert not server.restart_beehive()["ok"] # worker cannot replace queen
    assert state()["wild_bees"]==1
    assert server.buy_item("bee_queen")["ok"]
    assert not server.restart_beehive()["ok"] # no sugar or flowers; don't consume queen
    assert state()["queen_stock"]==1
    assert server.buy_item("bee_sugar")["ok"]
    r=server.restart_beehive()
    assert r["ok"] and r["used_sugar"] and r["wild_bees"]==1 and r["queen_stock"]==0
    assert r["hive"]["active"] and r["hive"]["fed_hours"]==0
    garden[0]+=timedelta(days=5)
    assert state()["raised_bees"]==1

def test_full_distribution_exact_probability_and_stable_ranking():
    for species,palette in PALETTES.items():
        ordered=bees.ranked_palette(species)
        assert len(ordered)==len(palette)
        assert [palette[x] for x in ordered]==sorted(palette.values(),reverse=True)
        for target in ordered:
            w=bees.wish_weights(species,target)
            expected=palette[target]*100/sum(palette.values())
            assert sum(w.values())==pytest.approx(100)
            assert w[target]==pytest.approx(expected+2)
            assert all(w[c]>=0 for c in w)
            assert all(w[c]<palette[c]*100/sum(palette.values()) for c in w if c!=target)

def test_wish_opaque_one_use_and_actual_bloom(garden):
    pid,_=plant()
    stock(wild=1,raised=1)
    options=server.use_bee(pid)
    n=len(PALETTES["marigold"])
    assert options["color_codes"]==list(range(1,n+1))
    assert options==server.get_bee_wish_options(pid)
    assert state()["available_bees"]==2
    assert not server.use_bee(pid,n+1)["ok"]
    result=server.use_bee(pid,n)
    assert result["ok"] and result["source"]=="raised"
    for color in PALETTES["marigold"]:
        assert color not in json.dumps(result,ensure_ascii=False)
    assert not server.use_bee(pid,1)["ok"]
    assert state()["wild_bees"]==1 and state()["raised_bees"]==0
    info=server.inspect_plant(pid)
    assert info["color"]=="未解锁" and info["bee_wish"]["color_code"]==n
    assert "target_color" not in info["bee_wish"]
    with db.connect() as c:
        assert not discovery.has_bloom(c,pid)
        expected=genes(c,pid)[0]
    garden[0]+=timedelta(days=12)
    info=server.inspect_plant(pid)
    assert info["color"]==expected
    assert not server.use_bee(pid,1)["ok"]
    with db.connect() as c:assert genes(c,pid)[0]==expected
    db.init_db()
    assert server.inspect_plant(pid)["color"]==expected

def test_fixed_cultivars_and_existing_bloom_rejected(garden):
    pid,pot=plant()
    stock(wild=1)
    with db.connect() as c:
        c.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,NULL,NULL)",(pid,"固定品种","橙黄","单瓣","清甜",3))
    assert not server.use_bee(pid,1)["ok"]
    other,_=bloom_fixture()
    assert not server.use_bee(other,1)["ok"]
    assert state()["available_bees"]==1

def test_irrigation_mutation_settles_hive_before_future_bloom(garden):
    pid,pot=plant()
    assert server.buy_item("water_tank_3l")["ok"]
    tank=server.install_water_tank("water_tank_3l")["tank_id"]
    assert server.buy_item("drip_kit")["ok"] and server.install_drip(pot,tank)["ok"]
    install()
    garden[0]+=timedelta(days=12)
    assert server.refill_water_tank(tank)["ok"]
    assert not state()["hive"]["active"]
    assert state()["hive"]["produced_total"]==1

def test_legacy_save_no_bees_or_free_items(garden):
    pid,_=plant()
    with db.connect() as c:
        original=genes(c,pid)
        c.execute("DROP TABLE bee_wishes")
        c.execute("DROP TABLE bee_hive")
        c.execute("DROP TABLE bee_stock")
    db.init_db()
    with db.connect() as c:assert genes(c,pid)==original
    assert state()["hive"] is None and state()["available_bees"]==0
