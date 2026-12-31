from datetime import timedelta
import json
import pytest
from flower_garden import db,server,bees,engine
from test_bees import garden,plant,bloom_fixture,install,stock,state


def honey(kind):
    return next((x["quantity"] for x in state()["honey"] if x["honey_type"]==kind),0)


def test_capture_queen_counts_as_success_with_same_cooldown(garden,monkeypatch):
    bloom_fixture()
    monkeypatch.setattr(bees,"capture_roll",lambda c,n:True)
    monkeypatch.setattr(bees,"capture_queen_roll",lambda c,n:True)
    r=server.capture_bee()
    assert r["ok"] and r["caught"] and r["caught_kind"]=="queen"
    assert r["queen_stock"]==1 and r["wild_bees"]==0
    assert not server.capture_bee()["ok"]
    assert state()["capture_attempts"]==1
    db.init_db()
    assert state()["queen_stock"]==1
    assert bees.CAPTURE_CHANCE*bees.QUEEN_GIVEN_CAPTURE==pytest.approx(.03)


def test_hive_position_default_and_future_pot_overlap(garden):
    _,pot=plant()
    r=install()
    loc=r["hive"]["x_cm"],r["hive"]["y_cm"]
    assert loc!=(0,0) and r["hive"]["footprint_cm2"]==1600
    assert server.buy_item("pot_small")["ok"]
    assert not server.create_pot("pot_small",*loc)["ok"]
    assert not server.move_beehive(0,0)["ok"]
    assert not server.move_beehive(170,170)["ok"]
    assert not server.move_beehive(float("nan"),30)["ok"]
    assert server.move_beehive(100,100)["ok"]
    assert not server.configure_balcony(floor_area_m2=1)["ok"]
    assert server.move_beehive(60,0)["ok"]
    # Previous spot freed; touching edges is valid.
    assert server.create_pot("pot_small",100,100)["ok"]


def test_invalid_install_never_consumes_stock_or_sugar(garden):
    plant()
    assert server.buy_item("beehive")["ok"]
    assert server.buy_item("bee_sugar")["ok"]
    assert not server.install_beehive(0,0)["ok"]
    assert not server.install_beehive(180,180)["ok"]
    inventory={x["item_id"]:x["quantity"] for x in server.get_inventory()}
    assert inventory["beehive"]==1 and inventory["bee_sugar"]==1
    ok=server.install_beehive(40,0)
    assert ok["ok"] and ok["hive"]["queen_present"] and ok["queen_stock"]==0


def test_sugar_only_no_honey_and_departure_preserves_finished_honey(garden):
    install()
    garden[0]+=timedelta(days=5)
    r=state()
    assert r["raised_bees"]==1 and r["honey"]==[]
    assert r["hive"]["honey_hours"]==0
    garden[0]+=timedelta(hours=1)
    assert not state()["hive"]["active"]


def test_continuous_nectar_produces_one_jar_not_consuming_flowers(garden):
    pid,_=bloom_fixture("mini_rose")
    install(sugar=False)
    garden[0]+=timedelta(hours=119)
    assert honey("mini_rose")==0
    assert state()["hive"]["honey_hours"]==119
    garden[0]+=timedelta(hours=1)
    assert honey("mini_rose")==1
    assert state()["raised_bees"]==1
    assert state()["hive"]["honey_produced_total"]==1
    assert server.inspect_plant(pid)["flower_count"]==3
    assert honey("mini_rose")==1 # no duplicate on refresh
    # Already bottled honey is not destroyed when bees leave.
    assert server.harvest_flowers(pid,3)["ok"]
    garden[0]+=timedelta(hours=1)
    assert not state()["hive"]["active"]
    assert honey("mini_rose")==1
    before=server.get_garden_status()["coins"]
    sold=server.sell_honey("mini_rose")
    assert sold["ok"] and sold["revenue"]==24 and sold["balance"]==before+24
    assert not server.sell_honey("mini_rose")["ok"]


def test_nectar_gap_resets_honey_even_with_sugar(garden):
    pid,_=bloom_fixture()
    install(sugar=False)
    assert server.buy_item("bee_sugar")["ok"]
    garden[0]+=timedelta(hours=60)
    assert state()["hive"]["honey_hours"]==60
    assert server.feed_bees()["ok"]
    assert server.harvest_flowers(pid,3)["ok"]
    garden[0]+=timedelta(hours=1)
    r=state()
    assert r["hive"]["active"] and r["hive"]["honey_hours"]==0
    # A new bloom starts a fresh batch rather than accumulating across the sugar-only hour.
    assert server.uproot_plant(pid,confirm=True)["ok"]
    bloom_fixture("jasmine")
    garden[0]+=timedelta(hours=59)
    assert state()["hive"]["honey_hours"]==59 and state()["honey"]==[]
    garden[0]+=timedelta(hours=61)
    assert honey("jasmine")==1


def test_mixed_honey_and_species_weighted_dominance(garden):
    a,_=bloom_fixture("mini_rose")
    b,_=bloom_fixture("jasmine")
    install(sugar=False)
    garden[0]+=timedelta(days=5)
    assert honey("wildflower")==1 and honey("jasmine")==0
    with db.connect() as c:
        c.execute("UPDATE plants SET flower_count=1 WHERE id=?",(a,))
        c.execute("UPDATE plants SET flower_count=3 WHERE id=?",(b,))
    garden[0]+=timedelta(days=5)
    assert honey("jasmine")==1
    assert honey("wildflower")==1
    assert server.sell_honey("jasmine")["revenue"]==30


def test_exact_threshold_continuous_progress_and_income(garden):
    bloom_fixture()
    install(sugar=False)
    with db.connect() as c:
        h=bees.active_hive(c)
        hours,mix,count=bees._advance_honey(c,dict(h,honey_hours=119,nectar_mix=json.dumps({"lavender":83.0,"jasmine":36.0})),garden[0],{"lavender":1},0)
        assert (hours,count)==(0,1)
    assert honey("lavender")==1
    assert server.sell_honey("lavender")["revenue"]==24
    assert not server.sell_honey("wildflower",0)["ok"]
    assert not server.sell_honey("fake",1)["ok"]


def test_honey_catalog_all_flowers_and_shortage_prices(garden):
    from flower_garden.catalog import SPECIES
    h={x["honey_type"]:x for x in server.get_honey_catalog()}
    assert len(h)==len(SPECIES)+1
    assert h["wildflower"]["price"]==15
    assert h["calendula"]["price"]==h["marigold"]["price"]==18
    assert h["lavender"]["price"]==24
    assert h["gardenia"]["price"]==h["jasmine"]["price"]==30


def test_honey_rate_uses_current_flowers_and_raised_bees_after_wish(garden):
    flowering,_=bloom_fixture()
    bud,_=plant()
    install(sugar=False)
    stock(wild=20,raised=8)
    with db.connect() as c:
        c.execute("UPDATE plants SET flower_count=4 WHERE id=?", (flowering,))
    assert state()["hive"]["honey_multiplier"]==1.3
    garden[0]+=timedelta(hours=10)
    assert state()["hive"]["honey_hours"]==13
    with db.connect() as c:
        c.execute("UPDATE plants SET flower_count=9 WHERE id=?", (flowering,))
    before=state()["hive"]
    assert before["honey_multiplier"]==1.8 and before["hours_to_next_honey"]==60
    result=server.use_bee(bud,1)
    assert result["ok"] and result["source"]=="raised"
    assert result["hive"]["honey_multiplier"]==1.7
    assert result["hive"]["hours_to_next_honey"]==63
    garden[0]+=timedelta(hours=63)
    assert honey("mini_rose")==1
    db.init_db()
    assert state()["hive"]["honey_hours"]==.1 and honey("mini_rose")==1
    assert bees.honey_rate_tenths(15,16)==20
    assert bees.honey_rate_tenths(15,0)==0


def test_legacy_batch_weights_only_progress_fitting_in_each_jar(garden):
    pid,_=bloom_fixture("lavender")
    install(sugar=False)
    stock(raised=10)
    with db.connect() as c:
        c.execute("UPDATE plants SET flower_count=11 WHERE id=?", (pid,))
        c.execute("UPDATE bee_hive SET honey_hours=119,nectar_mix=?", (json.dumps({"lavender":82.9,"jasmine":36.1}),))
    garden[0]+=timedelta(hours=1)
    assert honey("wildflower")==1 and honey("lavender")==0
    assert state()["hive"]["honey_hours"]==1
    with db.connect() as c:
        mix=json.loads(c.execute("SELECT nectar_mix FROM bee_hive").fetchone()[0])
    assert mix=={"lavender":1.0}


def test_faster_hours_contribute_more_to_honey_type(garden):
    bloom_fixture()
    install(sugar=False)
    with db.connect() as c:
        hive=dict(bees.active_hive(c))
        for tick in range(75):
            nectar={"jasmine":11} if tick<45 else {"lavender":1}
            progress,mix,_=bees._advance_honey(c,hive,garden[0],nectar,10)
            hive.update(honey_hours=progress,nectar_mix=mix)
    assert honey("jasmine")==1

def test_migrate_existing_hive_auto_position_and_preserve_workers(garden):
    plant()
    install()
    stock(wild=2,raised=3)
    with db.connect() as c:
        c.execute("UPDATE bee_hive SET x_cm=NULL,y_cm=NULL")
    db.init_db()
    r=state()
    assert r["hive"]["active"] and r["hive"]["x_cm"] is not None
    assert r["wild_bees"]==2 and r["raised_bees"]==3 and r["hive"]["queen_present"]
