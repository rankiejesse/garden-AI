import sqlite3
from datetime import datetime, timedelta, timezone

from flower_garden import db, server
from flower_garden.soil import SOIL_PROFILES, soil_condition, soil_suitability, blend_soil_batch


def test_species_soil_suitability_distinguishes_acid_loving_hydrangea():
    acid=SOIL_PROFILES["soil_acid"]
    alkaline={**acid,"ph":7.8}
    assert soil_suitability(acid,"hydrangea") > soil_suitability(alkaline,"hydrangea")
    assert soil_condition(acid) > 0


def test_blending_substrates_is_volume_weighted_and_does_not_mutate_catalog():
    conn=sqlite3.connect(":memory:")
    conn.row_factory=sqlite3.Row
    conn.executescript("""
        CREATE TABLE soil_batches(
            id INTEGER PRIMARY KEY, name TEXT, volume_l REAL, ph REAL,
            organic_matter REAL, drainage REAL, aeration REAL, nitrogen REAL,
            phosphorus REAL, potassium REAL, salinity REAL, disease_load REAL, iron REAL DEFAULT 0,
            created_at TEXT);
    """)
    pot={"soil_l":1.0,"soil_batch_id":None}
    first=blend_soil_batch(conn,pot,"soil_basic",1)
    pot={"soil_l":1.0,"soil_batch_id":first}
    batch=conn.execute("SELECT * FROM soil_batches WHERE id=?",(first,)).fetchone()
    ph_before=float(batch["ph"])
    second=blend_soil_batch(conn,pot,"soil_acid",1)
    mixed=conn.execute("SELECT * FROM soil_batches WHERE id=?",(second,)).fetchone()
    assert mixed["volume_l"] == 2
    assert mixed["ph"] == (6.5+5.4)/2
    assert SOIL_PROFILES["soil_acid"]["ph"] == 5.4
    assert ph_before == 6.5


def _new_garden(tmp_path, monkeypatch, name="soil.sqlite3"):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/name)
    db.init_db()
    pot=server.create_pot("pot_small",0,0)
    assert pot["ok"]
    return pot["pot_id"]


def test_fill_pot_supports_acid_substrate_and_mixing(tmp_path,monkeypatch):
    pot_id=_new_garden(tmp_path,monkeypatch)
    assert server.buy_item("soil_acid",1)["ok"]
    assert server.fill_pot(pot_id,1,"soil_basic")["ok"]
    assert server.fill_pot(pot_id,1,"soil_acid")["ok"]
    status=server.get_soil_status(pot_id)
    assert status["soil_volume_l"] == 2
    assert status["soil_batch"]["ph"] == (6.5+5.4)/2
    assert "酸性植物基质" in status["soil_batch"]["name"]


def test_fertilizer_changes_soil_npk_and_flush_reduces_salt(tmp_path,monkeypatch):
    pot_id=_new_garden(tmp_path,monkeypatch,"fertilizer.sqlite3")
    assert server.fill_pot(pot_id,2)["ok"]
    planted=server.plant_seed("marigold",pot_id)
    assert planted["ok"]
    assert server.buy_item("nutrient_bloom",1)["ok"]
    before=server.get_soil_status(pot_id)["soil_batch"]
    applied=server.apply_nutrient(planted["plant_id"],50,"nutrient_bloom")
    assert applied["ok"] and applied["soil_npk_updated"]
    after=server.get_soil_status(pot_id)["soil_batch"]
    assert after["phosphorus"] > before["phosphorus"]
    assert after["potassium"] > before["potassium"]
    assert after["salinity"] > before["salinity"]
    flushed=server.flush_soil(pot_id,2)
    assert flushed["ok"] and flushed["salinity_reduced"] > 0
    final=server.get_soil_status(pot_id)["soil_batch"]
    assert final["salinity"] < after["salinity"]
    assert final["nitrogen"] < after["nitrogen"]


def test_soil_replacement_requires_empty_pot_and_records_loss(tmp_path,monkeypatch):
    pot_id=_new_garden(tmp_path,monkeypatch,"replace.sqlite3")
    assert server.fill_pot(pot_id,2)["ok"]
    plant=server.plant_seed("marigold",pot_id)
    assert plant["ok"]
    assert server.replace_soil(pot_id)["ok"] is False
    with db.connect() as conn:
        conn.execute("UPDATE plants SET alive=0,stage='dead' WHERE id=?",(plant["plant_id"],))
    assert server.uproot_plant(plant["plant_id"])["ok"]
    result=server.replace_soil(pot_id)
    assert result["ok"] and result["discarded_soil_l"] > 0
    status=server.get_soil_status(pot_id)
    assert status["soil_volume_l"] == 0
    assert status["soil_batch"] is None
    assert any(x["event_type"]=="soil_replaced" for x in status["history"])


def test_plant_growth_depletes_soil_npk_over_elapsed_days(tmp_path,monkeypatch):
    pot_id=_new_garden(tmp_path,monkeypatch,"depletion.sqlite3")
    assert server.fill_pot(pot_id,2)["ok"]
    planted=server.plant_seed("marigold",pot_id)
    assert planted["ok"]
    with db.connect() as conn:
        batch_id=conn.execute("SELECT soil_batch_id FROM pots WHERE id=?",(pot_id,)).fetchone()["soil_batch_id"]
        before=dict(conn.execute("SELECT * FROM soil_batches WHERE id=?",(batch_id,)).fetchone())
        old=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
        conn.execute("UPDATE plants SET last_simulated_at=?,water=100,nutrients=100 WHERE id=?",
                     (old,planted["plant_id"]))
    server.inspect_plant(planted["plant_id"])
    with db.connect() as conn:
        after=dict(conn.execute("SELECT * FROM soil_batches WHERE id=?",(batch_id,)).fetchone())
    assert after["nitrogen"] < before["nitrogen"]
    assert after["phosphorus"] < before["phosphorus"]
    assert after["potassium"] < before["potassium"]
    assert after["organic_matter"] < before["organic_matter"]
