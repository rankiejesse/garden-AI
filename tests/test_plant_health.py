from datetime import datetime, timezone

from flower_garden import db, server
from flower_garden.catalog import ITEMS
from flower_garden.plant_health import ISSUES, issue_risk


def test_every_common_issue_has_a_shop_treatment():
    assert len(ISSUES) >= 10
    for issue_id, issue in ISSUES.items():
        item = ITEMS[issue["treatment"]]
        assert item["kind"] == "treatment"
        assert issue_id in item["treats"]


def test_wet_poorly_drained_soil_increases_root_rot_risk():
    weather = {"humidity": 85, "temperature": 24}
    healthy = {"disease_load": 0, "drainage": 75}
    waterlogged = {"disease_load": 35, "drainage": 25}
    good = issue_risk("root_rot", weather, 55, .7, healthy, 24*12)
    bad = issue_risk("root_rot", weather, 100, .2, waterlogged, 24*12)
    assert bad > good


def test_diagnosis_and_targeted_treatment_consume_shop_inventory(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "health.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    from flower_garden import engine
    monkeypatch.setattr(engine, "now_utc", lambda: now)
    with db.connect() as conn:
        pot = conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
            VALUES('pot_small',2,2,100,225)""")
        pot_id = pot.lastrowid
        plant = conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
            stage,health,water,nutrients,alive) VALUES('marigold',?,?,?,'vegetative',100,60,60,1)""",
            (pot_id, now.isoformat(), now.isoformat()))
        plant_id = plant.lastrowid
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'aphids','pest',45,'active',1,1)""", (plant_id,))
    assert server.buy_item("insecticidal_soap", 1)["ok"]
    diagnosis = server.diagnose_plant(plant_id)
    assert diagnosis["issues"][0]["issue_id"] == "aphids"
    wrong = server.treat_plant(plant_id, "fungicide_sulfur")
    assert not wrong["ok"]
    treated = server.treat_plant(plant_id, "insecticidal_soap")
    assert treated["ok"] and treated["resolved"]
    final = server.inspect_plant(plant_id)
    assert final["active_issues"] == []


def _create_test_plant(conn, species_id, x=0, y=0):
    pot = conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm)
        VALUES('pot_small',2,2,100,225,?,?)""", (x,y))
    pot_id = pot.lastrowid
    plant = conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
        stage,health,water,nutrients,alive) VALUES(?,?,?,?,'vegetative',100,60,60,1)""",
        (species_id,pot_id,"2026-06-01T00:00:00+00:00","2026-06-01T00:00:00+00:00"))
    return plant.lastrowid


def test_warnings_match_status_details_and_diagnosis(tmp_path,monkeypatch):
    from flower_garden import engine

    monkeypatch.setattr(db,"DB_PATH",tmp_path/"warnings.sqlite3")
    now=datetime(2026,6,1,tzinfo=timezone.utc)
    monkeypatch.setattr(server,"now_utc",lambda:now)
    monkeypatch.setattr(engine,"now_utc",lambda:now)
    db.init_db()
    with db.connect() as c:
        pid=_create_test_plant(c,"marigold")

    def warnings(water):
        with db.connect() as c:
            c.execute("UPDATE plants SET water=? WHERE id=?",(water,pid))
        result=server.inspect_plant(pid)["warnings"]
        assert server.get_garden_status()["plants"][0]["warnings"]==result
        assert server.diagnose_plant(pid)["warnings"]==result
        return result

    assert warnings(85)==[]
    assert [item["id"] for item in warnings(85.01)]==["overwet"]
    threshold=65+(18+12-2.25)*35/32
    assert len(warnings(threshold-.001))==1
    assert warnings(threshold)[-1]["status"]=="risk"
    assert server.diagnose_plant(pid)["diagnosis"]=="未发现活动病虫害"
    assert warnings(70)==[]
    with db.connect() as c:
        c.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?,'root_rot','disease',45,'active',1,1)""",(pid,))
    diagnosed,=warnings(70)
    assert diagnosed["status"]=="confirmed" and diagnosed["severity"]==45
    assert diagnosed["treatment_name"]=="木霉菌生防制剂"


def test_species_susceptibility_differs_by_family():
    from flower_garden.plant_health import susceptibility_multiplier
    assert susceptibility_multiplier("rose", "leaf_spot") > susceptibility_multiplier("marigold", "leaf_spot")
    assert susceptibility_multiplier("rose", "aphids") > 1


def test_isolation_reduces_nearby_transmission(tmp_path, monkeypatch):
    from flower_garden.plant_health import _transmission_pressure
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "spread.sqlite3")
    db.init_db()
    with db.connect() as conn:
        source = _create_test_plant(conn, "rose", 0, 0)
        target = _create_test_plant(conn, "mini_rose", 20, 0)
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'aphids','pest',80,'active',1,1)""", (source,))
        day = next(day for day in range(1,100)
                   if _transmission_pressure(conn,target,"aphids",day,False)>0)
        exposed = _transmission_pressure(conn,target,"aphids",day,False)
        isolated = _transmission_pressure(conn,target,"aphids",day,True)
        assert exposed > isolated
        conn.execute("UPDATE plants SET is_isolated=1 WHERE id=?", (source,))
        blocked = _transmission_pressure(conn,target,"aphids",day,False)
        assert blocked == 0


def test_preventive_care_is_purchased_consumed_and_expires(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "prevention.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    from flower_garden import engine
    monkeypatch.setattr(engine, "now_utc", lambda: now)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
    assert server.buy_item("preventive_horticultural_oil", 1)["ok"]
    applied = server.apply_preventive_care(plant_id, "preventive_horticultural_oil")
    assert applied["ok"]
    assert set(applied["protected_issues"]) == {"aphids","spider_mites","whiteflies","thrips"}
    state = server.inspect_plant(plant_id)
    assert len(state["active_preventions"]) == 4
    assert state["is_isolated"] is False
    isolated = server.isolate_plant(plant_id)
    assert isolated["ok"] and isolated["is_isolated"]
    released = server.isolate_plant(plant_id, False)
    assert released["ok"] and not released["is_isolated"]


def test_pruning_reduces_foliar_issue_and_requires_debris_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pruning.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    from flower_garden import engine
    monkeypatch.setattr(engine, "now_utc", lambda: now)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'aphids','pest',60,'active',1,1)""", (plant_id,))
    assert not server.prune_plant(plant_id)["ok"]
    assert server.buy_item("shears", 1)["ok"]
    pruned = server.prune_plant(plant_id)
    assert pruned["ok"] and pruned["debris_created"] == 1
    state = server.inspect_plant(plant_id)
    assert state["active_issues"][0]["severity"] < 60
    with db.connect() as conn:
        debris = conn.execute("SELECT COUNT(*) n FROM plant_debris WHERE cleaned_at IS NULL").fetchone()["n"]
        assert debris == 1
    cleaned = server.clean_pruning_debris()
    assert cleaned["ok"] and cleaned["cleaned_count"] == 1
    assert server.clean_pruning_debris()["cleaned_count"] == 0


def test_uncleared_pruning_debris_adds_nearby_risk_then_cleanup_removes_it(tmp_path, monkeypatch):
    from flower_garden.plant_health import _debris_pressure
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "debris.sqlite3")
    db.init_db()
    with db.connect() as conn:
        source = _create_test_plant(conn, "rose", 0, 0)
        target = _create_test_plant(conn, "mini_rose", 20, 0)
        conn.execute("""INSERT INTO plant_debris(source_plant_id,issue_id,severity,created_at)
            VALUES(?, 'aphids',70,'2026-06-01T00:00:00+00:00')""", (source,))
        day = next(day for day in range(1,100)
                   if _debris_pressure(conn,target,"aphids",day)>0)
        assert _debris_pressure(conn,target,"aphids",day) > 0
        conn.execute("UPDATE plant_debris SET cleaned_at='2026-06-02T00:00:00+00:00' WHERE source_plant_id=?", (source,))
        assert _debris_pressure(conn,target,"aphids",day) == 0


def test_recovery_regrows_foliage_and_restores_resilience(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "recovery.sqlite3")
    db.init_db()
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature": 1.0, "light": 1.0, "water": 1.0, "nutrients": 1.0, "combined": 1.0
    })
    monkeypatch.setattr(engine, "balcony_settings", lambda conn: {"ventilation": .7})
    monkeypatch.setattr(engine, "advance_plant_health", lambda conn, plant_id, age, weather, water, soil, ventilation, health: health)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("""UPDATE plants SET age_hours=24*12,recovery_progress=19,
            resilience=80,leaf_damage=20,leaf_count=8 WHERE id=?""", (plant_id,))
        plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        engine.simulate_plant(conn, plant, now=start+timedelta(days=1),
                              weather={"temperature":22,"humidity":50,"light":.8,"rain_to_pot":0})
        after = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        assert after["leaf_count"] == 9
        assert after["leaf_damage"] == 0
        assert after["recovery_progress"] < 20
        assert after["resilience"] > 80
    inspected = server.inspect_plant(plant_id)
    assert inspected["recovery_status"]["resilience"] > 80
    assert inspected["recovery_status"]["leaf_damage"] == 0


def test_active_disease_slows_recovery_and_reduces_resilience(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "illness_recovery.sqlite3")
    db.init_db()
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature": 1.0, "light": 1.0, "water": 1.0, "nutrients": 1.0, "combined": 1.0
    })
    monkeypatch.setattr(engine, "balcony_settings", lambda conn: {"ventilation": .7})
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("UPDATE plants SET age_hours=24*12,resilience=80,recovery_progress=10 WHERE id=?",
                     (plant_id,))
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'aphids','pest',20,'active',12,12)""", (plant_id,))
        plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        engine.simulate_plant(conn, plant, now=start+timedelta(days=1),
                              weather={"temperature":22,"humidity":50,"light":.8,"rain_to_pot":0})
        after = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        assert after["resilience"] < 80
        assert after["recovery_progress"] < 10


def test_deciduous_perennial_enters_winter_dormancy_and_reduces_consumption(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "seasonal.sqlite3")
    db.init_db()
    monkeypatch.setattr(engine, "balcony_settings", lambda conn: {"ventilation": .7, "hemisphere":"north"})
    monkeypatch.setattr(engine, "environment_at", lambda when, conn=None: {
        "temperature":8,"humidity":55,"light":.1,"rain_to_pot":0
    })
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature":.7,"light":.5,"water":1.0,"nutrients":1.0,"combined":.8
    })
    monkeypatch.setattr(engine, "advance_plant_health", lambda conn, plant_id, age, weather, water, soil, ventilation, health: health)
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("""UPDATE plants SET last_simulated_at=?,age_hours=24*30,
            water=60,nutrients=60,leaf_count=8 WHERE id=?""",(start.isoformat(),plant_id))
        plant = conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        engine.simulate_plant(conn,plant,now=start+timedelta(days=1))
        after = conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        assert after["season_state"] == "dormant"
        assert after["stage"] == "dormancy"
        assert after["dormancy_hours"] >= 24
        assert after["leaf_count"] == 2
        assert after["water"] > 56
        assert after["health"] >= 99


def test_dormant_perennial_wakes_after_spring_warming(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "spring.sqlite3")
    db.init_db()
    monkeypatch.setattr(engine, "balcony_settings", lambda conn: {"ventilation": .7, "hemisphere":"north"})
    monkeypatch.setattr(engine, "environment_at", lambda when, conn=None: {
        "temperature":21,"humidity":55,"light":.7,"rain_to_pot":0
    })
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature":1.0,"light":1.0,"water":1.0,"nutrients":1.0,"combined":1.0
    })
    monkeypatch.setattr(engine, "advance_plant_health", lambda conn, plant_id, age, weather, water, soil, ventilation, health: health)
    start = datetime(2027, 2, 28, tzinfo=timezone.utc)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("""UPDATE plants SET last_simulated_at=?,age_hours=24*60,
            season_state='dormant',dormancy_hours=480,leaf_count=1 WHERE id=?""",(start.isoformat(),plant_id))
        plant = conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        engine.simulate_plant(conn,plant,now=start+timedelta(days=1))
        after = conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        assert after["season_state"] == "active"
        assert after["dormancy_hours"] == 0
        assert after["last_season_year"] == 2027
        assert after["leaf_count"] >= 2


def test_seasons_respect_hemisphere():
    from flower_garden.lifecycle import garden_season
    summer = datetime(2026, 7, 15, tzinfo=timezone.utc)
    winter = datetime(2026, 1, 15, tzinfo=timezone.utc)
    assert garden_season(summer, "north") == "summer"
    assert garden_season(summer, "south") == "winter"
    assert garden_season(winter, "north") == "winter"
    assert garden_season(winter, "south") == "summer"


def test_preserve_flower_creates_permanent_dedicated_album_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "dried_flowers.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        cur = conn.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score)
            VALUES(?,?,?,?)""",(plant_id,"rose",now.isoformat(),96.5))
        flower_id = cur.lastrowid
    result = server.preserve_flower(flower_id,"愿你每年都开得比去年更好。","https://example.com/rose.jpg")
    assert result["ok"] and result["permanent"] and not result["resellable"]
    assert result["score"] == 96.5
    with db.connect() as conn:
        flower = conn.execute("SELECT status FROM flowers WHERE id=?",(flower_id,)).fetchone()
        assert flower["status"] == "dried"
    album = server.get_dried_flower_album()
    assert len(album) == 1
    assert album[0]["flower_id"] == flower_id
    assert album[0]["dedication"] == "愿你每年都开得比去年更好。"
    assert album[0]["image_url"] == "https://example.com/rose.jpg"
    duplicate = server.preserve_flower(flower_id,"第二句寄语")
    assert not duplicate["ok"]


def test_dried_flower_requires_dedication_and_valid_image_url(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "dried_validation.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        flower_id = conn.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score)
            VALUES(?,?,?,?)""",(plant_id,"rose",now.isoformat(),88)).lastrowid
    assert not server.preserve_flower(flower_id,"").get("ok")
    assert not server.preserve_flower(flower_id,"留住春天","file:///tmp/rose.png").get("ok")
    with db.connect() as conn:
        status = conn.execute("SELECT status FROM flowers WHERE id=?",(flower_id,)).fetchone()["status"]
        assert status == "inventory"


def test_severe_root_rot_causes_health_and_root_damage(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "root_damage.sqlite3")
    db.init_db()
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature": 1.0, "light": 1.0, "water": 1.0, "nutrients": 1.0, "combined": 1.0
    })
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("UPDATE plants SET age_hours=288,root_health=100 WHERE id=?", (plant_id,))
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'root_rot','disease',100,'active',12,12)""", (plant_id,))
        plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        engine.simulate_plant(conn, plant, now=start+timedelta(days=1),
                              weather={"temperature":22,"humidity":50,"light":.8,"rain_to_pot":0})
        after = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
        assert after["health"] < 98
        assert after["root_health"] < 98


def test_active_bloom_pests_reduce_harvest_quality(tmp_path, monkeypatch):
    from flower_garden.plant_health import active_issue_effects
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bloom_damage.sqlite3")
    db.init_db()
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: now)
    from flower_garden import engine
    monkeypatch.setattr(engine, "now_utc", lambda: now)
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("UPDATE plants SET stage='flowering',flower_count=1 WHERE id=?", (plant_id,))
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'thrips','pest',100,'active',1,1)""", (plant_id,))
        impacts = active_issue_effects(conn, plant_id)
        assert impacts["flower_damage"] == 50
        assert impacts["bloom_yield_loss"] == 2
    sick = server.harvest_flowers(plant_id,1)
    assert sick["ok"]
    with db.connect() as conn:
        conn.execute("UPDATE plant_issues SET status='resolved',severity=0 WHERE plant_id=?", (plant_id,))
        conn.execute("UPDATE plants SET flower_count=1 WHERE id=?", (plant_id,))
        assert active_issue_effects(conn, plant_id)["flower_damage"] == 0
    cured = server.harvest_flowers(plant_id,1)
    assert cured["ok"]
    assert cured["individual_scores"][0] - sick["individual_scores"][0] > 10


def test_leaf_disease_damage_scales_with_severity(tmp_path, monkeypatch):
    from flower_garden.plant_health import active_issue_effects
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "leaf_damage.sqlite3")
    db.init_db()
    with db.connect() as conn:
        plant_id = _create_test_plant(conn, "rose")
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?, 'spider_mites','pest',25,'active',1,1)""", (plant_id,))
        low = active_issue_effects(conn, plant_id)
        conn.execute("UPDATE plant_issues SET severity=100 WHERE plant_id=?", (plant_id,))
        high = active_issue_effects(conn, plant_id)
        assert low["leaf_damage_daily"] == 2
        assert high["leaf_damage_daily"] == 8
        assert high["root_loss_daily"] == 0


def test_severe_flower_and_leaf_pests_reduce_new_blooms_and_damage_leaves(tmp_path, monkeypatch):
    from datetime import timedelta
    from flower_garden import engine
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "yield_damage.sqlite3")
    db.init_db()
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(engine, "phase_for_age", lambda *args: "flowering")
    monkeypatch.setattr(engine, "suitability_factors", lambda *args: {
        "temperature": 1.0, "light": 1.0, "water": 1.0, "nutrients": 1.0, "combined": 1.0
    })
    with db.connect() as conn:
        healthy = _create_test_plant(conn, "rose", 0, 0)
        sick = _create_test_plant(conn, "rose", 200, 0)
        conn.execute("UPDATE plants SET age_hours=288,leaf_count=8 WHERE id IN (?,?)", (healthy,sick))
        conn.execute("UPDATE plants SET leaf_damage=19 WHERE id=?", (sick,))
        for issue_id in ("thrips","spider_mites"):
            conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
                VALUES(?, ?, 'pest',100,'active',12,12)""", (sick,issue_id))
        # Resolve a one-hour transition to flowering, then let the daily damage tick run.
        for plant_id in (healthy,sick):
            plant = conn.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
            engine.simulate_plant(conn, plant, now=start+timedelta(days=1),
                                  weather={"temperature":22,"humidity":50,"light":.8,"rain_to_pot":0})
        good = conn.execute("SELECT * FROM plants WHERE id=?", (healthy,)).fetchone()
        bad = conn.execute("SELECT * FROM plants WHERE id=?", (sick,)).fetchone()
        assert good["flower_count"] == 3
        assert bad["flower_count"] == 1
        assert bad["leaf_damage"] > 20
        assert bad["leaf_count"] < good["leaf_count"]
