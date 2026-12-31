"""Deterministic balcony microclimate model for repeatable offline simulation."""
from datetime import timezone
from math import cos, pi, sin

from . import expansion

DEFAULT_BALCONY = {
    "latitude": 34.2, "longitude": 108.9, "hemisphere": "north",
    "orientation": "south", "shade_factor": 0.15, "ventilation": 0.7,
    "rain_exposure": 0.65, "floor_area_m2": 4.0, "height_m": 2.6,
    "load_limit_kg": 180.0,
}

def base_balcony_settings(conn=None):
    settings = dict(DEFAULT_BALCONY)
    if conn is not None:
        try:
            row = conn.execute("SELECT * FROM garden_settings WHERE id=1").fetchone()
            if row:
                for key in settings:
                    if key in row.keys() and row[key] is not None:
                        settings[key] = row[key]
        except Exception:
            pass
    return settings


def balcony_settings(conn=None):
    settings = base_balcony_settings(conn)
    if conn is not None:
        permanent = expansion.status(conn)
        settings["floor_area_m2"] += permanent["extra_area_m2"]
        settings["load_limit_kg"] += permanent["extra_load_kg"]
        try:
            lease = conn.execute("SELECT tier,active FROM facility_lease WHERE id=1").fetchone()
            if lease and lease["active"]:
                from .facilities import FLOWERHOUSE_TIERS
                tier = FLOWERHOUSE_TIERS.get(lease["tier"])
                if tier:
                    settings["floor_area_m2"] += tier["extra_area_m2"]
                    settings["load_limit_kg"] += tier["extra_load_kg"]
                    settings["leased_facility"] = tier["name"]
        except Exception:
            pass
    return settings

def environment_at(when, conn=None):
    """Return a deterministic hourly outdoor-to-balcony weather estimate."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    settings = balcony_settings(conn)
    local_hour = (when.hour + 8) % 24
    day = when.timetuple().tm_yday
    seasonal = cos(2*pi*(day-200)/365.25)
    daylight_hours = 12 + 3.2*seasonal
    sunrise = 12-daylight_hours/2
    solar_phase = (local_hour-sunrise)/max(daylight_hours, 1)
    daylight = max(0.0, sin(pi*solar_phase)) if 0 <= solar_phase <= 1 else 0.0
    base_temp = 17 + 10*seasonal + 4*sin(2*pi*(local_hour-8)/24)
    # Repeatable low-frequency weather variation; avoids random results on replay.
    weather_wave = sin((day*7 + local_hour)*0.37)*2.2 + cos(day*0.19)*1.4
    temperature = base_temp + weather_wave
    orientation_gain = {"south":1.0,"east":0.82,"west":0.78,"north":0.48}.get(str(settings["orientation"]),0.8)
    shade = max(0.0,min(0.9,float(settings["shade_factor"])))
    light = daylight * orientation_gain * (1-shade)
    # A few deterministic rainy periods per month; exposure changes the amount reaching pots.
    rain_event = max(0.0, sin((day*1.73+local_hour*.11)*0.41)-0.82)
    rain_to_pot = rain_event * float(settings["rain_exposure"]) * 0.7
    humidity = max(25.0,min(95.0,58 + 18*rain_event - 12*daylight + 8*cos(day*.12)))
    return {"temperature":round(temperature,2),"light":round(light,3),
            "rain":round(rain_to_pot,3),"rain_to_pot":round(rain_to_pot,3),
            "humidity":round(humidity,1),"daylight_hours":round(daylight_hours,2),
            "wind_factor":round(float(settings["ventilation"]),2),
            "timestamp":when.isoformat(),"source":"deterministic_balcony_model"}

def suitability_factors(species, weather, water, nutrients):
    temp = float(weather["temperature"])
    low, high = float(species["optimal_temp_min"]), float(species["optimal_temp_max"])
    if temp < low:
        tf=max(0.0,1-(low-temp)/18)
    elif temp > high:
        tf=max(0.0,1-(temp-high)/18)
    else:
        tf=1.0
    light_need=max(.1,float(species["light_need"]))
    lf=max(0.0,min(1.0,float(weather["light"])/light_need))
    wf=max(0.0,min(1.0,float(water)/65))
    nf=max(0.0,min(1.0,float(nutrients)/65))
    # Weighted suitability avoids multiplying several mild imperfections
    # into an unrealistically catastrophic score. Multiple poor factors still
    # compound through the weighted average and sustained-stress accumulator.
    combined = tf*.35 + lf*.25 + wf*.20 + nf*.20
    return {"temperature":tf,"light":lf,"water":wf,"nutrients":nf,
            "combined":round(max(0.0,min(1.0,combined)),4)}
