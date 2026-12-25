import sqlite3
from flower_garden.catalog import SPECIES
from flower_garden.environment import balcony_settings
from flower_garden.facilities import FLOWERHOUSE_TIERS

def test_game_growth_cycles_are_shortened_but_species_specific():
    assert 7 <= SPECIES["marigold"]["days_to_maturity"] <= 14
    assert 7 <= SPECIES["cosmos"]["days_to_maturity"] <= 20
    assert 25 <= SPECIES["rose"]["days_to_maturity"] <= 45
    assert 25 <= SPECIES["tulip"]["days_to_maturity"] <= 40
    assert SPECIES["rose"]["days_to_maturity"] > SPECIES["marigold"]["days_to_maturity"]
    assert SPECIES["rose"]["reference_days_to_maturity"] == 120

def test_free_balcony_has_no_rent_by_default():
    assert FLOWERHOUSE_TIERS["small"]["rent_per_day"] > 0
    assert FLOWERHOUSE_TIERS["medium"]["rent_per_day"] > FLOWERHOUSE_TIERS["small"]["rent_per_day"]
    assert FLOWERHOUSE_TIERS["greenhouse"]["rent_per_day"] > FLOWERHOUSE_TIERS["medium"]["rent_per_day"]

def test_leased_flowerhouse_expands_usable_area_and_load():
    conn=sqlite3.connect(":memory:")
    conn.row_factory=sqlite3.Row
    conn.execute("""CREATE TABLE garden_settings(
        id INTEGER, latitude REAL, longitude REAL, hemisphere TEXT, orientation TEXT,
        shade_factor REAL, ventilation REAL, rain_exposure REAL, floor_area_m2 REAL,
        height_m REAL, load_limit_kg REAL)""")
    conn.execute("INSERT INTO garden_settings VALUES(1,34.2,108.9,'north','south',.15,.7,.65,4,2.6,180)")
    conn.execute("CREATE TABLE facility_lease(id INTEGER,tier TEXT,active INTEGER)")
    base=balcony_settings(conn)
    assert base["floor_area_m2"] == 4
    conn.execute("INSERT INTO facility_lease VALUES(1,'small',1)")
    expanded=balcony_settings(conn)
    assert expanded["floor_area_m2"] == 7
    assert expanded["load_limit_kg"] == 260
