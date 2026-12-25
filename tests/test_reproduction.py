from datetime import timedelta
from flower_garden.reproduction import mother_plant_score, cooldown_remaining, MIN_MOTHER_SCORE, PROPAGATION_COOLDOWN_DAYS
from flower_garden.engine import now_utc

def test_propagation_requires_95_quality():
    ideal = {"health":100,"water":65,"nutrients":65,"stress_hours":0}
    assert mother_plant_score(ideal) == 100
    damaged = {"health":90,"water":65,"nutrients":65,"stress_hours":0}
    assert mother_plant_score(damaged) < MIN_MOTHER_SCORE

def test_propagation_cooldown_is_90_days():
    now = now_utc()
    assert PROPAGATION_COOLDOWN_DAYS == 90
    assert cooldown_remaining((now-timedelta(days=10)).isoformat(), now=now) > 0
    assert cooldown_remaining((now-timedelta(days=91)).isoformat(), now=now) == 0
