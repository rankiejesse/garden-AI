"""High-grade mother-plant propagation rules for Flower Garden V1."""
from datetime import datetime, timedelta
from .engine import now_utc

PROPAGATION_COOLDOWN_DAYS = 90
MIN_MOTHER_SCORE = 95.0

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
    score = health * 0.50 + water_score * 0.18 + nutrient_score * 0.18 + care_score * 0.14
    return round(max(0.0, min(100.0, score)), 2)

def cooldown_remaining(last_propagated_at, now=None):
    if not last_propagated_at:
        return 0
    now = now or now_utc()
    last = datetime.fromisoformat(last_propagated_at)
    remaining = PROPAGATION_COOLDOWN_DAYS - (now - last).total_seconds() / 86400
    return max(0, int(remaining * 24 * 60 * 60))
