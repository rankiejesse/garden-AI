from datetime import timedelta

from flower_garden import reproduction
from flower_garden.engine import now_utc


def test_propagation_accepts_92_and_requires_first_bud(monkeypatch):
    from flower_garden import breeding, discovery

    monkeypatch.setattr(breeding, "sterile", lambda *args: False)
    monkeypatch.setattr(discovery, "has_bloom", lambda *args: False)
    plant = dict(id=1, species_id="geranium", health=86, water=65, nutrients=65,
                 stress_hours=0, stage="seedling", alive=1, uprooted=0, season_state="",
                 propagation_unlocked=0, last_propagated_at=None, propagation_count=0)
    now = now_utc()
    status = reproduction.status(None, plant, now)
    assert status["required_score"] == 92 and status["mother_score"] == 92.3
    assert not status["eligible"]
    plant["stage"] = "bud"
    assert reproduction.status(None, plant, now)["eligible"]
    plant.update(stage="vegetative", propagation_unlocked=1)
    assert reproduction.status(None, plant, now)["eligible"]
    plant["stage"] = "dormancy"
    assert not reproduction.status(None, plant, now)["eligible"]
    plant.update(stage="vegetative", health=85)
    assert not reproduction.status(None, plant, now)["eligible"]


def test_existing_cooldowns_are_recalculated_from_last_success():
    now = now_utc()
    for species, days in (("geranium", 40), ("tulip", 60)):
        assert reproduction.cooldown_days(species) == days
        assert reproduction.cooldown_remaining((now-timedelta(days=days-1)).isoformat(), species, now) == 86400
        assert reproduction.cooldown_remaining((now-timedelta(days=days)).isoformat(), species, now) == 0


def test_success_starts_cooldown_but_invalid_destination_does_not(tmp_path, monkeypatch):
    from flower_garden import db, server

    now = now_utc()
    monkeypatch.setattr(server, "now_utc", lambda: now)
    with db.using_database(tmp_path/"garden.sqlite"):
        db.init_db()
        with db.connect() as conn:
            conn.executemany("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
                                VALUES('pot_large',15,15,100,1600)""", [(), ()])
            mother = conn.execute("""INSERT INTO plants(species_id,pot_id,stage,age_hours,planted_at,
                    last_simulated_at,health,water,nutrients,root_volume_l)
                    VALUES('geranium',1,'bud',1600,?,?,86,65,65,4)""",
                    (now.isoformat(), now.isoformat())).lastrowid
        assert not server.propagate_plant(mother, 999)["ok"]
        assert server.get_propagation_status(mother)["propagation_count"] == 0
        with db.connect() as conn:
            assert conn.execute("SELECT health FROM plants WHERE id=?", (mother,)).fetchone()[0] == 86
        result = server.propagate_plant(mother, 2)
        assert result["ok"] and result["cooldown_days"] == 40
        status = server.get_propagation_status(mother)
        assert status["propagation_count"] == 1 and status["cooldown_remaining_seconds"] == 40*86400
        assert not server.get_propagation_status(result["offspring_plant_id"])["eligible"]
        with db.connect() as conn:
            assert conn.execute("SELECT health FROM plants WHERE id=?", (mother,)).fetchone()[0] == 84
