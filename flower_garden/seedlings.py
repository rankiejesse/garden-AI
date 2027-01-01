"""Seedling-tray lifecycle and hardening simulation."""
from datetime import datetime, timedelta, timezone

from .catalog import SPECIES
from .environment import environment_at


def _parse_dt(value):
    parsed=datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


HARDEN_DAYS = 7
HARDEN_HOURS = 14
MIN_SESSION_HOURS = 1
MAX_SESSION_HOURS = 4
STAGE_LABELS = {
    "germinating":"萌发期","cotyledon":"子叶期","true_leaves":"真叶期",
    "ready_to_harden":"待炼苗","hardening":"炼苗期","transplant_ready":"可移栽",
}


def prehardening_days(species_id):
    return float(SPECIES[species_id].get("germination_days",4))+10


def development(seedling, now, temperature, dome_installed):
    species = SPECIES[seedling["species_id"]]
    age = float(seedling["age_hours"])
    required_age = prehardening_days(seedling["species_id"])*24
    sessions, hours = seedling["hardening_sessions"], seedling["hardening_hours"]
    stage = seedling["stage"]
    active = seedling["status"] == "active"
    today = (now+timedelta(hours=8)).date().isoformat()
    block = None
    if not active:
        block = "幼苗不存在或已结束"
    elif stage == "transplant_ready":
        block = "炼苗已完成，可以移栽"
    elif stage not in ("ready_to_harden","hardening"):
        block = "幼苗尚未长出足够真叶或尚未达到炼苗阶段"
    elif dome_installed:
        block = "炼苗前请先移除保湿罩，逐步增加通风"
    elif not species["optimal_temp_min"]-3 <= temperature <= species["optimal_temp_max"]+4:
        block = "当前户外温度过冷或过热，今天不适合炼苗"
    elif seedling["last_hardening_date"] == today:
        block = "今天已经完成过炼苗训练，请隔天再进行"
    return {"stage_label":STAGE_LABELS.get(stage,"未知阶段"),
            "growth_percent":round(min(100,age/required_age*100),1),
            "growth_remaining_hours":round(max(0,required_age-age),1),
            "can_harden":block is None,"hardening_block":block,
            "hardening_sessions":sessions,"hardening_hours":hours,
            "required_sessions":HARDEN_DAYS,"required_exposure_hours":HARDEN_HOURS,
            "min_session_hours":MIN_SESSION_HOURS,"max_session_hours":MAX_SESSION_HOURS,
            "transplant_ready":active and stage=="transplant_ready"}

def seedling_stage(species_id, age_hours, hardening_sessions=0, hardening_hours=0):
    germination=float(SPECIES[species_id].get("germination_days",4))
    days=float(age_hours)/24.0
    if days < germination:
        return "germinating"
    if days < germination+4:
        return "cotyledon"
    if days < prehardening_days(species_id):
        return "true_leaves"
    if hardening_sessions >= HARDEN_DAYS and hardening_hours >= HARDEN_HOURS:
        return "transplant_ready"
    if hardening_sessions:
        return "hardening"
    return "ready_to_harden"


def advance_seedling(conn, seedling, now=None):
    """Advance a seedling using hourly temperature, light and moisture conditions."""
    from .engine import now_utc
    now=now or now_utc()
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
        instant=last.replace(minute=0,second=0,microsecond=0) + timedelta(hours=hour+1)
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
