"""High-grade mother-plant propagation rules for Flower Garden V1."""
from datetime import datetime, timedelta
from .engine import now_utc
from .catalog import SPECIES
from .lifecycle import lifecycle_profile

MIN_MOTHER_SCORE = 92.0
METHODS={"cutting","bulb","corm","tuber"}
UNLOCKED_STAGES={"bud","flowering","post_flowering","senescence"}

def mother_plant_score(plant):
    """Care-and-condition score used for propagation eligibility (0-100)."""
    health = float(plant["health"])
    water = float(plant["water"])
    nutrients = float(plant["nutrients"])
    stress = float(plant["stress_hours"])
    # Water/nutrient scores reward a healthy, balanced range rather than simply maximum values.
    water_score = max(0.0, 100.0 - abs(water - 65.0) * 1.35)
    nutrient_score = max(0.0, 100.0 - abs(nutrients - 65.0) * 1.35)
    care_score = max(0.0, 100.0 - stress * 0.12)
    score = health * 0.55 + water_score * 0.17 + nutrient_score * 0.17 + care_score * 0.11
    return round(max(0.0, min(100.0, score)), 2)

def cooldown_days(species_id):
    method=SPECIES[species_id]["propagation"]
    if method not in METHODS:
        return 0
    profile=lifecycle_profile(species_id)
    gap="rebloom_interval_days" if method=="cutting" else "dormancy_days"
    return 2*(profile["flowering_days"]+profile[gap])


def cooldown_remaining(last_propagated_at, species_id, now=None):
    if not last_propagated_at:
        return 0
    now = now or now_utc()
    last = datetime.fromisoformat(last_propagated_at)
    from math import ceil
    return max(0,ceil((last+timedelta(days=cooldown_days(species_id))-now).total_seconds()))


def status(conn,plant,now):
    from . import breeding,discovery
    key=plant["species_id"]
    method=SPECIES[key]["propagation"]
    sterile=breeding.sterile(conn,plant["id"])
    unlocked=bool(plant["propagation_unlocked"] or plant["stage"] in UNLOCKED_STAGES or
                  discovery.has_bloom(conn,plant["id"]))
    score=mother_plant_score(plant)
    remaining=cooldown_remaining(plant["last_propagated_at"],key,now)
    reasons=[]
    if not plant["alive"] or plant["uprooted"]:
        reasons.append("母株已死亡或拔除")
    if sterile:
        reasons.append("杂交 F1 不可育，不能无性繁殖")
    elif method not in METHODS:
        reasons.append("该品种不支持无性繁殖")
    else:
        if not unlocked:
            reasons.append("母株尚未首次进入花苞期")
        if plant["stage"]=="dormancy" or plant["season_state"]=="dormant":
            reasons.append("母株正在休眠")
        if score<MIN_MOTHER_SCORE:
            reasons.append(f"母株评分不足{MIN_MOTHER_SCORE:g}分")
        if remaining:
            reasons.append("母株仍在繁殖冷却期")
    return dict(ok=True,plant_id=plant["id"],species=SPECIES[key]["name"],propagation_method=method,
                mother_score=score,required_score=MIN_MOTHER_SCORE,sterile=sterile,unlocked=unlocked,
                eligible=not reasons,unmet_conditions=reasons,cooldown_days=cooldown_days(key),
                cooldown_remaining_seconds=remaining,propagation_count=plant["propagation_count"])
