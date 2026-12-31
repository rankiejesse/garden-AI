from datetime import datetime, timedelta, timezone

import pytest

from flower_garden import bees, breeding, db, engine, server
from flower_garden.lifecycle import lifecycle_profile


def action(tool_name, **args):
    return server.mcp._tool_manager.get_tool(tool_name).fn(**args)


@pytest.fixture
def garden(tmp_path, monkeypatch):
    now = [datetime(2027, 8, 1, tzinfo=timezone.utc)]
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "garden.sqlite")
    for module in (engine, server):
        monkeypatch.setattr(module, "now_utc", lambda: now[0])
    db.init_db()
    with db.connect() as conn:
        conn.execute("UPDATE account SET coins=500")
    assert server.buy_item("pot_large")["ok"]
    assert server.create_pot("pot_large")["ok"]
    assert server.buy_item("soil_basic", 15)["ok"]
    assert server.fill_pot(1, 15)["ok"]
    return now


def parents(species="marigold"):
    assert server.buy_item("seed_" + species, 2)["ok"]
    ids = [server.plant_seed(species, 1)["plant_id"] for _ in range(2)]
    lifecycle = lifecycle_profile(species)
    age = (engine.SPECIES[species]["days_to_maturity"] + lifecycle["flowering_days"])*24-2
    with db.connect() as conn:
        conn.execute("UPDATE plants SET stage='flowering',flower_count=1,age_hours=? WHERE id IN (?,?)", (age,*ids))
    return ids


def pollinate(father, mother):
    return action("pollinate_flowers", father_plant_id=father, mother_plant_id=mother)


def test_brush_migration_discount_and_fifo(garden):
    garden[0] = garden[0].replace(day=18)
    father, mother = parents()
    with db.connect() as conn:
        conn.execute("DROP TABLE pollination_brushes")
        conn.execute("UPDATE inventory SET quantity=2 WHERE item_id=?", (breeding.BRUSH,))
    db.init_db()
    started = action("get_breeding_status")["brushes"]
    assert [brush["durability"] for brush in started] == [15, 15]
    assert server.buy_item(breeding.BRUSH, 2)["cost"] == 28.5
    assert not pollinate(father, 999)["ok"]
    assert [brush["durability"] for brush in action("get_breeding_status")["brushes"]] == [15]*4
    with db.connect() as conn:
        conn.execute("UPDATE plants SET flower_count=46 WHERE id=?", (mother,))
    for index in range(15):
        used = pollinate(father, mother)["brush_used"]
        assert used == {"id": started[0]["id"], "durability": 14-index, "depleted": index == 14}
    assert pollinate(father, mother)["brush_used"]["id"] == started[1]["id"]
    db.init_db()
    row = next(item for item in server.get_inventory() if item["item_id"] == breeding.BRUSH)
    assert row["quantity"] == 3
    assert [brush["durability"] for brush in row["brushes"]] == [14, 15, 15]
    for _ in range(30):
        assert pollinate(father, mother)["ok"]
    assert pollinate(father, mother)["error"] == "双亲都须在自己的阳台上，且至少有一朵开放的花"
    with db.connect() as conn:
        conn.execute("UPDATE plants SET flower_count=20 WHERE id=?", (mother,))
    for _ in range(14):
        assert pollinate(father, mother)["ok"]
    db.init_db()
    assert not action("get_breeding_status")["has_brush"]
    assert not any(item["item_id"] == breeding.BRUSH for item in server.get_inventory())
    assert "购买" in pollinate(father, mother)["error"]


def test_pollination_shared_pot_nectar_harvest_and_old_action(garden):
    father, mother = parents()
    assert not pollinate(father, mother)["ok"]
    assert server.buy_item("pollination_brush")["ok"]
    assert not pollinate(father, father)["ok"]
    pod = pollinate(father, mother)["pod"]
    ready = datetime.fromisoformat(pod["ready_at"])
    assert 3 <= (ready-garden[0]).days <= 7
    assert not pollinate(father, mother)["ok"]
    with db.connect() as conn:
        assert bees.nectar_counts(conn) == {"marigold": 1}
    assert not server.harvest_flowers(mother)["ok"]
    fid = server.harvest_flowers(father)["flower_ids"][0]
    assert not action("cross_flowers", first_id=fid, second_id=fid, pot_id=1, name="测试")["ok"]
    assert not action("harvest_hybrid_seeds", pollination_id=pod["id"])["ok"]
    garden[0] = ready + timedelta(hours=4)
    db.init_db()
    assert server.inspect_plant(mother)["stage"] == "senescence"
    seeds = action("harvest_hybrid_seeds", pollination_id=pod["id"])
    assert 1 <= seeds["seeds_harvested"] <= 3
    assert not action("harvest_hybrid_seeds", pollination_id=pod["id"])["ok"]
    inventory = {row["item_id"]:row["quantity"] for row in server.get_inventory()}
    assert inventory["hybrid_seed"] == seeds["seeds_harvested"]
    assert inventory["pollination_brush"] == 1
    first = seeds["seed_ids"][0]
    result = action("sow_hybrid_seed", seed_id=first, pot_id=1)
    assert result["ok"] and result["sterile"] and not result["discovered"]
    assert not action("sow_hybrid_seed", seed_id=first, pot_id=1)["ok"]
    child = result["plant_id"]
    assert server.inspect_plant(child)["breeding"]["mother_id"] == mother
    assert not server.propagate_plant(child, 1)["ok"]
    with db.connect() as conn:
        conn.execute("UPDATE plants SET stage='flowering', flower_count=1 WHERE id IN (?,?)", (child, father))
    assert not pollinate(child, father)["ok"]
    assert not pollinate(father, child)["ok"]


@pytest.mark.parametrize("death_before_ripeness", [True, False])
def test_offline_death_uses_actual_time(garden, death_before_ripeness):
    father, mother = parents()
    assert server.buy_item("pollination_brush")["ok"]
    pod = pollinate(father, mother)["pod"]
    ripe = datetime.fromisoformat(pod["ready_at"])
    death_hours = int((ripe-garden[0]).total_seconds()//3600) + (-2 if death_before_ripeness else 2)
    lifecycle = lifecycle_profile("marigold")
    lifetime = (engine.SPECIES["marigold"]["days_to_maturity"]+lifecycle["flowering_days"]+
                lifecycle["senescence_days"])*24
    with db.connect() as conn:
        conn.execute("UPDATE plants SET age_hours=?,water=95 WHERE id=?", (lifetime-death_hours, mother))
    garden[0] = ripe + timedelta(days=1)
    assert not server.inspect_plant(mother)["alive"]
    result = action("harvest_hybrid_seeds", pollination_id=pod["id"])
    assert result["ok"] is not death_before_ripeness


def test_hybrid_pricing_for_single_stems_and_bouquet(garden):
    father, mother = parents()
    with db.connect() as conn:
        ids = []
        for plant_id in (father, mother, father):
            ids.append(conn.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score)
                VALUES(?,'marigold',?,100)""", (plant_id,garden[0].isoformat())).lastrowid)
    original = server.quote_bouquet(ids, "florist_mix")
    assert original["ok"]
    with db.connect() as conn:
        conn.execute("UPDATE flowers SET breeding_multiplier=1.2 WHERE id=?", (ids[0],))
        conn.execute("INSERT INTO cultivars VALUES(?, '稀有杂交', '琥珀镶边', '单瓣', '淡香', 2, ?, ?)",
                     (mother,father,mother))
        rare_stem = conn.execute("SELECT * FROM flowers WHERE id=?", (ids[1],)).fetchone()
        assert breeding.flower_multiplier(conn, rare_stem) == 1.5
    premium = server.quote_bouquet(ids, "florist_mix")
    assert premium["market_price"] == pytest.approx(original["market_price"] * (1.2+1.5+1)/3, abs=.02)
    bouquet = server.make_bouquet(ids, "florist_mix")
    sale = server.quote_bouquet_sale(bouquet["bouquet_id"])
    assert sale["estimated_revenue"] == premium["actual_price"]
    with db.connect() as conn:
        fresh_stem = conn.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score)
            VALUES(?,'marigold',?,100)""", (mother,garden[0].isoformat())).lastrowid
    price = server.quote_fresh_flower(fresh_stem)
    assert price["breeding_multiplier"] == 1.5
    assert price["estimated_revenue"] == round(price["market_price"] * .7 * 1.5, 2)
    before = server.get_garden_status()["coins"]
    sold = server.sell_fresh_flower(fresh_stem)
    assert sold["revenue"] == price["estimated_revenue"]
    assert sold["balance"] == round(before + price["estimated_revenue"], 2)
    assert not server.sell_fresh_flower(fresh_stem)["ok"]
    assert server.get_transactions()[0]["amount"] == sold["revenue"]
    with db.connect() as conn:
        assert conn.execute("SELECT quantity FROM local_market_sales WHERE item='flower:marigold'").fetchone()[0] == 1


def test_perennial_keeps_reblooming_as_sterile_f1(garden):
    father, mother = parents("mini_rose")
    with db.connect() as conn:
        conn.execute("""INSERT INTO cultivars VALUES(?, '旧月季', '粉红', '单瓣', '淡香', 2, ?, ?)""",
                     (mother, father, mother))
        conn.execute("UPDATE plants SET flower_count=0 WHERE id=?", (mother,))
    profile = lifecycle_profile("mini_rose")
    for _ in range(profile["rebloom_interval_days"]+2):
        server.water_plant(mother, 100)
        garden[0] += timedelta(days=1)
    detail = server.inspect_plant(mother)
    assert detail["sterile"] and detail["alive"] and detail["stage"]=="flowering"
    assert server.harvest_flowers(mother)["ok"]
    assert not server.propagate_plant(mother,1)["ok"]
