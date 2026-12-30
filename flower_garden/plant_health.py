"""Deterministic game model for common ornamental-plant diseases and pests."""
from datetime import datetime, timezone
import sqlite3

ISSUES = {
    "powdery_mildew": {"name":"白粉病","type":"disease","symptoms":["叶片出现白色粉状斑","叶片卷曲、光合能力下降"],"risk":"闷热、通风差、昼夜温差明显","treatment":"fungicide_sulfur","progress":2.2,"health_loss":0.7},
    "gray_mold": {"name":"灰霉病","type":"disease","symptoms":["花瓣或嫩叶出现褐色水渍斑","潮湿处出现灰色霉层"],"risk":"高湿、花叶长期潮湿、通风差","treatment":"fungicide_bio","progress":2.8,"health_loss":0.9},
    "leaf_spot": {"name":"叶斑病","type":"disease","symptoms":["叶片出现褐色或黑色斑点","病斑扩大后叶片黄化"],"risk":"高湿、叶面长时间潮湿","treatment":"fungicide_copper","progress":1.8,"health_loss":0.5},
    "root_rot": {"name":"根腐病","type":"disease","symptoms":["叶片萎蔫但盆土仍湿","根系褐变、植株生长停滞"],"risk":"长期积水、排水不良、土壤病原负荷高","treatment":"biofungicide_trichoderma","progress":3.0,"health_loss":1.1},
    "damping_off": {"name":"猝倒病","type":"disease","symptoms":["幼苗茎基部变细褐化","幼苗倒伏、根颈腐烂"],"risk":"幼苗期高湿、通风差、基质带菌","treatment":"biofungicide_trichoderma","progress":3.2,"health_loss":1.2},
    "aphids": {"name":"蚜虫","type":"pest","symptoms":["嫩梢和花苞聚集细小软体虫","叶片卷曲并出现黏性蜜露"],"risk":"嫩梢多、温暖、通风不足","treatment":"insecticidal_soap","progress":3.0,"health_loss":0.7},
    "spider_mites": {"name":"红蜘蛛（叶螨）","type":"pest","symptoms":["叶片出现密集失绿小点","叶背可见细网和微小螨体"],"risk":"高温、干燥、空气流动差","treatment":"miticide_soap","progress":3.5,"health_loss":0.8},
    "whiteflies": {"name":"白粉虱","type":"pest","symptoms":["触碰植株时有白色小虫飞起","叶背有若虫并伴随蜜露"],"risk":"温暖、植株密集、通风差","treatment":"insecticidal_soap","progress":2.8,"health_loss":0.6},
    "thrips": {"name":"蓟马","type":"pest","symptoms":["花瓣出现褪色擦伤状斑纹","嫩叶畸形、花苞受损"],"risk":"温暖干燥、花苞密集","treatment":"insecticidal_soap","progress":2.6,"health_loss":0.7},
    "fungus_gnats": {"name":"蕈蚊（小黑飞）","type":"pest","symptoms":["盆土表面有小型黑色飞虫","幼虫可能危害细根和幼苗"],"risk":"盆土长期潮湿、有机质丰富","treatment":"insecticidal_soap","progress":2.2,"health_loss":0.5},
}

# Daily organ damage at severity 100, plus current bloom quality penalty.
# Existing damage persists in the plant's root_health and leaf_damage fields.
ORGAN_DAMAGE = {
    "powdery_mildew": (0, 6, 10),
    "gray_mold": (0, 4, 45),
    "leaf_spot": (0, 7, 8),
    "root_rot": (3.0, 0, 20),
    "damping_off": (3.6, 0, 20),
    "aphids": (0, 4, 30),
    "spider_mites": (0, 8, 12),
    "whiteflies": (0, 5, 15),
    "thrips": (0, 3, 50),
    "fungus_gnats": (1.5, 0, 5),
}


def active_issue_effects(conn, plant_id):
    """Current aggregate disease effects; read-only, with no new save columns."""
    rows = conn.execute(
        "SELECT issue_id,severity FROM plant_issues WHERE plant_id=? AND status='active'",
        (plant_id,)).fetchall()
    roots = leaves = flowers = 0.0
    for row in rows:
        severity = max(0.0, min(100.0, float(row["severity"]))) / 100
        root, leaf, flower = ORGAN_DAMAGE[row["issue_id"]]
        roots += root * severity
        leaves += leaf * severity
        flowers += flower * severity
    return {"active_count": len(rows), "root_loss_daily": roots,
            "leaf_damage_daily": leaves, "flower_damage": min(65.0, flowers),
            "bloom_yield_loss": min(2, int(flowers // 25))}


def issue_risk(issue_id, weather, water, ventilation, soil_state, age_hours):
    humidity=float(weather.get("humidity",55))
    temp=float(weather.get("temperature",22))
    wet=max(0.0,(float(water)-65)/35)
    poor_air=max(0.0,(.7-float(ventilation))/.7)
    disease_load=float((soil_state or {}).get("disease_load",0))
    drainage=float((soil_state or {}).get("drainage",60))
    age_days=float(age_hours)/24
    if issue_id=="powdery_mildew": return min(55,max(0,(humidity-62)*.8+poor_air*18+(temp-20)*.5))
    if issue_id=="gray_mold": return min(65,max(0,(humidity-68)*1.25+wet*16+poor_air*18))
    if issue_id=="leaf_spot": return min(50,max(0,(humidity-70)*.9+wet*12+poor_air*10))
    if issue_id=="root_rot": return min(75,max(0,wet*32+max(0,(65-drainage))*.45+disease_load*.45-12))
    if issue_id=="damping_off": return min(60,max(0,(humidity-70)*.8+wet*18+poor_air*18+(18-age_days)*1.2)) if age_days<18 else 0
    if issue_id=="aphids": return min(45,max(0,(temp-17)*1.3+poor_air*12+(age_days>12)*8))
    if issue_id=="spider_mites": return min(60,max(0,(temp-22)*2+(58-humidity)*.65+poor_air*12))
    if issue_id=="whiteflies": return min(45,max(0,(temp-18)*1.4+poor_air*14+(age_days>15)*6))
    if issue_id=="thrips": return min(48,max(0,(temp-18)*1.1+(62-humidity)*.35+(age_days>20)*10))
    if issue_id=="fungus_gnats": return min(55,max(0,wet*24+(humidity-60)*.3+disease_load*.12))
    return 0.0

def susceptibility_multiplier(species_id, issue_id):
    """Species/family susceptibility is a gameplay modifier, not a botanical diagnosis."""
    from .soil import family_for
    family=family_for(species_id)
    values={
        "rosaceae":{"powdery_mildew":1.35,"leaf_spot":1.35,"aphids":1.2,"spider_mites":1.2},
        "asteraceae":{"gray_mold":1.15,"leaf_spot":1.1,"aphids":.9},
        "solanaceae":{"whiteflies":1.25,"spider_mites":1.15},
        "geraniaceae":{"gray_mold":1.15,"whiteflies":1.1},
        "balsaminaceae":{"gray_mold":1.25,"damping_off":1.2},
        "hydrangeaceae":{"gray_mold":1.2,"leaf_spot":1.15},
        "oleaceae":{"spider_mites":1.15},
        "lamiaceae":{"root_rot":.85,"spider_mites":1.1},
    }
    return float(values.get(family,{}).get(issue_id,1.0))

def _prevention_strength(conn, plant_id, issue_id, timestamp):
    try:
        row=conn.execute("""SELECT MAX(strength) AS strength FROM plant_preventions
            WHERE plant_id=? AND issue_id=? AND expires_at>?""",(plant_id,issue_id,timestamp)).fetchone()
        return float(row["strength"] or 0) if row else 0.0
    except (AttributeError, TypeError):
        return 0.0

def _transmission_pressure(conn, plant_id, issue_id, day, isolated):
    """Nearby active cases add deterministic exposure; isolation blocks most contact spread."""
    try:
        target=conn.execute("""SELECT p.x_cm,p.y_cm FROM plants pl JOIN pots p ON p.id=pl.pot_id
            WHERE pl.id=?""",(plant_id,)).fetchone()
        if not target:
            return 0.0
        sources=conn.execute("""SELECT i.severity,pl.id,p.x_cm,p.y_cm,COALESCE(pl.is_isolated,0) AS isolated
            FROM plant_issues i JOIN plants pl ON pl.id=i.plant_id
            JOIN pots p ON p.id=pl.pot_id
            WHERE i.issue_id=? AND i.status='active' AND pl.alive=1 AND pl.id<>?""",
            (issue_id,plant_id)).fetchall()
        pressure=0.0
        for source in sources:
            if source["isolated"]:
                continue
            dx=float(source["x_cm"])-float(target["x_cm"])
            dy=float(source["y_cm"])-float(target["y_cm"])
            distance=(dx*dx+dy*dy)**.5
            if distance>120:
                continue
            roll=(plant_id*31+int(source["id"])*17+day*13+sum(map(ord,issue_id)))%100
            if roll<55:
                pressure+=min(18.0,float(source["severity"])*.22)*(1-distance/180)
        return min(35.0,pressure*(.3 if isolated else 1.0))
    except (AttributeError, TypeError, KeyError):
        return 0.0

def _debris_pressure(conn, plant_id, issue_id, day):
    """Uncleared contaminated pruning debris creates a small nearby reinfection risk."""
    try:
        target=conn.execute("""SELECT p.x_cm,p.y_cm FROM plants pl JOIN pots p ON p.id=pl.pot_id
            WHERE pl.id=?""",(plant_id,)).fetchone()
        if not target:
            return 0.0
        debris=conn.execute("""SELECT d.severity,d.id,p.x_cm,p.y_cm FROM plant_debris d
            JOIN plants pl ON pl.id=d.source_plant_id JOIN pots p ON p.id=pl.pot_id
            WHERE d.issue_id=? AND d.cleaned_at IS NULL AND pl.alive=1 AND pl.id<>?""",
            (issue_id,plant_id)).fetchall()
        pressure=0.0
        for item in debris:
            distance=((float(item["x_cm"])-float(target["x_cm"]))**2+
                      (float(item["y_cm"])-float(target["y_cm"]))**2)**.5
            if distance>120:
                continue
            roll=(plant_id*19+int(item["id"])*23+day*11+sum(map(ord,issue_id)))%100
            if roll<35:
                pressure+=min(12.0,float(item["severity"])*.12)*(1-distance/150)
        return min(18.0,pressure)
    except (AttributeError, TypeError, KeyError):
        return 0.0


def sticky_trap_risk(conn, pot_id, timestamp, risk):
    active = conn.execute("SELECT 1 FROM sticky_traps WHERE pot_id=? AND expires>?",
                          (pot_id, timestamp)).fetchone()
    return risk*.55 if active else risk


ISSUE_RISK_THRESHOLD = 18
OVERWET_THRESHOLD = 85


def plant_warnings(conn, plant, now):
    from .catalog import ITEMS
    from .lifecycle import FINAL_BLOOM_LABEL, final_bloom_note

    warnings = []
    if note:=final_bloom_note(plant,conn):
        warnings.append({"id":"final_bloom","message":note,
                         "phase":"flowering" if note==FINAL_BLOOM_LABEL else "finished",
                         "reason":"按生命周期，这轮结束后将不会再开花","topic":"handbook_health"})
    if not plant["alive"] or plant["uprooted"]:
        return warnings
    if plant["water"] > OVERWET_THRESHOLD:
        warnings.append({"id":"overwet", "message":"土壤过湿，建议暂停浇水","reason":f"水分高于{OVERWET_THRESHOLD}%",
                         "advice":"先让盆土排水，再看根系和排水状况","topic":"handbook_water"})
    elif plant["water"] < 25:
        warnings.append({"id":"dry","message":"水分偏低","reason":"当前水分低于养护提醒线",
                         "advice":"对照品种需求，少量补水后复查","topic":"handbook_water"})
    if plant["nutrients"] < 25:
        warnings.append({"id":"low_nutrients","message":"营养偏低","reason":"当前植株营养偏低",
                         "advice":"查盆土和肥料用量，按需少量补给","topic":"handbook_water"})
    issue = conn.execute("SELECT severity FROM plant_issues WHERE plant_id=? AND issue_id='root_rot' AND status='active'",
                         (plant["id"],)).fetchone()
    if issue:
        treatment = ISSUES["root_rot"]["treatment"]
        warnings.append({"id":"root_rot", "status":"confirmed", "message":"已患根腐病",
                         "severity":round(issue["severity"],1), "treatment_id":treatment,
                         "treatment_name":ITEMS[treatment]["name"],"topic":"handbook_health",
                         "reason":"已有活动病害记录","advice":"按诊断选药，并复查根系、排水和水分"})
        return warnings
    soil = conn.execute("""SELECT s.drainage,s.disease_load FROM pots p JOIN soil_batches s ON p.soil_batch_id=s.id
                           WHERE p.id=?""", (plant["pot_id"],)).fetchone()
    raw = issue_risk("root_rot",{},plant["water"],.7,dict(soil) if soil else None,plant["age_hours"])
    trait = conn.execute("SELECT resistance FROM cultivars WHERE plant_id=?", (plant["id"],)).fetchone()
    context = {**dict(plant), "isolated":plant["is_isolated"]}
    risk = _adjusted_risk(conn,plant["id"],"root_rot",raw,context,int(plant["age_hours"]//24),
                          now.isoformat(),1-trait[0]/100 if trait else 1)
    if risk >= ISSUE_RISK_THRESHOLD:
        warnings.append({"id":"root_rot", "status":"risk", "message":"存在根腐病风险","topic":"handbook_health",
                         "reason":"当前水分、排水及病原等因素达到风险门槛",
                         "advice":"先排查盆土状况，通过诊断确认是否已患病"})
    return warnings


def _adjusted_risk(conn, plant_id, issue_id, risk, plant, day, timestamp, resistance_factor):
    species_id=plant["species_id"] if plant else ""
    isolated=bool(plant["isolated"]) if plant else False
    resilience=float(plant["resilience"]) if plant else 100.0
    if ISSUES[issue_id]["type"]=="pest":
        try:
            net=conn.execute("SELECT 1 FROM pot_equipment WHERE pot_id=? AND item_id='insect_net' AND durability>0",
                             (plant["pot_id"],)).fetchone()
            if net:
                risk*=.55
        except (sqlite3.OperationalError,TypeError,KeyError):
            pass
    risk*=susceptibility_multiplier(species_id,issue_id)
    risk *= resistance_factor
    risk*=1+max(0.0,100-resilience)*.0035
    previous=conn.execute("SELECT COUNT(*) n FROM plant_issues WHERE plant_id=? AND issue_id=? AND status='resolved'",
                           (plant_id,issue_id)).fetchone()["n"]
    risk*=1+min(.6,int(previous)*.2)
    risk+=_transmission_pressure(conn,plant_id,issue_id,day,isolated)
    risk+=_debris_pressure(conn,plant_id,issue_id,day)
    if issue_id == "fungus_gnats" and plant:
        risk = sticky_trap_risk(conn, plant["pot_id"], timestamp, risk)
    protection=_prevention_strength(conn,plant_id,issue_id,timestamp)
    risk*=1-min(.85,protection)
    if isolated:
        risk*=.75
    return min(90.0,max(0.0,risk))


def advance_plant_health(conn, plant_id, age_hours, weather, water, soil_state, ventilation, health):
    """Daily deterministic progression, recurrence, prevention and nearby transmission."""
    day=int(age_hours//24)
    if day<=0 or age_hours%24!=0:
        return health
    timestamp=weather.get("timestamp") or datetime.now(timezone.utc).isoformat()
    try:
        plant=conn.execute("SELECT species_id,pot_id,COALESCE(is_isolated,0) AS isolated,COALESCE(resilience,100) AS resilience FROM plants WHERE id=?",(plant_id,)).fetchone()
        active=conn.execute("SELECT * FROM plant_issues WHERE plant_id=? AND status='active' ORDER BY id",(plant_id,)).fetchall()
    except (AttributeError, TypeError):
        return health
    active_ids={row["issue_id"] for row in active}
    for row in active:
        definition=ISSUES[row["issue_id"]]
        severity=min(100.0,float(row["severity"])+definition["progress"])
        health=max(0.0,health-definition["health_loss"]*(severity/40))
        conn.execute("UPDATE plant_issues SET severity=?,last_progress_day=? WHERE id=?",(severity,day,row["id"]))
    if len(active)>=2:
        return health
    candidates=[]
    trait = conn.execute("SELECT resistance FROM cultivars WHERE plant_id=?", (plant_id,)).fetchone()
    resistance_factor = 1 - trait[0] / 100 if trait else 1.0
    for issue_id in ISSUES:
        if issue_id in active_ids:
            continue
        risk=issue_risk(issue_id,weather,water,ventilation,soil_state,age_hours)
        risk=_adjusted_risk(conn,plant_id,issue_id,risk,plant,day,timestamp,resistance_factor)
        roll=((plant_id*37+day*53+sum(ord(ch) for ch in issue_id)*7)%100)
        if risk>=ISSUE_RISK_THRESHOLD and roll<risk:
            candidates.append((risk-roll,issue_id))
    if candidates:
        _,issue_id=max(candidates)
        conn.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
            VALUES(?,?,?,18,'active',?,?)""",(plant_id,issue_id,ISSUES[issue_id]["type"],day,day))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
            (timestamp,plant_id,"health_issue",f"发现{ISSUES[issue_id]['name']}；请检查症状并及时处理"))
    return health

