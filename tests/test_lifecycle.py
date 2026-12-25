from flower_garden.lifecycle import phase_for_age, lifecycle_profile

def test_annual_has_finite_lifecycle():
    assert phase_for_age("marigold", 36) == "flowering"
    assert phase_for_age("marigold", 60) == "senescence"
    assert phase_for_age("marigold", 100) == "dead"

def test_perennial_reblooms():
    assert phase_for_age("rose", 121) == "flowering"
    assert phase_for_age("rose", 150) == "vegetative"
    assert phase_for_age("rose", 190) == "flowering"

def test_bulb_has_post_flowering_and_dormancy():
    assert phase_for_age("tulip", 101) == "flowering"
    assert phase_for_age("tulip", 120) == "post_flowering"
    assert phase_for_age("tulip", 140) == "dormancy"

def test_lifecycle_profile_is_species_class_specific():
    assert lifecycle_profile("rose")["kind"] == "perennial"
    assert lifecycle_profile("tulip")["kind"] == "geophyte"
    assert lifecycle_profile("marigold")["kind"] == "annual"
