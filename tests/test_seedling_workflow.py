from datetime import datetime, timedelta, timezone

import pytest

from flower_garden import db, server
from flower_garden.catalog import SPECIES


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "seedlings.sqlite3")
    db.init_db()


def _give(item_id, quantity=1):
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO inventory(item_id,quantity) VALUES(?,?)",
                     (item_id, quantity))


def test_seedling_tray_setup_sowing_and_reusable_dome(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    assert server.buy_item("seedling_tray", 1)["ok"]
    assert server.buy_item("seedling_dome", 1)["ok"]
    item = next(i for i in server.get_shop_catalog() if i["item_id"] == "soil_seedling")
    assert item["unit"] == "L"
    purchase = server.buy_item("soil_seedling", 1.5)
    assert purchase["ok"] and purchase["cost"] == 6
    assert server.buy_item("seed_marigold", 2)["ok"]
    assert server.buy_item("plant_labels", 1)["ok"]

    tray = server.create_seedling_tray()
    assert tray["ok"] and tray["cell_count"] == 72
    tray_id = tray["tray_id"]
    assert server.fill_seedling_tray(tray_id, 1.5)["ok"]
    with db.connect() as conn:
        assert conn.execute("SELECT quantity FROM inventory WHERE item_id='soil_seedling'").fetchone()[0] == 0
    assert server.install_seedling_dome(tray_id)["ok"]
    assert server.remove_seedling_dome(tray_id)["ok"]
    with db.connect() as conn:
        assert conn.execute("SELECT quantity FROM inventory WHERE item_id='seedling_dome'").fetchone()[0] == 1

    seedling = server.sow_seedling(tray_id, "marigold", 1)
    assert seedling["ok"] and seedling["stage"] == "germinating"
    seedling_id = seedling["seedling_id"]
    assert server.sow_seedling(tray_id, "marigold", 1)["ok"] is False
    assert server.water_seedling(seedling_id, 5)["ok"]
    assert server.assign_seedling_label(seedling_id, "春播万寿菊A批")["ok"]

    status = server.get_seedling_tray_status(tray_id)
    assert status["active_seedlings"] == 1
    assert status["empty_cells"] == 71
    assert status["seedlings"][0]["label"] == "春播万寿菊A批"


@pytest.mark.parametrize("species",["marigold","lavender"])
def test_hardening_requires_seven_distinct_days_and_transplant_ready(tmp_path, monkeypatch, species):
    _db(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    _give("pot_large", 0)
    with db.connect() as conn:
        batch = conn.execute(
            """INSERT INTO soil_batches(name,volume_l,ph,organic_matter,drainage,aeration,
               nitrogen,phosphorus,potassium,salinity,disease_load,created_at)
               VALUES('通用营养土',15,6.5,35,65,65,65,55,60,5,0,?)""",
            (now.isoformat(),)
        ).lastrowid
        pot = conn.execute(
            """INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,soil_batch_id)
               VALUES('pot_large',15,15,100,1600,?)""", (batch,)
        ).lastrowid
        tray_id = conn.execute(
            "INSERT INTO seedling_trays(cell_count,substrate_l,created_at) VALUES(72,1.5,?)",
            (now.isoformat(),)
        ).lastrowid
        seedling_id = conn.execute(
            """INSERT INTO seedlings(tray_id,cell_index,species_id,sown_at,last_simulated_at,
               age_hours,stage,health,moisture,vigor)
               VALUES(?,1,?,?,?, ?, 'ready_to_harden',92,65,80)""",
            (tray_id,species,now.isoformat(),now.isoformat(),
             24*(40 if species=="marigold" else SPECIES[species]["germination_days"]+12))
        ).lastrowid

    fake_day = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(server, "now_utc", lambda: fake_day)
    for day in range(7):
        fake_day = datetime(2026, 6, 1, 12, tzinfo=timezone.utc) + timedelta(days=day)
        result = server.harden_seedling(seedling_id, 2)
        assert result["ok"]
        if day < 6:
            assert result["transplant_ready"] is False
    assert result["transplant_ready"] is True
    assert result["hardening_sessions"] == 7
    assert result["hardening_hours"] == 14

    planted = server.transplant_seedling(seedling_id, pot)
    assert planted["ok"]
    with db.connect() as conn:
        seedling = conn.execute("SELECT status,transplanted_plant_id FROM seedlings WHERE id=?",
                                (seedling_id,)).fetchone()
        plant = conn.execute("SELECT species_id,age_hours,seedling_age_hours,seeded_at,stage,height_cm,canopy_cm FROM plants WHERE id=?",
                             (planted["plant_id"],)).fetchone()
    assert seedling["status"] == "transplanted"
    assert seedling["transplanted_plant_id"] == planted["plant_id"]
    assert plant["species_id"] == species
    cap=SPECIES[species]["days_to_maturity"]*.75*24-1
    assert plant["age_hours"]==min(cap,plant["seedling_age_hours"])>0
    assert (plant["age_hours"]==cap)==(species=="marigold")
    assert plant["seedling_age_hours"] >= 24 * 10
    assert plant["seeded_at"] == now.isoformat()
    assert plant["stage"] in {"seedling","vegetative"}
    assert plant["height_cm"]>0 and plant["canopy_cm"]>0


def test_seedling_tray_cleaning_archives_history_and_reuses_cells(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    _give("seedling_tray", 1)
    _give("soil_seedling", 2.5)
    _give("seed_marigold", 1)
    tray = server.create_seedling_tray()["tray_id"]
    assert server.fill_seedling_tray(tray, 1.5)["ok"]
    seedling = server.sow_seedling(tray, "marigold", 1)
    assert seedling["ok"]
    assert server.discard_seedling(seedling["seedling_id"])["ok"]
    cleaned = server.clean_seedling_tray(tray)
    assert cleaned["ok"] and cleaned["archived_seedlings"] == 1
    assert server.fill_seedling_tray(tray, 1.0)["ok"]
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM seedling_history WHERE tray_id=?",
                            (tray,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM seedlings WHERE tray_id=?",
                            (tray,)).fetchone()[0] == 0



def test_active_seedlings_advance_during_garden_offline_simulation(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    with db.connect() as conn:
        tray = conn.execute(
            "INSERT INTO seedling_trays(cell_count,substrate_l,created_at) VALUES(72,1.5,?)",
            (now.isoformat(),)
        ).lastrowid
        seedling = conn.execute(
            """INSERT INTO seedlings(tray_id,cell_index,species_id,sown_at,last_simulated_at,
               age_hours,stage,health,moisture,vigor)
               VALUES(?,1,'marigold',?,?,48,'germinating',100,65,60)""",
            (tray,(now-timedelta(days=1)).isoformat(),(now-timedelta(days=1)).isoformat())
        ).lastrowid
    from flower_garden.engine import simulate_all
    simulate_all()
    with db.connect() as conn:
        row = conn.execute("SELECT age_hours,last_simulated_at FROM seedlings WHERE id=?",
                           (seedling,)).fetchone()
    assert row["age_hours"] > 48
    assert datetime.fromisoformat(row["last_simulated_at"]) >= now
