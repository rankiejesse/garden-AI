from datetime import datetime, timedelta, timezone
import sqlite3

from flower_garden.environment import environment_at, suitability_factors
from flower_garden.soil import family_for, rotation_advice, soil_condition
from flower_garden.engine import simulate_plant
from flower_garden.catalog import SPECIES

def test_environment_is_repeatable_and_seasonal():
    instant = datetime(2026, 6, 21, 12, tzinfo=timezone.utc)
    assert environment_at(instant) == environment_at(instant)
    assert 0 <= environment_at(instant)["light"] <= 1

def test_species_environment_factors_are_bounded():
    factors = suitability_factors(SPECIES["lavender"],
        {"temperature":22,"light":0.8}, water=65, nutrients=65)
    assert all(0 <= value <= 1 for value in factors.values())

def test_rotation_flags_same_botanical_family():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE soil_history(
        id INTEGER PRIMARY KEY, pot_id INTEGER, crop_family TEXT,
        event_type TEXT, created_at TEXT)""")
    conn.execute("INSERT INTO soil_history(pot_id,crop_family,event_type,created_at) VALUES(1,?,'crop_planted','2026-01-01')",
                 (family_for("marigold"),))
    advice = rotation_advice(conn,1,"zinnia")
    assert advice["recommended"] is False
    assert advice["risk"] == "high"

def test_soil_condition_responds_to_salinity_and_disease():
    good={"ph":6.2,"drainage":70,"aeration":70,"organic_matter":50,"salinity":0,"disease_load":0}
    poor={**good,"salinity":90,"disease_load":90}
    assert soil_condition(good) > soil_condition(poor)

class RecordingConnection:
    def __init__(self):
        self.calls=[]
    def execute(self, sql, params):
        self.calls.append((sql,params))

def test_offline_simulation_does_not_drop_time_after_30_days():
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    end=start+timedelta(days=45)
    plant={
        "last_simulated_at":start.isoformat(),"alive":1,"species_id":"rose",
        "health":100,"water":65,"nutrients":65,"stress_hours":0,
        "severe_stress_hours":0,"age_hours":24*20,"flower_count":0,
        "stage":"vegetative","id":1,"root_health":100,"height_cm":10,
        "canopy_cm":8,"branch_count":2,"leaf_count":8
    }
    conn=RecordingConnection()
    simulate_plant(conn,plant,now=end,weather={"temperature":22,"light":1.0,"rain_to_pot":0.6})
    sql,params=conn.calls[-1]
    assert params[0] == end.isoformat()
    assert params[1] == 24*65


def test_combined_suitability_is_weighted_not_multiplicative():
    factors = suitability_factors(SPECIES["mini_rose"],
        {"temperature":24,"light":0.65}, water=50, nutrients=50)
    expected=(factors["temperature"]*.35 + factors["light"]*.25 +
              factors["water"]*.20 + factors["nutrients"]*.20)
    assert factors["combined"] == round(expected,4)
    assert factors["combined"] > factors["temperature"]*factors["light"]*factors["water"]*factors["nutrients"]
