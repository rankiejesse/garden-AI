"""Species-specific lifecycle helpers for the V1 simulation.

These rules intentionally model broad garden-care patterns. They are gameplay
approximations and must not be used as real horticultural advice.
"""
from math import ceil

from .catalog import SPECIES

FINAL_BLOOM_LABEL = "最后一次开花"
FINAL_BLOOM_HARVESTED = "最后一轮花已采完，不会再开花"

# Total real-time days from planting, including recovery and time holding blooms.
LIFESPANS = {
    "daisy":180, "geranium":240, "begonia":210, "african_daisy":180,
    "chrysanthemum":240, "lavender":360, "rose":540, "mini_rose":420,
    "hydrangea":480, "jasmine":540, "gardenia":600, "tulip":150,
    "hyacinth":180, "narcissus":240, "freesia":180, "cyclamen":300,
}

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


def shop_lifecycle(species_id):
    profile=lifecycle_profile(species_id)
    seasonal=seasonal_profile(species_id)
    annual=profile["kind"]=="annual"
    maturity=SPECIES[species_id]["days_to_maturity"]
    return {
        "type":"annual" if annual else "perennial",
        "label":"一年生" if annual else "多年生",
        "lifespan_game_days":maturity+profile["flowering_days"]+profile["senescence_days"] if annual else LIFESPANS.get(species_id),
        "growth_game_days":maturity,
        "flowering_game_days":profile["flowering_days"],
        "rebloom_gap_game_days":None if annual else profile["dormancy_days"] if seasonal["geophyte"] else profile["rebloom_interval_days"],
        "dormancy":("花后休眠" if seasonal["geophyte"] else "冬季落叶休眠" if seasonal["deciduous"] else "无固定休眠期"),
        "held_flowers_pause_cycle":not annual,
    }

def pre_bloom_stages(maturity):
    return (
        ("germination", "萌芽期", min(2.0, maturity * .10)),
        ("seedling", "幼苗期", maturity * .25),
        ("vegetative", "生长期", maturity * .75),
        ("bud", "花苞期", maturity),
    )


def growth_preview(species_id):
    maturity = SPECIES[species_id]["days_to_maturity"]
    stages = []
    start = 0
    for stage, label, end in pre_bloom_stages(maturity):
        hour = ceil(end * 24)
        stages.append(dict(stage=stage, label=label, game_hours=hour-start))
        start = hour
    return dict(milestone="首次开花", total_game_hours=start, stages=stages,
                assumptions="按零生长年龄计算，假设植株存活且不经历冬季休眠。育苗盘移栽继承有效生长年龄，最多到生长期末。")


def transplant_age(species_id, seedling_hours):
    maturity = SPECIES[species_id]["days_to_maturity"]
    vegetative_end = next(end for stage, _, end in pre_bloom_stages(maturity) if stage == "vegetative")
    return max(0.0, min(float(seedling_hours), vegetative_end * 24 - 1))


def _is_final_flowering_cycle(plant):
    if not plant["alive"] or plant["uprooted"] or plant["stage"]!="flowering":
        return False
    species_id=plant["species_id"]
    profile=lifecycle_profile(species_id)
    if profile["kind"]=="annual":
        return True
    lifespan=LIFESPANS.get(species_id)
    if lifespan is None:
        return False
    held=plant["held_hours"]
    elapsed=plant["age_hours"]-held-SPECIES[species_id]["days_to_maturity"]*24
    if elapsed<0:
        return False
    gap=profile["dormancy_days"] if profile["kind"]=="geophyte" else profile["rebloom_interval_days"]
    cycle=(profile["flowering_days"]+gap)*24
    next_possible_age=plant["age_hours"]+(cycle-elapsed%cycle)
    return next_possible_age>=lifespan*24


def is_final_bloom(plant):
    return bool(plant["flower_count"]) and _is_final_flowering_cycle(plant)


def final_bloom_note(plant, conn=None):
    if plant["uprooted"]:
        return None
    if "final_bloom_harvested" in plant.keys() and plant["final_bloom_harvested"]:
        return FINAL_BLOOM_HARVESTED
    if is_final_bloom(plant):
        return FINAL_BLOOM_LABEL
    # Older saves can still be in their last flowering stage after the flowers were picked.
    if conn is not None and not plant["flower_count"] and _is_final_flowering_cycle(plant):
        started=plant["bloom_started_at"] if "bloom_started_at" in plant.keys() else None
        if conn.execute("SELECT 1 FROM flowers WHERE plant_id=? AND harvested_at>=? LIMIT 1",
                        (plant["id"],started or plant["planted_at"])).fetchone():
            return FINAL_BLOOM_HARVESTED
    if plant["stage"]=="senescence" and SPECIES[plant["species_id"]]["growth_type"]=="annual":
        return "最后一轮花期已结束，不会再开花"
    return None


def phase_for_age(species_id, age_days, respect_lifespan=True):
    sp = SPECIES[species_id]
    if respect_lifespan and species_id in LIFESPANS and age_days >= LIFESPANS[species_id]:
        return "dead"
    profile = lifecycle_profile(species_id)
    maturity = float(sp["days_to_maturity"])
    if age_days < maturity:
        for stage, _, boundary in pre_bloom_stages(maturity):
            if age_days < boundary:
                return stage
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
        if position < bloom + 6:
            return "post_flowering"
        return "dormancy"
    # Perennials repeat flowering cycles after a vegetative recovery interval.
    bloom = profile["flowering_days"]
    cycle = bloom + profile["rebloom_interval_days"]
    position = elapsed % cycle
    if position < bloom:
        return "flowering"
    return "vegetative"


# Seasonal rules are balcony-game abstractions. Month boundaries use local garden time.
DECIDUOUS_PERENNIALS = {"daisy", "chrysanthemum", "rose", "mini_rose", "hydrangea"}

# Approximate cold tolerance (°C) used only to scale winter injury in the simulation.
COLD_TOLERANCE_C = {
    "daisy": -8, "chrysanthemum": -6, "rose": -10, "mini_rose": -8,
    "hydrangea": -8, "lavender": -12, "tulip": -15, "hyacinth": -12,
    "narcissus": -10, "freesia": 2, "cyclamen": 0,
    "geranium": 2, "begonia": 5, "african_daisy": 0,
    "jasmine": 3, "gardenia": 2,
}

def garden_season(when, hemisphere="north"):
    """Return a calendar season in the garden's local date."""
    month = when.month
    if hemisphere == "south":
        month = ((month + 5) % 12) + 1
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "winter"

def seasonal_profile(species_id):
    growth = SPECIES[species_id]["growth_type"]
    return {
        "deciduous": species_id in DECIDUOUS_PERENNIALS,
        "perennial": growth != "annual",
        "geophyte": growth in ("bulb_perennial", "corm_perennial", "tuber_perennial"),
        "cold_tolerance_c": COLD_TOLERANCE_C.get(species_id, -3.0),
    }

