from flower_garden.lifecycle import phase_for_age, lifecycle_profile
from flower_garden.catalog import SPECIES

def test_annual_has_compressed_finite_lifecycle():
    assert SPECIES["marigold"]["days_to_maturity"] == 10
    assert phase_for_age("marigold", 11) == "flowering"
    assert phase_for_age("marigold", 19) == "senescence"
    assert phase_for_age("marigold", 30) == "dead"

def test_perennial_reblooms_on_shorter_cycle():
    assert SPECIES["rose"]["days_to_maturity"] == 38
    assert phase_for_age("rose", 39) == "flowering"
    assert phase_for_age("rose", 45) == "vegetative"
    assert phase_for_age("rose", 59) == "flowering"

def test_bulb_has_shorter_flowering_and_dormancy():
    assert SPECIES["tulip"]["days_to_maturity"] == 32
    assert phase_for_age("tulip", 33) == "flowering"
    assert phase_for_age("tulip", 39) == "post_flowering"
    assert phase_for_age("tulip", 45) == "dormancy"

def test_lifecycle_profile_is_species_class_specific():
    assert lifecycle_profile("rose")["kind"] == "perennial"
    assert lifecycle_profile("tulip")["kind"] == "geophyte"
    assert lifecycle_profile("marigold")["kind"] == "annual"

def test_reference_maturity_is_preserved_for_balance_comparison():
    assert SPECIES["marigold"]["reference_days_to_maturity"] == 35
    assert SPECIES["rose"]["reference_days_to_maturity"] == 120


def test_final_bloom_respects_natural_lifespan_and_held_flowers():
    from flower_garden.lifecycle import is_final_bloom

    def blooming(species_id, days, held_days=0, **changes):
        return dict({"species_id":species_id,"age_hours":days*24,"held_hours":held_days*24,
                     "alive":1,"uprooted":0,"stage":"flowering","flower_count":1},**changes)

    assert is_final_bloom(blooming("marigold",10))
    assert not is_final_bloom(blooming("marigold",10,flower_count=0))
    assert not is_final_bloom(blooming("tulip",92))
    assert is_final_bloom(blooming("tulip",122))
    assert not is_final_bloom(blooming("rose",518))
    assert is_final_bloom(blooming("rose",520,held_days=2))
    assert not is_final_bloom(blooming("rose",520,held_days=2,stage="dormancy"))


def test_shop_lifecycle_filters_preserve_plant_values():
    from flower_garden import server
    annual=server.get_shop_catalog("annual")
    perennial=server.get_shop_catalog("perennial")
    assert all(row["lifecycle"]["type"]=="annual" for row in annual)
    assert all(row["lifecycle"]["type"]=="perennial" for row in perennial)
    rose=next(row["lifecycle"] for row in perennial if row["species_id"]=="rose")
    assert rose["lifespan_game_days"]==540 and rose["rebloom_gap_game_days"]==14
    for row in annual:
        assert phase_for_age(row["species_id"],row["lifecycle"]["lifespan_game_days"])=="dead"


def test_shop_timelines_follow_game_stages_and_match_species_catalogs():
    from flower_garden import server
    from flower_garden.fungi_catalog import FUNGI

    products = {row["item_id"]: row for row in server.shop_catalog()}
    for row in server.get_species_catalog():
        species_id = row["species_id"]
        preview = row["growth_preview"]
        assert preview == products[f"seed_{species_id}"]["growth_preview"]
        hour = 0
        for stage in preview["stages"]:
            assert phase_for_age(species_id, hour/24) == stage["stage"]
            hour += stage["game_hours"]
            assert phase_for_age(species_id, (hour-1)/24) == stage["stage"]
        assert hour == preview["total_game_hours"]
        assert phase_for_age(species_id, hour/24) == "flowering"
    for species_id, spec in FUNGI.items():
        preview = products[f"fungus_bag_{species_id}"]["growth_preview"]
        assert preview["total_game_hours"] == sum(spec.hours)
        assert [stage["game_hours"] for stage in preview["stages"]] == list(spec.hours)
        assert preview["harvest_window_game_hours"] == spec.window
    assert "growth_preview" not in products["pot_small"]
