"""Seedling-tray lifecycle and hardening simulation."""
from datetime import datetime, timezone

from .catalog import SPECIES
from .environment import environment_at


def _parse_dt(value):
    parsed=datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def seedling_stage(species_id, age_hours, hardening_sessions=0, hardening_hours=0):
    germination=float(SPECIES[species_id].get("germination_days",4))
    days=float(age_hours)/24.0
    if days < germination:
        return "germinating"
    if days < germination+4:
        return "cotyledon"
    if days < germination+10:
        return "true_leaves"
    if hardening_sessions >= 7 and hardening_hours >= 14:
        return "transplant_ready"
    if hardening_sessions:
        return "hardening"
    return "ready_to_harden"


def advance_seedling(conn, seedling, now=None):
    """Advance a seedling using hourly temperature, light and moisture conditions."""
    now=now or datetime.now(timezone.utc)
    last=_parse_dt(seedling["last_simulated_at"])
    elapsed=max(0,int((now-last).total_seconds()//3600))
    if elapsed==0 or seedling["status"]!="active":
        return seedling
    sp=SPECIES[seedling["species_id"]]
    age=float(seedling["age_hours"])
    moisture=float(seedling["moisture"])
    health=float(seedling["health"])
    vigor=float(seedling["vigor"])
    tray=conn.execute("SELECT dome_installed FROM seedling_trays WHERE id=?",(seedling["tray_id"],)).fetchone()
    dome=bool(tray["dome_installed"]) if tray else False
    for hour in range(elapsed):
        instant=last.replace(minute=0,second=0,microsecond=0)
        instant=instant.replace() + __import__("datetime").timedelta(hours=hour+1)
        weather=environment_at(instant,conn=conn)
        temp=float(weather["temperature"])
        low=float(sp["optimal_temp_min"])
        high=float(sp["optimal_temp_max"])
        excess=max(0.0,low-temp,temp-high)
        temp_factor=max(.15,1.0-excess/16.0)
        moisture_factor=1.0 if 30<=moisture<=85 else (.65 if 15<=moisture<=95 else .35)
        light=float(weather.get("light",0))
        emerged=age/24.0>=float(sp.get("germination_days",4))
        light_factor=1.0 if not emerged or light>=.2 else .75
        age+=temp_factor*moisture_factor*light_factor
        evaporation=(.035+float(sp["water_need"])*.045)*(0.72 if dome else 1.0)
        moisture=max(0.0,min(100.0,moisture-evaporation))
        if moisture<15:
            health=max(0.0,health-.0018)
            vigor=max(0.0,vigor-.002)
        elif moisture>95:
            health=max(0.0,health-.0008)
            vigor=max(0.0,vigor-.001)
        elif excess>8:
            health=max(0.0,health-.0012)
            vigor=max(0.0,vigor-.001)
        else:
            vigor=min(100.0,vigor+.0015*temp_factor)
    status="failed" if health<=0.5 else "active"
    stage=seedling_stage(seedling["species_id"],age,
                         int(seedling["hardening_sessions"]),float(seedling["hardening_hours"]))
    conn.execute("""UPDATE seedlings SET last_simulated_at=?,age_hours=?,stage=?,
        health=?,moisture=?,vigor=?,status=? WHERE id=?""",
        (now.isoformat(),age,stage,health,moisture,vigor,status,seedling["id"]))
    return conn.execute("SELECT * FROM seedlings WHERE id=?",(seedling["id"],)).fetchone()
