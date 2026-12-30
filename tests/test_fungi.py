from datetime import datetime, timedelta, timezone

import pytest

from flower_garden import dashboard, db, engine, fungi, multiplayer, server
from flower_garden.catalog import SPECIES
from flower_garden.fungi_catalog import BOX, FRESH_COVER, FUNGI


def action(name, **args):
    return server.mcp._tool_manager.get_tool(name).fn(**args)


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path/"fungi.sqlite3")
    now = [datetime(2026,4,1,tzinfo=timezone.utc)]
    monkeypatch.setattr(engine, "now_utc", lambda: now[0])
    monkeypatch.setattr(server, "now_utc", lambda: now[0])
    monkeypatch.setattr(fungi, "environment_at", lambda *_: {
        "temperature": 19, "humidity": 74, "light": .24, "wind_factor": .53,
    })
    db.init_db()
    return now


def setup_box(species="fly_agaric"):
    assert server.buy_item(BOX)["ok"]
    box = action("create_fungus_box",x_cm=0,y_cm=0)["box_id"]
    assert server.buy_item(f"fungus_bag_{species}")["ok"]
    assert action("load_fungus_bag",box_id=box,species_id=species)["ok"]
    return box


def check(box):
    return action("get_fungus_box",box_id=box)["boxes"][0]


def install_cover(box):
    assert server.buy_item(FRESH_COVER)["ok"]
    return action("install_fungus_device",box_id=box,item_id=FRESH_COVER)


def test_festival_maturity_resolves_offline_and_stacks_with_cover(garden):
    garden[0]=datetime.fromisoformat("2027-06-20T22:00:00+08:00")
    box=setup_box()
    assert install_cover(box)["ok"]
    with db.connect() as conn:
        conn.execute("UPDATE fungus_bags SET stage='fruiting',progress=? WHERE box_id=?",
                     (FUNGI["fly_agaric"].hours[2],box))
    garden[0]+=timedelta(hours=4)
    ready=check(box)
    assert ready["stage"]=="ripe"
    with db.connect() as conn:
        bag=fungi.last_bag(conn,box)
        assert bag["festival_hours"]==12
        ripe_at=fungi.stamp(bag["ripe_at"])
    assert datetime.fromisoformat(ready["best_until"])-ripe_at == timedelta(hours=FUNGI["fly_agaric"].window+12+48)


def test_fresh_cover_keeps_each_of_three_flushes_until_harvest(garden):
    box=setup_box()
    assert install_cover(box)["ok"]
    assert not action("install_fungus_device",box_id=box,item_id=FRESH_COVER)["ok"]
    for batch,hours in enumerate((41,28,28),1):
        assert action("mist_fungus_box",box_id=box,humidity_points=10)["ok"]
        garden[0]+=timedelta(hours=hours)
        ripe=check(box)
        for _ in range(12):
            if ripe["stage"]=="ripe":
                break
            garden[0]+=timedelta(hours=1)
            ripe=check(box)
        assert ripe["stage"]=="ripe" and ripe["batch"]==batch and not ripe["preserving"]
        garden[0]+=timedelta(hours=60)
        held=check(box)
        assert held["stage"]=="ripe" and held["batch"]==batch and held["preserving"]
        assert held["harvestable"]==ripe["harvestable"] and held["quality"]==ripe["quality"]
        sale=action("harvest_fungi",box_id=box)
        assert sale["ok"] and sale["next_stage"]==("spent" if batch==3 else "rest")


def test_fresh_cover_offline_expiry_does_not_restore_or_retroactively_age(garden):
    box=setup_box()
    assert install_cover(box)["ok"]
    with db.connect() as conn:
        installed=garden[0]-timedelta(days=60)+timedelta(hours=66,minutes=30)
        conn.execute("UPDATE fungus_boxes SET cover_installed_at=?",(installed.isoformat(),))
    garden[0]+=timedelta(hours=65)
    held=check(box)
    assert held["preserving"]
    assert held["fresh_cover"]["remaining_hours"]==1.5
    garden[0]+=timedelta(hours=3)
    after=check(box)
    assert after["stage"]=="spores" and not after["preserving"]
    assert after["fresh_cover"]["status_label"]=="已过期"
    assert install_cover(box)["ok"]
    current=check(box)
    assert current["stage"]=="spores" and current["best_until"]==held["best_until"]
    harvested=action("harvest_fungi",box_id=box)
    assert harvested["ok"] and harvested["quality"]==pytest.approx(held["quality"]-6)


def test_fresh_cover_storage_and_reinstall_cannot_extend_same_flush(garden):
    box=setup_box()
    assert install_cover(box)["ok"]
    garden[0]+=timedelta(hours=64)
    deadline=check(box)["best_until"]
    assert action("store_fungus_box",box_id=box)["ok"]
    garden[0]+=timedelta(hours=6)
    assert action("place_stored_fungus_box",box_id=box,x_cm=0,y_cm=0)["ok"]
    assert check(box)["best_until"]==deadline
    assert action("remove_fungus_device",box_id=box,item_id=FRESH_COVER)["ok"]
    assert action("get_fungus_box")["stored_fresh_covers"]
    assert action("install_fungus_device",box_id=box,item_id=FRESH_COVER)["ok"]
    assert check(box)["stage"]=="spores"
    garden[0]+=timedelta(hours=12)
    assert not action("harvest_fungi",box_id=box)["ok"]


def test_reusable_fresh_cover_retains_first_install_expiry_in_another_box(garden):
    box=setup_box()
    assert install_cover(box)["ok"]
    expires=check(box)["fresh_cover"]["expires"]
    garden[0]+=timedelta(days=10)
    assert action("remove_fungus_device",box_id=box,item_id=FRESH_COVER)["ok"]
    garden[0]+=timedelta(days=2)
    assert server.buy_item(BOX)["ok"]
    second=action("create_fungus_box",x_cm=50,y_cm=0)["box_id"]
    assert action("install_fungus_device",box_id=second,item_id=FRESH_COVER)["ok"]
    cover=check(second)["fresh_cover"]
    assert cover["expires"]==expires and cover["remaining_hours"]==48*24


def test_offline_missed_window_advances_next_batch_and_is_idempotent(garden):
    box = setup_box()
    garden[0] += timedelta(hours=41)
    assert check(box)["stage"] == "ripe"
    catalog = action("get_fungus_collection")
    assert catalog["records"][0]["cap_mm"] > 0
    assert catalog["records"][0]["unknown_forms"] == 3
    garden[0] += timedelta(hours=22)
    assert check(box)["stage"] == "spores"
    garden[0] += timedelta(hours=13)
    assert not action("harvest_fungi",box_id=box)["ok"]
    garden[0] += timedelta(hours=28)
    after = check(box)
    assert after["batch"] == 2
    assert check(box) == after
    assert not action("get_fungus_box")["harvests"]


def test_three_flushes_early_sale_and_specimen(garden):
    box = setup_box()
    yields = []
    for hours in (41,28,28):
        garden[0] += timedelta(hours=hours)
        harvested = action("harvest_fungi",box_id=box)
        assert harvested["ok"], harvested
        yields.append(harvested["quantity"])
        assert not action("harvest_fungi",box_id=box)["ok"]
        lot = harvested["harvest_id"]
        sold = action("sell_fungi",harvest_id=lot,quantity=1)
        assert 0 < sold["unit_price"] < min(s["base_flower_price"] for s in SPECIES.values())
        if len(yields)==1:
            preserved = action("preserve_fungus",harvest_id=lot,dedication="第一次出菇")
            assert action("display_fungus_specimen",specimen_id=preserved["specimen_id"])["ok"]
            assert action("list_fungus_specimens")["specimens"][0]["dedication"] == "第一次出菇"
    assert yields == [5,3,2]
    assert check(box)["stage"] == "spent"
    assert any(row["kind"]=="fungus_sale" for row in server.get_transactions())
    garden[0] += timedelta(hours=49)
    assert not action("sell_fungi",harvest_id=1,quantity=1)["ok"]
    assert action("remove_fungus_box",box_id=box)["ok"]


def test_devices_manual_decay_space_and_contamination(garden, monkeypatch):
    box = setup_box()
    assert server.buy_item("pot_small")["ok"]
    assert not server.create_pot("pot_small")["ok"]
    assert server.create_pot("pot_small",x_cm=40)["ok"]
    for equipment in ("fungus_meter","fungus_thermostat","fungus_fan"):
        assert server.buy_item(equipment)["ok"]
        assert action("install_fungus_device",box_id=box,item_id=equipment)["ok"]
    assert action("configure_fungus_box",box_id=box,temperature=22,humidity=84,air=.4)["ok"]
    before = check(box)["readings"]
    garden[0] += timedelta(hours=13)
    after = check(box)["readings"]
    assert before["temperature"] == after["temperature"] == 22
    assert before["humidity"] > after["humidity"]
    assert action("remove_fungus_device",box_id=box,item_id="fungus_thermostat")["ok"]
    assert check(box)["readings"]["temperature"] < 22
    assert not action("configure_fungus_box",box_id=box,temperature=100)["ok"]
    monkeypatch.setattr(fungi, "environment_at", lambda *_: {
        "temperature": 45, "humidity": 25, "light": 1, "wind_factor": 0,
    })
    for _ in range(3):
        action("mist_fungus_box",box_id=box,humidity_points=20)
    garden[0] += timedelta(hours=80)
    assert check(box)["stage"] == "contaminated"


def test_contamination_warning_matches_status_without_meter_readings(garden,monkeypatch):
    box=setup_box()
    monkeypatch.setattr(fungi,"environment_at",lambda *_:{
        "temperature":45,"humidity":25,"light":1,"wind_factor":0})
    view=check(box)
    risk,=view["warnings"]
    assert risk["topic"]=="handbook_fungi" and risk["advice"]
    assert "readings" not in view and "suitability" not in view
    assert view["stage"]=="mycelium"
    assert server.get_garden_status()["fungus_boxes"][0]["warnings"]==view["warnings"]


def test_isolated_modes_friendly_care_and_legacy_backfill(tmp_path):
    clock = datetime(2026,4,1,tzinfo=timezone.utc)
    world = multiplayer.World(tmp_path/"world.sqlite3", lambda:clock)
    alice, bob = [world.register(name)["player_key"] for name in ("甲","乙")]
    # Remove the new tables from one snapshot to mimic an older garden.
    with world._transaction() as (c,now):
        path = world._load(c,now,1,tmp_path)
        with db.using_database(path), db.connect() as local:
            local.execute("DROP TABLE fungus_boxes")
        world._save(c,1,path)
    assert world.call(alice,"get_fungus_box")["boxes"] == []
    world.call(alice,"buy_item",{"item_id":BOX})
    box = world.call(alice,"create_fungus_box",{"x_cm":0,"y_cm":0})["box_id"]
    world.call(alice,"buy_item",{"item_id":"fungus_bag_glow_mycena"})
    assert world.call(alice,"load_fungus_bag",{"box_id":box,"species_id":"glow_mycena"})["ok"]
    assert "moisture" not in world.visit(bob,"0000")["fungi"][0]
    world.friendship(bob,"0000")
    world.friendship(alice,"0001","accept")
    before = world.visit(bob,"0000")["fungi"][0]
    assert before["moisture"] == 62 and before["can_mist"]
    assert world.help_fungus(bob,"0000",box)["moisture"] == 70
    with pytest.raises(multiplayer.WorldError):
        world.help_fungus(bob,"0000",box)
    public = world.visit(bob,"0000")["fungi"][0]
    assert public["name"] == "夜光小菇" and "devices" not in public
    assert public["moisture"] == 70 and public["misted_today"] and not public["can_mist"]
    assert world.solo_call(alice,"get_fungus_box")["boxes"] == []
    showcase = world.public_gallery("0000", include_all_svg=True)
    assert "夜光小菇" in dashboard.render_public_gallery(showcase)
    assert "targets" not in showcase["fungus_boxes"][0]


@pytest.mark.parametrize("species", FUNGI)
def test_pricing_has_positive_bag_margin_and_bounded_equipment_payback(species):
    spec = FUNGI[species]
    ideal_margin = sum(spec.yields)*fungi.sale_unit(spec,100)-spec.bag_price
    assert 10 < ideal_margin < 32
    assert 5 <= (40+35+50+30+10+15)/ideal_margin <= 20
    assert fungi.sale_unit(spec,70,40) < fungi.sale_unit(spec,100)

def test_fungus_book_and_earned_badges_backfill_per_balcony(tmp_path):
    clock = datetime(2026, 4, 1, tzinfo=timezone.utc)
    world = multiplayer.World(tmp_path/"world.sqlite3", lambda: clock)
    session, _, _ = world.open_browser_account("菌菇收藏家", "sample-password")
    assert not next(card for card in world.manage_badges(session) if card["id"] == "fungi")["earned"]
    with world._transaction() as (c, now):
        path = world._load(c, now, 1, tmp_path)
        with db.using_database(path), db.connect() as local:
            local.executemany("INSERT INTO fungus_discoveries VALUES(?,?,12,24,3,0)",
                              [(species, now.isoformat()) for species in FUNGI])
            local.execute("INSERT INTO fungus_harvests VALUES(1,?,?,0,100,12,24,NULL,0)",
                          ("fly_agaric", now.isoformat()))
            local.execute("INSERT INTO fungus_specimens VALUES(1,?,?,'',12,24,NULL,0,0)",
                          ("fly_agaric", now.isoformat()))
            html = dashboard.render_discovery(dashboard.discovery.summary(local))
            assert "index-fungi" in html and "毒蝇伞" in html and "最大菌盖" in html
            assert all(form not in html for form in fungi.FORMS.values())
        world._save(c, 1, path)
    cards = {row.get("id"): row for row in world.manage_badges(session, ["fungi"])}
    assert cards["fungi"]["earned"] and cards["fungi"]["slot"] == 1
    assert cards["world:fungus_harvest"]["earned"] and cards["world:fungus_specimen"]["earned"]
    assert not cards["solo:collection:fungi"]["earned"]
    assert not cards["solo:fungus_harvest"]["earned"]
