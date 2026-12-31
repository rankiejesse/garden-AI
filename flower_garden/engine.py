from datetime import datetime, timezone, timedelta
import sqlite3
from contextvars import ContextVar
from .catalog import SPECIES
from .growth import organ_limits
from .fair import premiums
from .lifecycle import LIFESPANS, phase_for_age, garden_season, seasonal_profile
from .environment import environment_at, suitability_factors, balcony_settings
from .plant_health import advance_plant_health, active_issue_effects
from .soil import soil_condition, soil_suitability

BLOOM_BOOST_MAX_HOURS = 72.0
BLOOM_BOOST_EXTRA_RATE = .5


def flowering_phase(species_id, bloom_age):
    # Perennial lifetime is checked against actual age later, not accelerated flower time.
    if species_id in LIFESPANS and bloom_age >= LIFESPANS[species_id]:
        return phase_for_age(species_id, bloom_age, False)
    return phase_for_age(species_id, bloom_age)

def clock_at(row, real_now):
    if row is None:
        return real_now
    anchor = datetime.fromisoformat(row["real_anchor"])
    game = datetime.fromisoformat(row["game_anchor"])
    return game + timedelta(seconds=max(0, (real_now-anchor).total_seconds())*row["speed"])

WORLD_NOW = ContextVar("garden_world_now", default=None)
WORLD_REAL_NOW = ContextVar("garden_world_real_now", default=None)
WORLD_REAL_AT = ContextVar("garden_world_real_at", default=None)
WORLD_DEMAND = ContextVar("garden_world_demand", default=None)
WORLD_SALES = ContextVar("garden_world_sales", default=None)

def now_utc():
    shared = WORLD_NOW.get()
    if shared is not None:
        return shared
    from .db import connect
    real_now = datetime.now(timezone.utc)
    with connect() as c:
        try:
            row = c.execute("SELECT * FROM garden_clock WHERE id=1").fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table: garden_clock" not in str(exc):
                raise
            row = None
    return clock_at(row, real_now)

def parse_dt(value):
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

def clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))

def temperature_factor(temp, low, high):
    if low <= temp <= high:
        return 1.0
    distance = low - temp if temp < low else temp - high
    return clamp(1.0 - distance / 18.0, 0.0, 1.0)

# Typical mature container-grown height and canopy diameter (cm), game balance.
MATURE_SIZE = {
    "marigold": (25,25), "zinnia": (30,25), "cosmos": (60,35),
    "sunflower_dwarf": (55,35), "daisy": (15,20), "calendula": (35,30),
    "snapdragon": (45,25), "celosia": (35,25), "balsam": (40,30),
    "impatiens": (25,35), "petunia": (25,40), "geranium": (35,40),
    "begonia": (25,30), "african_daisy": (35,35), "chrysanthemum": (40,40),
    "lavender": (40,40), "rose": (65,50), "mini_rose": (30,30),
    "hydrangea": (60,60), "jasmine": (60,40), "gardenia": (50,45),
    "tulip": (35,15), "hyacinth": (25,15), "narcissus": (35,20),
    "freesia": (35,20), "cyclamen": (20,25),
}

def dimension_targets(species_id,age_days,supported=False):
    sp = SPECIES[species_id]
    maturity = float(sp["days_to_maturity"])
    emergence = min(2.0, maturity * .10)
    if age_days < emergence:
        return 0.0,0.0
    progress = clamp((age_days-emergence)/(maturity-emergence), 0, 1)
    fraction = .06 + .94 * progress
    h, c = MATURE_SIZE[species_id]
    return h*fraction*(1+.18*supported),c*fraction*(1-.12*supported)


def advance_dimensions(species_id, age_days, height, canopy, growth, health, supported=False):
    """Approach age-dependent size gradually, including undersized legacy plants."""
    maturity=float(SPECIES[species_id]["days_to_maturity"])
    emergence=min(2.0,maturity*.10)
    if age_days<emergence:
        return height,canopy
    h,c=MATURE_SIZE[species_id]
    targets=dimension_targets(species_id,age_days,supported)
    vigor=clamp(health/100,.25,1)
    # A bounded catch-up rate repairs old saves without shrinking pruned plants.
    rate = clamp(growth, 0, 1)*vigor
    return tuple(value + min(max(0, target-value), maximum*rate/(max(1,maturity-emergence)*24)*2)
                 for value,target,maximum in zip((height,canopy),targets,(h,c)))

def shared_pot_canopy_status(conn, pot_id: int):
    """Estimate canopy crowding and asymmetric shade among plants sharing one pot."""
    pot=conn.execute("SELECT footprint_cm2 FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
    if not pot:
        return {"plant_count":0,"canopy_cover_ratio":0.0,"plants":[]}
    rows=conn.execute("""SELECT id,species_id,height_cm,canopy_cm,alive
        FROM plants WHERE pot_id=? AND alive=1 AND uprooted=0 ORDER BY id""",(pot_id,)).fetchall()
    footprint=max(1.0,float(pot["footprint_cm2"]))
    areas={row["id"]:3.141592653589793*(max(0.0,float(row["canopy_cm"]))/2)**2 for row in rows}
    cover=sum(areas.values())/footprint
    result=[]
    for row in rows:
        own_area=max(1.0,areas[row["id"]])
        taller_overlap=0.0
        for other in rows:
            if other["id"]==row["id"]:
                continue
            height_gap=float(other["height_cm"])-float(row["height_cm"])
            if height_gap>3.0:
                overlap=min(1.0,areas[other["id"]]/own_area)
                taller_overlap+=overlap*min(.18,height_gap/60*.12)
        crowding=max(0.0,min(.25,(cover-.72)*.32)) if len(rows)>1 else 0.0
        shade=max(0.0,min(.48,crowding+taller_overlap))
        factor=max(.52,1.0-shade)
        result.append({"plant_id":row["id"],"species_id":row["species_id"],
                       "height_cm":round(float(row["height_cm"]),2),
                       "canopy_cm":round(float(row["canopy_cm"]),2),
                       "canopy_area_cm2":round(areas[row["id"]],2),
                       "light_factor":round(factor,3),"shade_pressure":round(1-factor,3)})
    return {"plant_count":len(rows),"canopy_area_cm2":round(sum(areas.values()),2),
            "footprint_cm2":round(footprint,2),"canopy_cover_ratio":round(cover,3),
            "overcrowded":len(rows)>1 and cover>1.0,"plants":result}


def simulate_plant(conn, plant, now=None, weather=None):
    from . import irrigation, bees
    now = now or now_utc()
    if bees.active_hive(conn):
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        advance_garden(conn,now,weather)
        return
    if irrigation.available(conn) and conn.execute(
            "SELECT 1 FROM pot_drips WHERE pot_id=?", (plant["pot_id"],)).fetchone():
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        if plant["id"] in irrigation.advance_connected(conn, now, weather):
            return
    _simulate_plant(conn, plant, now, weather)


def _simulate_plant(conn, plant, now=None, weather=None):
    """Advance every elapsed hour; never discard time after a long offline period."""
    now = now or now_utc()
    last = parse_dt(plant["last_simulated_at"])
    elapsed_hours = max(0, int((now-last).total_seconds() // 3600))
    from .discovery import has_bloom, record_bloom
    from .care import drainage, release_feed, support_effect
    from .soil import iron_risk
    # Remember an already-flowering legacy plant before advancing past its bloom.
    discovered = not isinstance(conn, sqlite3.Connection) or has_bloom(conn, plant["id"])
    if not discovered and plant["alive"] and plant["stage"] == "flowering":
        record_bloom(conn, plant["id"], last, "legacy_flowering")
        discovered = True
    if elapsed_hours == 0 or not plant["alive"]:
        return
    sp = SPECIES[plant["species_id"]]
    health, water, nutrients = float(plant["health"]), float(plant["water"]), float(plant["nutrients"])
    was_critical = 0 < health < 10
    reached_full = False
    recovered = False
    stress, severe, age = float(plant["stress_hours"]), float(plant["severe_stress_hours"]), float(plant["age_hours"])
    roots = float(plant["root_health"]) if "root_health" in plant.keys() else health
    height = float(plant["height_cm"]) if "height_cm" in plant.keys() else 0.0
    canopy = float(plant["canopy_cm"]) if "canopy_cm" in plant.keys() else 0.0
    branches = int(plant["branch_count"]) if "branch_count" in plant.keys() else 1
    leaves = int(plant["leaf_count"]) if "leaf_count" in plant.keys() else 2
    recovery_progress = float(plant["recovery_progress"]) if "recovery_progress" in plant.keys() else 0.0
    resilience = float(plant["resilience"]) if "resilience" in plant.keys() else 100.0
    leaf_damage = float(plant["leaf_damage"]) if "leaf_damage" in plant.keys() else 0.0
    season_state = plant["season_state"] if "season_state" in plant.keys() else "active"
    dormancy_hours = float(plant["dormancy_hours"]) if "dormancy_hours" in plant.keys() else 0.0
    winter_damage = float(plant["winter_damage"]) if "winter_damage" in plant.keys() else 0.0
    last_season_year = int(plant["last_season_year"]) if "last_season_year" in plant.keys() else 0
    seasonal = seasonal_profile(plant["species_id"])
    settings = balcony_settings(conn)
    hemisphere = str(settings.get("hemisphere", "north"))
    flower_count = int(plant["flower_count"])
    previous_phase = plant["stage"]
    from .reproduction import UNLOCKED_STAGES
    propagation_unlocked=(plant["propagation_unlocked"] if "propagation_unlocked" in plant.keys() else 0)
    propagation_unlocked=bool(propagation_unlocked or previous_phase in UNLOCKED_STAGES or discovered)
    held = int(plant["held_hours"]) if "held_hours" in plant.keys() else 0
    bloom_boost = float(plant["bloom_boost_hours"]) if "bloom_boost_hours" in plant.keys() else 0.0
    bloom_bonus = float(plant["bloom_bonus_hours"]) if "bloom_bonus_hours" in plant.keys() else 0.0
    bloom_started=plant["bloom_started_at"] if "bloom_started_at" in plant.keys() else None
    soil_state = None
    soil_batch_id = None
    overhead = False
    try:
        pot_row = conn.execute("SELECT * FROM pots WHERE id=? AND stored=0", (plant["pot_id"],)).fetchone()
        if pot_row:
            width = pot_row["footprint_cm2"]**.5
            for upper in conn.execute("SELECT * FROM pots WHERE stored=0 AND hang_height_cm>?", (pot_row["hang_height_cm"],)):
                above_width = upper["footprint_cm2"]**.5
                if all(upper[k]+above_width > pot_row[k] and pot_row[k]+width > upper[k]
                       for k in ("x_cm", "y_cm")):
                    overhead = True
                    break
        if pot_row and pot_row["soil_batch_id"]:
            soil_row = conn.execute("SELECT * FROM soil_batches WHERE id=?", (pot_row["soil_batch_id"],)).fetchone()
            if soil_row:
                soil_state = dict(soil_row)
                soil_batch_id = pot_row["soil_batch_id"]
    except (sqlite3.OperationalError, KeyError, TypeError, AttributeError):
        pass
    alive, reason = 1, None
    support_item = None
    try:
        support_row=conn.execute("SELECT item_id FROM plant_equipment WHERE plant_id=? AND durability>0 LIMIT 1",
                                 (plant["id"],)).fetchone()
        support_item=support_row["item_id"] if support_row else None
    except (sqlite3.OperationalError,KeyError,TypeError,AttributeError):
        pass
    from . import irrigation
    drip_installed = irrigation.available(conn) and bool(conn.execute(
        "SELECT 1 FROM pot_drips WHERE pot_id=? AND enabled=1", (plant["pot_id"],)).fetchone())
    # Hourly deterministic environment means the same start/end state is reproducible.
    for hour_index in range(elapsed_hours):
        instant = last + timedelta(hours=hour_index + 1)
        current_weather = dict(weather or environment_at(instant, conn=conn))
        if overhead:
            current_weather["light"] *= .86
        # Pot-level covers alter the microclimate for every plant sharing that pot.
        try:
            covers=conn.execute("SELECT item_id FROM pot_equipment WHERE pot_id=? AND durability>0",
                                (plant["pot_id"],)).fetchall() if "pot_id" in plant.keys() else []
        except (sqlite3.OperationalError, KeyError, TypeError):
            covers=[]
        cover_ids={row["item_id"] for row in covers}
        if "shade_cloth" in cover_ids and float(current_weather.get("light",0))>0.25:
            current_weather["light"]*=0.78
        if "frost_cover" in cover_ids and float(current_weather.get("temperature",22))<12:
            current_weather["temperature"]+=3.0
        age += 1
        # Freeze the reproductive clock only. Weather, water and health keep advancing.
        if sp["growth_type"] != "annual" and flower_count and previous_phase == "flowering":
            held += 1
        bloom_age = (age-held+bloom_bonus)/24
        local_instant = instant + timedelta(hours=8)
        season = garden_season(local_instant, hemisphere)
        winter_month = season == "winter"
        if seasonal["deciduous"] and seasonal["perennial"] and season_state != "dormant" and winter_month:
            season_state = "dormant"
            dormancy_hours = 0.0
            leaves = max(1, int(round(leaves * .25)))
            conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                         (instant.isoformat(), plant["id"], "dormancy", "进入冬季休眠，落叶并降低生长与资源消耗"))
        if season_state == "dormant":
            dormancy_hours += 1
            if season == "spring" and dormancy_hours >= 20*24 and float(current_weather["temperature"]) >= sp["optimal_temp_min"] + 2:
                season_state = "active"
                dormancy_hours = 0.0
                last_season_year = local_instant.year
                leaves = max(leaves, 2)
                conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                             (instant.isoformat(), plant["id"], "spring_wakeup", "春季气温回升，结束休眠并开始萌芽"))
        temp_now = float(current_weather["temperature"])
        cold_limit = float(seasonal["cold_tolerance_c"])
        if temp_now < cold_limit:
            cold_excess = cold_limit - temp_now
            winter_damage = clamp(winter_damage + min(.08, cold_excess*.003), 0, 100)
            health -= min(.012, cold_excess*.0005)
            roots -= min(.008, cold_excess*.0003)
        elif season in ("spring", "summer") and winter_damage > 0:
            winter_damage = max(0.0, winter_damage - .006)
        natural_phase = flowering_phase(plant["species_id"], bloom_age)
        lifecycle_dormant = seasonal["geophyte"] and natural_phase == "dormancy"
        dormant = season_state == "dormant" or lifecycle_dormant
        water_use = (0.22 + sp["water_need"] * 0.42) * (.32 if dormant else 1.0)
        nutrient_use = (0.012 + sp["nutrient_need"] * 0.018) * (.25 if dormant else 1.0)
        water = clamp(water - water_use + float(current_weather.get("rain_to_pot", 0)))
        if drip_installed:
            water = irrigation.supply(conn, plant, instant, water)
        water = drainage(water, soil_state)
        nutrients = clamp(nutrients - nutrient_use)
        factors = suitability_factors(sp, current_weather, water, nutrients)
        # Shared-pot foliage competes for daylight; nights remain neutral.
        if float(current_weather.get("light", 0)) >= 0.05 and "pot_id" in plant.keys():
            canopy_state=shared_pot_canopy_status(conn,plant["pot_id"])
            own_canopy=next((x for x in canopy_state["plants"] if x["plant_id"]==plant["id"]),None)
            light_factor=own_canopy["light_factor"] if own_canopy else 1.0
            factors["light"] *= light_factor
            factors["combined"]=(factors["temperature"]*.35+factors["light"]*.25+
                                 factors["water"]*.20+factors["nutrients"]*.20)
        # Darkness is normal at night, not a stress event; score light only in daylight.
        if float(current_weather.get("light", 0)) < 0.05:
            factors["light"] = 1.0
            factors["combined"] = (factors["temperature"]*.35 + factors["light"]*.25 + factors["water"]*.20 + factors["nutrients"]*.20)
        soil_factor = 1.0
        if soil_state:
            release_feed(conn, soil_state, instant)
            soil_factor = 0.55 + 0.45 * soil_suitability(soil_state, plant["species_id"])
        suitability = factors["combined"] * soil_factor
        # Boost lasts in game time and cannot force dormant plants or held flowers to advance.
        if bloom_boost > 0:
            tick = min(1.0, bloom_boost)
            bloom_boost -= tick
            if (not dormant and not flower_count and natural_phase in ("vegetative","bud")
                    and suitability >= .55 and health >= 50):
                bloom_bonus += tick * BLOOM_BOOST_EXTRA_RATE
                bloom_age = (age-held+bloom_bonus)/24
        if soil_state:
            demand = float(sp["nutrient_need"])
            soil_use = .25 if dormant else 1.0
            soil_state["nitrogen"] = max(0.0,soil_state["nitrogen"]-demand*.13/24*soil_use)
            soil_state["phosphorus"] = max(0.0,soil_state["phosphorus"]-demand*.075/24*soil_use)
            soil_state["potassium"] = max(0.0,soil_state["potassium"]-demand*.15/24*soil_use)
            soil_state["organic_matter"] = max(0.0,soil_state["organic_matter"]-(.008+demand*.012)/24*soil_use)
        if dormant:
            # Dormancy is a normal seasonal state, not environmental stress.
            stress = max(0, stress-.15)
            severe = max(0, severe-.10)
            health += .001
        else:
            if suitability < .55:
                stress += 1
                health -= .035 + (.55-suitability)*.28
            else:
                stress = max(0, stress-.5)
                health += min(.025, (suitability-.55)*.035)
            if suitability < .20:
                severe += 1
                health -= .12
                roots -= .08
            else:
                severe = max(0, severe-.25)
                roots += .008
        # Gradual organ development; poor conditions slow rather than instantly stop growth.
        growth = 0.0 if dormant else max(0.0, (suitability-.18) / .82)
        age_days = age / 24
        if age_days >= min(2.0, sp["days_to_maturity"] * .10) and not dormant:
            damage, guide = support_effect(support_item,height,current_weather.get("wind_factor",.7),plant["species_id"])
            health -= damage
            height, canopy = advance_dimensions(plant["species_id"], age_days, height, canopy,
                                                growth, health, guide)
            branch_limit, leaf_limit, interval = organ_limits(plant["species_id"])
            if int(age) % 24 == 0 and int(age/24) % interval == 0 and growth > .35:
                branches = min(branch_limit, branches + 1)
                leaves = min(leaf_limit, leaves + max(1, int(round(2*growth))))
            branches = min(branches, branch_limit)
            leaves = min(leaves, leaf_limit)
        if age % 24 == 0 and not dormant:
            health = advance_plant_health(conn, plant["id"], age, current_weather, water,
                                          soil_state, settings.get("ventilation", .7), health)
            try:
                impacts = active_issue_effects(conn, plant["id"])
            except (AttributeError, TypeError, sqlite3.OperationalError):
                impacts = {"active_count": 0, "root_loss_daily": 0, "leaf_damage_daily": 0}
            active_count = impacts["active_count"]
            roots -= impacts["root_loss_daily"]
            previous_damage = leaf_damage
            leaf_damage = min(100.0, leaf_damage + impacts["leaf_damage_daily"])
            if soil_state:
                leaf_damage = min(100, leaf_damage + iron_risk(soil_state, plant["species_id"])*.7)
            # Loss of damaged leaves is incremental, not repeated at the cap.
            leaves = max(0, leaves - (int(leaf_damage // 20) - int(previous_damage // 20)))
            recovery_conditions = (active_count == 0 and suitability >= .65 and
                                   water >= 35 and nutrients >= 25 and stress < 24)
            if recovery_conditions:
                recovery_gain = max(.35, suitability * (.65 + resilience / 100 * .85))
                recovery_progress += recovery_gain
                resilience = clamp(resilience + .12, 35, 100)
                # Damaged foliage regrows gradually; one leaf per 20 recovery points.
                while recovery_progress >= 20 and leaf_damage > 0 and leaves < 200:
                    recovery_progress -= 20
                    leaves += 1
                    leaf_damage = max(0.0, leaf_damage - 20)
                roots = clamp(roots + .30 * (resilience / 100))
            elif active_count > 0:
                resilience = clamp(resilience - .10 * active_count, 35, 100)
                recovery_progress = max(0.0, recovery_progress - .5)
        health, roots = clamp(health), clamp(roots)
        phase = "dormancy" if season_state == "dormant" else flowering_phase(plant["species_id"], bloom_age)
        if plant["species_id"] in LIFESPANS and age/24 >= LIFESPANS[plant["species_id"]]:
            phase = "dead"
            flower_count = 0
        elif sp["growth_type"] == "annual" and phase in ("senescence", "dead"):
            flower_count = 0
        elif flower_count and season_state != "dormant":
            phase = "flowering"
        if phase == "flowering" and previous_phase != "flowering" and not flower_count:
            bloom_started=instant.isoformat()
            try:
                lost_blooms = active_issue_effects(conn, plant["id"])["bloom_yield_loss"]
            except (AttributeError, TypeError, sqlite3.OperationalError):
                lost_blooms = 0
            flower_count += max(1, int(round(health / 35)) - lost_blooms)
        previous_phase = phase
        propagation_unlocked=propagation_unlocked or phase in UNLOCKED_STAGES
        if phase == "dead":
            alive, reason = 0, "植物达到寿命并自然衰老"
            break
        if roots <= 0 or health <= 0 or severe >= 96 or (stress >= 24*18 and health < 12):
            alive, reason, phase = 0, "长期严重胁迫导致不可逆损伤", "dead"
            break
        was_critical = was_critical or health < 10
        reached_full = reached_full or health >= 100
        recovered = recovered or (was_critical and health >= 100)
        if not discovered and phase == "flowering" and flower_count:
            record_bloom(conn, plant["id"], instant)
            discovered = True
    # Persist hourly chemistry changes once the elapsed interval is complete.
    if soil_state and soil_batch_id:
        try:
            conn.execute("""UPDATE soil_batches SET nitrogen=?,phosphorus=?,potassium=?,
                organic_matter=? WHERE id=?""",
                (soil_state["nitrogen"],soil_state["phosphorus"],soil_state["potassium"],
                 soil_state["organic_matter"],soil_batch_id))
        except (sqlite3.OperationalError, KeyError, TypeError):
            pass
    conn.execute("""UPDATE plants SET last_simulated_at=?, age_hours=?, held_hours=?, bloom_started_at=?, stage=?, health=?, water=?,
      nutrients=?, stress_hours=?, severe_stress_hours=?, alive=?, flower_count=?,
      root_health=?,height_cm=?,canopy_cm=?,branch_count=?,leaf_count=?,
      recovery_progress=?,resilience=?,leaf_damage=?,season_state=?,dormancy_hours=?,
      winter_damage=?,last_season_year=?,bloom_boost_hours=?,bloom_bonus_hours=?,
      death_reason=COALESCE(?,death_reason) WHERE id=?""",
      (now.isoformat(), age, held, bloom_started, phase, health, water, nutrients, stress, severe, alive, flower_count,
       roots, height, canopy, branches, leaves, recovery_progress, resilience, leaf_damage,
       season_state, dormancy_hours, winter_damage, last_season_year, bloom_boost, bloom_bonus, reason, plant["id"]))
    if propagation_unlocked and isinstance(conn,sqlite3.Connection):
        conn.execute("UPDATE plants SET propagation_unlocked=1 WHERE id=? AND propagation_unlocked=0",(plant["id"],))
    if reason:
        if isinstance(conn, sqlite3.Connection):
            from .breeding import mother_lost
            mother_lost(conn, plant["id"], instant)
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                     (now.isoformat(), plant["id"], "death", reason))
    elif health < 35:
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                     (now.isoformat(), plant["id"], "warning", f"健康度偏低：{health:.1f}，请检查养护状态。"))
    if isinstance(conn, sqlite3.Connection):
        if reached_full:
            conn.execute("UPDATE plant_recoveries SET recovered=1 WHERE plant_id=? AND recovered=0", (plant["id"],))
        if was_critical:
            conn.execute(
                "INSERT INTO plant_recoveries VALUES(?,?) ON CONFLICT(plant_id) "
                "DO UPDATE SET recovered=max(recovered,excluded.recovered)", (plant["id"], int(recovered)),
            )

def _advance_garden_plants(conn, now, weather=None):
    from . import irrigation
    connected = irrigation.advance_connected(conn, now, weather)
    for plant in conn.execute("SELECT * FROM plants WHERE alive=1 ORDER BY id").fetchall():
        if plant["id"] not in connected:
            _simulate_plant(conn,plant,now,weather)


def advance_garden(conn,now,weather=None):
    """Preserve historical nectar availability, not just the latest bloom snapshot."""
    from . import bees, fungi
    from .facilities import settle
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='facility_lease'").fetchone():
        settle(conn,now)
    fungi.advance(conn, now)
    tick=bees.next_tick(conn) if bees.available(conn) else None
    while tick is not None and tick<=now:
        _advance_garden_plants(conn,tick,weather)
        bees.tick(conn,tick)
        tick=bees.next_tick(conn)
    _advance_garden_plants(conn,now,weather)
    from .seedlings import advance_seedling
    for seedling in conn.execute("SELECT * FROM seedlings WHERE status='active'").fetchall():
        advance_seedling(conn,seedling,now)


def simulate_all():
    from .db import connect
    now=now_utc()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        advance_garden(conn,now)

def harvest_score(species_id, health, damage=0.0, openness=85.0, form=85.0, color=85.0, size=80.0):
    weights = SPECIES[species_id]["score_weights"]
    values = {"form": form, "color": color, "size": size, "openness": openness,
              "health": health, "damage_free": 100-damage}
    return round(sum(values[k]*weights[k] for k in weights), 2)

def market_quote(item, base, quantity=1, conn=None, offset=0):
    from . import market
    sales=WORLD_SALES.get()
    demand=WORLD_DEMAND.get()
    sold=sales(item) if sales else 0
    if not sales and conn is not None:
        sold=local_sale_count(conn,item,now_utc())
    return market.quote(base,sold+offset,demand(item) if demand else market.demand(item,1),quantity,world=sales is not None)


def local_sale_count(conn,item,now):
    return conn.execute("SELECT coalesce(sum(quantity),0) FROM local_market_sales WHERE item=? AND sold_at>? AND sold_at<=?",
                        (item,(now-timedelta(days=7)).isoformat(),now.isoformat())).fetchone()[0]


def record_local_sale(conn,item,quantity,now):
    if WORLD_SALES.get() is None:
        conn.execute("INSERT INTO local_market_sales VALUES(?,?,?)",(item,quantity,now.isoformat()))


def market_price(species_id, conn):
    return market_quote("flower:"+species_id,SPECIES[species_id]["base_flower_price"],conn=conn)


def honey_market_price(kind, base):
    return market_quote("honey:"+kind,base)


def honey_market_revenue(kind, base, quantity, conn=None):
    return market_quote("honey:"+kind,base,quantity,conn)
