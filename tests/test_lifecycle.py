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
