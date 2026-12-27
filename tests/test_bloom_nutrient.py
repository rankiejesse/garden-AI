from datetime import datetime, timedelta, timezone
import math

from flower_garden import db, engine, server
from flower_garden.catalog import SPECIES
from flower_garden.lifecycle import LIFESPANS


START = datetime(2026, 6, 1, tzinfo=timezone.utc)
WEATHER = {"temperature":22,"humidity":50,"light":.8,"rain_to_pot":0}


def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"bloom.sqlite3")
    db.init_db()
    monkeypatch.setattr(server,"now_utc",lambda: START)
    monkeypatch.setattr(engine,"now_utc",lambda: START)
    monkeypatch.setattr(engine,"suitability_factors",lambda *args: {
        "temperature":1.0,"light":1.0,"water":1.0,"nutrients":1.0,"combined":1.0
    })
    monkeypatch.setattr(engine,"advance_plant_health",
                        lambda conn, plant_id, age, weather, water, soil, ventilation, health: health)


def plant(species, age, start=START, stage="bud", x=0):
    with db.connect() as conn:
        pot_id=conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm)
            VALUES('pot_small',2,0,100,225,?)""",(x,)).lastrowid
    assert server.fill_pot(pot_id,2)["ok"]
    with db.connect() as conn:
        plant_id=conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
            age_hours,stage,health,water,nutrients) VALUES(?,?,?,?,?,?,100,65,60)""",
            (species,pot_id,start.isoformat(),start.isoformat(),age,stage)).lastrowid
    return plant_id


def simulate(plant_id, now):
    with db.connect() as conn:
        p=conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        engine.simulate_plant(conn,p,now=now,weather=WEATHER)
        return dict(conn.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone())


def soil(plant_id):
    with db.connect() as conn:
        return dict(conn.execute("""SELECT s.* FROM soil_batches s JOIN pots p ON p.soil_batch_id=s.id
            JOIN plants pl ON pl.pot_id=p.id WHERE pl.id=?""",(plant_id,)).fetchone())


def test_bloom_nutrient_duration_cap_and_earlier_flowering(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    age=SPECIES["marigold"]["days_to_maturity"]*24-48
    control=plant("marigold",age)
    boosted=plant("marigold",age,x=100)
    normal=server.apply_nutrient(control,100,"nutrient_balanced")
    assert normal["ok"] and normal["bloom_boost"]["remaining_game_hours"]==0
    assert normal["plant_nutrients"]==72
    assert server.buy_item("nutrient_bloom",2)["ok"]
    assert server.apply_nutrient(boosted,50,"nutrient_bloom")["bloom_boost"]["remaining_game_hours"]==36
    assert server.apply_nutrient(boosted,50,"nutrient_bloom")["bloom_boost"]["remaining_game_hours"]==72
    assert server.apply_nutrient(boosted,50,"nutrient_bloom")["bloom_boost"]["remaining_game_hours"]==72
    assert server.inspect_plant(boosted)["bloom_boost"]["rate_when_eligible"]==1.5
    assert soil(boosted)["phosphorus"] > soil(control)["phosphorus"]
    a=simulate(control,START+timedelta(hours=32))
    b=simulate(boosted,START+timedelta(hours=32))
    assert a["stage"]=="bud"
    assert b["stage"]=="flowering" and b["flower_count"]>0
    assert b["age_hours"]==a["age_hours"]
    assert b["bloom_bonus_hours"]==16
    assert b["bloom_boost_hours"]==40
    # Existing flowers do not use the reproductive bonus, and expiry survives offline catch-up.
    b=simulate(boosted,START+timedelta(hours=73))
    assert b["bloom_boost_hours"]==0
    assert b["bloom_bonus_hours"]==16


def test_winter_dormancy_reduces_soil_consumption_and_blocks_bloom_boost(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    winter=datetime(2026,12,1,tzinfo=timezone.utc)
    a=plant("rose",24*12,START,"vegetative")
    b=plant("rose",24*12,winter,"vegetative",100)
    with db.connect() as conn:
        conn.execute("UPDATE plants SET bloom_boost_hours=72 WHERE id=?",(b,))
    before_a,before_b=soil(a),soil(b)
    simulate(a,START+timedelta(days=1))
    dormant=simulate(b,winter+timedelta(days=1))
    after_a,after_b=soil(a),soil(b)
    assert dormant["stage"]=="dormancy"
    assert dormant["bloom_bonus_hours"]==0
    assert dormant["bloom_boost_hours"]==48
    for element in ("nitrogen","phosphorus","potassium","organic_matter"):
        active_loss=before_a[element]-after_a[element]
        dormant_loss=before_b[element]-after_b[element]
        assert active_loss>0
        assert math.isclose(dormant_loss,active_loss*.25,abs_tol=1e-8)


def test_accelerated_reproductive_clock_does_not_shorten_perennial_lifespan(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    limit=LIFESPANS["rose"]*24
    p=plant("rose",limit-24,stage="vegetative")
    with db.connect() as conn:
        conn.execute("UPDATE plants SET bloom_bonus_hours=72 WHERE id=?",(p,))
    after=simulate(p,START+timedelta(hours=1))
    assert after["alive"] and after["stage"]!="dead"
    after=simulate(p,START+timedelta(hours=24))
    assert not after["alive"]
