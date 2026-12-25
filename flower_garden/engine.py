from datetime import datetime, timezone, timedelta
from .catalog import SPECIES
from .lifecycle import phase_for_age

def now_utc():
    return datetime.now(timezone.utc)

def parse_dt(value):
    return datetime.fromisoformat(value)

def clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))

def temperature_factor(temp, low, high):
    if low <= temp <= high:
        return 1.0
    distance = low - temp if temp < low else temp - high
    return clamp(1.0 - distance / 18.0, 0.0, 1.0)

def simulate_plant(conn, plant, now=None, weather=None):
    """Hourly simplified simulation with gradual stress and species-specific lifecycle phases."""
    now = now or now_utc()
    weather = weather or {"temperature": 22.0, "light": 0.72, "rain": 0.0}
    last = parse_dt(plant["last_simulated_at"])
    hours = max(0, min(24 * 30, int((now-last).total_seconds() // 3600)))
    if hours == 0 or not plant["alive"]:
        return
    sp = SPECIES[plant["species_id"]]
    health, water, nutrients = float(plant["health"]), float(plant["water"]), float(plant["nutrients"])
    stress, severe, age = float(plant["stress_hours"]), float(plant["severe_stress_hours"]), float(plant["age_hours"])
    flower_count = int(plant["flower_count"])
    previous_phase = plant["stage"]
    alive, reason = 1, None
    for _ in range(hours):
        age += 1
        water = clamp(water - (0.35 + sp["water_need"] * 0.55) + float(weather.get("rain", 0)))
        nutrients = clamp(nutrients - (0.025 + sp["nutrient_need"] * 0.035))
        tf = temperature_factor(float(weather["temperature"]), sp["optimal_temp_min"], sp["optimal_temp_max"])
        lf = clamp(float(weather["light"]) / max(sp["light_need"], .1), 0, 1)
        wf, nf = clamp(water/65, 0, 1), clamp(nutrients/65, 0, 1)
        suitability = tf * lf * wf * nf
        if suitability < .55:
            stress += 1
            health -= .08 + (.55-suitability)*.55
        else:
            stress = max(0, stress-.5)
            health += min(.035, (suitability-.55)*.05)
        if suitability < .20:
            severe += 1
            health -= .20
        else:
            severe = max(0, severe-.25)
        health = clamp(health)
        phase = phase_for_age(plant["species_id"], age/24)
        # A new flowering cycle creates new harvestable blooms.
        if phase == "flowering" and previous_phase != "flowering":
            flower_count += max(1, int(round(health / 35)))
        previous_phase = phase
        if phase == "dead":
            alive, reason = 0, "一年生植物完成花期并自然衰老"
            phase = "dead"
            break
        if health <= 0 or severe >= 96 or (stress >= 24*18 and health < 12):
            alive, reason, phase = 0, "长期严重胁迫导致不可逆损伤", "dead"
            break
    conn.execute("""UPDATE plants SET last_simulated_at=?, age_hours=?, stage=?, health=?, water=?,
      nutrients=?, stress_hours=?, severe_stress_hours=?, alive=?, flower_count=?,
      death_reason=COALESCE(?,death_reason) WHERE id=?""",
      (now.isoformat(), age, phase, health, water, nutrients, stress, severe, alive, flower_count, reason, plant["id"]))
    if reason:
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                     (now.isoformat(), plant["id"], "death", reason))
    elif health < 35:
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                     (now.isoformat(), plant["id"], "warning", f"健康度偏低：{health:.1f}，请检查养护状态。"))

def simulate_all():
    from .db import connect
    now = now_utc()
    with connect() as conn:
        for plant in conn.execute("SELECT * FROM plants WHERE alive=1").fetchall():
            simulate_plant(conn, plant, now)

def harvest_score(species_id, health, damage=0.0, openness=85.0, form=85.0, color=85.0, size=80.0):
    weights = SPECIES[species_id]["score_weights"]
    values = {"form": form, "color": color, "size": size, "openness": openness,
              "health": health, "damage_free": 100-damage}
    return round(sum(values[k]*weights[k] for k in weights), 2)

def market_price(species_id, conn):
    base = float(SPECIES[species_id]["base_flower_price"])
    since = (now_utc()-timedelta(days=7)).isoformat()
    count = conn.execute("SELECT COUNT(*) n FROM flowers WHERE species_id=? AND harvested_at>=?",
                         (species_id, since)).fetchone()["n"]
    return round(base*max(.55, 1-count*.025), 2)
