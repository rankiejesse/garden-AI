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
