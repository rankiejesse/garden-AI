"""Species-specific lifecycle helpers for the V1 simulation.

These rules intentionally model broad garden-care patterns. They are gameplay
approximations and must not be used as real horticultural advice.
"""
from .catalog import SPECIES

def lifecycle_profile(species_id):
    sp = SPECIES[species_id]
    growth = sp["growth_type"]
    if growth in ("annual",):
        return {"kind":"annual", "flowering_days":sp.get("flowering_days", 18),
                "rebloom_interval_days":0, "dormancy_days":0, "senescence_days":10}
    if growth in ("bulb_perennial","corm_perennial","tuber_perennial"):
        return {"kind":"geophyte", "flowering_days":sp.get("flowering_days", 14),
                "rebloom_interval_days":0, "dormancy_days":sp.get("dormancy_days", 75),
                "senescence_days":0}
    return {"kind":"perennial", "flowering_days":sp.get("flowering_days", 24),
            "rebloom_interval_days":sp.get("rebloom_interval_days", 45),
            "dormancy_days":sp.get("dormancy_days", 0), "senescence_days":0}

def phase_for_age(species_id, age_days):
    sp = SPECIES[species_id]
    profile = lifecycle_profile(species_id)
    maturity = float(sp["days_to_maturity"])
    if age_days < min(2.0, maturity * .10):
        return "germination"
    if age_days < maturity * .25:
        return "seedling"
    if age_days < maturity * .75:
        return "vegetative"
    if age_days < maturity:
        return "bud"
    elapsed = age_days - maturity
    if profile["kind"] == "annual":
        bloom = profile["flowering_days"]
        if elapsed < bloom:
            return "flowering"
        if elapsed < bloom + profile["senescence_days"]:
            return "senescence"
        return "dead"
    if profile["kind"] == "geophyte":
        bloom = profile["flowering_days"]
        cycle = bloom + profile["dormancy_days"]
        position = elapsed % cycle
        if position < bloom:
            return "flowering"
        if position < bloom + 12:
            return "post_flowering"
        return "dormancy"
    # Perennials repeat flowering cycles after a vegetative recovery interval.
    bloom = profile["flowering_days"]
    cycle = bloom + profile["rebloom_interval_days"]
    position = elapsed % cycle
    if position < bloom:
        return "flowering"
    return "vegetative"
