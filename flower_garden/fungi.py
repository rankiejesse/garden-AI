"""Ornamental culture state machine. All durations are measured in game hours."""
from datetime import timedelta
import math

from .environment import balcony_settings, environment_at
from .fungi_catalog import BOX, COVER_DAYS, DEVICES, FRESH_COVER, FRESH_HOURS, FUNGI, GROWTH_STAGES, WIDTH_CM, growth_preview


SCHEMA = """
CREATE TABLE IF NOT EXISTS fungus_boxes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, x REAL NOT NULL, y REAL NOT NULL,
 temperature REAL, humidity REAL, air REAL, light REAL, manual_until TEXT,
 moisture REAL NOT NULL DEFAULT 62
);
CREATE TABLE IF NOT EXISTS stored_fungus_covers (
 id INTEGER PRIMARY KEY, installed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fungus_devices (
 box_id INTEGER NOT NULL REFERENCES fungus_boxes(id) ON DELETE CASCADE, item_id TEXT NOT NULL,
 PRIMARY KEY(box_id,item_id)
);
CREATE TABLE IF NOT EXISTS fungus_bags (
 id INTEGER PRIMARY KEY AUTOINCREMENT, box_id INTEGER NOT NULL REFERENCES fungus_boxes(id) ON DELETE CASCADE,
 species TEXT NOT NULL, batch INTEGER NOT NULL DEFAULT 1, stage TEXT NOT NULL DEFAULT 'mycelium',
 progress REAL NOT NULL DEFAULT 0, contamination REAL NOT NULL DEFAULT 0, quality REAL NOT NULL DEFAULT 100,
 last_tick TEXT NOT NULL, started TEXT NOT NULL, ripe_at TEXT, yield_count INTEGER NOT NULL DEFAULT 0,
 cap_mm REAL NOT NULL DEFAULT 0, stem_mm REAL NOT NULL DEFAULT 0, form TEXT, glow INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS fungus_bags_box ON fungus_bags(box_id,id);
CREATE TABLE IF NOT EXISTS fungus_harvests (
 id INTEGER PRIMARY KEY AUTOINCREMENT, species TEXT NOT NULL, taken TEXT NOT NULL,
 quantity INTEGER NOT NULL CHECK(quantity>=0), quality REAL NOT NULL, cap_mm REAL NOT NULL,
 stem_mm REAL NOT NULL, form TEXT, glow INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS fungus_discoveries (
 species TEXT PRIMARY KEY, first_seen TEXT NOT NULL, cap_mm REAL NOT NULL, stem_mm REAL NOT NULL,
 best_yield INTEGER NOT NULL, glow INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS fungus_forms (
 species TEXT NOT NULL, form TEXT NOT NULL, PRIMARY KEY(species,form)
);
CREATE TABLE IF NOT EXISTS fungus_specimens (
 id INTEGER PRIMARY KEY AUTOINCREMENT, species TEXT NOT NULL, created_at TEXT NOT NULL,
 dedication TEXT NOT NULL, cap_mm REAL NOT NULL, stem_mm REAL NOT NULL, form TEXT, glow INTEGER NOT NULL,
 displayed INTEGER NOT NULL DEFAULT 0
);
"""

STAGES = {**GROWTH_STAGES,"ripe":"成熟",
          "spores":"散孢","decay":"衰败","rest":"复壮","spent":"养分耗尽","contaminated":"菌包报废"}
TERMINAL = {"spent","contaminated"}
DISPLAY = {"fruiting","ripe","spores","decay"}
GROWTH = tuple(GROWTH_STAGES)
FRIEND_MIST_CEILING = 72
FRIEND_MIST_POINTS = 8
STOCK_HOURS = 48
SETTINGS = {"temperature": (5,35), "humidity": (30,98), "air": (0,1), "light": (0,1)}
FORMS = {0:"双头菇", 1:"巨型菇", 2:"群生菇"}


def stamp(value):
    from .engine import parse_dt
    return parse_dt(value)


def overlaps(conn, x, y, width, *, exclude=None):
    # Existing test adapters and legacy uninitialized stores have no culture table.
    if not available(conn):
        return False
    return bool(conn.execute(
        "SELECT 1 FROM fungus_boxes WHERE stored=0 AND (? IS NULL OR id<>?) AND x<? AND x+?>? AND y<? AND y+?>?",
        (exclude,exclude,x+width,WIDTH_CM,x,y+width,WIDTH_CM,y),
    ).fetchone())


def available(conn):
    import sqlite3
    return isinstance(conn, sqlite3.Connection) and bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='fungus_boxes'").fetchone())


def total_load(conn):
    from .loads import box_weight
    return sum(box_weight(conn, row[0]) for row in conn.execute(
        "SELECT id FROM fungus_boxes WHERE stored=0")) if available(conn) else 0


def devices(conn, box_id):
    return [row[0] for row in conn.execute(
        "SELECT item_id FROM fungus_devices WHERE box_id=? ORDER BY item_id", (box_id,))]


def environment(box, installed, tick, weather):
    inside = {"temperature":18+(weather["temperature"]-18)*.62,
              "humidity":max(35,min(94,71+(weather["humidity"]-58)*.55)),
              "light":.08+weather["light"]*.62, "air":weather["wind_factor"]}
    manual = box["manual_until"] and tick < stamp(box["manual_until"])
    midpoint = {"temperature":19, "humidity":79, "air":.54, "light":.20}
    for control in SETTINGS:
        target = box[control]
        automatic = any(DEVICES[item][2] == control for item in installed)
        if automatic:
            desired = midpoint[control] if target is None else target
            if control == "humidity":
                inside[control] = max(inside[control], desired-.5)
            elif control == "light":
                inside[control] = min(inside[control], desired+.01)
            else:
                correction = 14 if control == "temperature" else .65
                inside[control] += max(-correction,min(correction,desired-inside[control]))
        elif manual and target is not None:
            inside[control] = inside[control]*.25+target*.75
    return inside


def suitability(spec, env, moisture):
    tolerances = {"temperature":9,"humidity":25,"light":.7,"air":.65}
    gaps = []
    for key, limit in tolerances.items():
        low, high = getattr(spec,key)
        gaps.append(max(0,low-env[key],env[key]-high)/limit)
    penalty = max(gaps)+.28*sum(gaps)
    penalty += max(0,40-moisture,moisture-84)/28
    return max(0, 1-penalty)


def next_contamination(current, factor, moisture, airflow):
    infection = max(0,.57-factor)*3 + max(0,moisture-87)*.22 + max(0,.29-airflow)*7
    return max(0,current+infection-(.12 if factor>=.85 else 0))


def _bloom(conn, bag, spec, tick):
    from . import festival
    roll = (bag["id"]*53+bag["batch"]*97+len(bag["species"])*19)%127
    form = FORMS.get(roll) if bag["quality"] >= 87 else None
    scale = (.65+bag["quality"]*.0035)*(1.18 if form=="巨型菇" else 1)
    bag.update(stage="ripe",progress=0,ripe_at=tick.isoformat(),form=form,
               festival_hours=festival.FUNGUS_HOURS if festival.active(tick) else 0,
               cap_mm=round(spec.size_mm[0]*scale,1),stem_mm=round(spec.size_mm[1]*scale,1),
               glow=round(bag["quality"]*.75) if bag["species"]=="glow_mycena" else 0,
               yield_count=max(1,round(spec.yields[bag["batch"]-1]*bag["quality"]/100)))
    conn.execute("""INSERT INTO fungus_discoveries VALUES(?,?,?,?,?,?)
        ON CONFLICT(species) DO UPDATE SET cap_mm=max(cap_mm,excluded.cap_mm),
        stem_mm=max(stem_mm,excluded.stem_mm),best_yield=max(best_yield,excluded.best_yield),glow=max(glow,excluded.glow)""",
        (bag["species"],tick.isoformat(),bag["cap_mm"],bag["stem_mm"],bag["yield_count"],bag["glow"]))
    if form:
        conn.execute("INSERT OR IGNORE INTO fungus_forms VALUES(?,?)",(bag["species"],form))


def finish_batch(bag):
    bag["picked"] = 0
    bag["fresh_until"] = None
    if bag["batch"] >= 3:
        bag.update(stage="spent",yield_count=0)
    else:
        bag.update(stage="rest",progress=0,yield_count=0,ripe_at=None)


def normal_deadline(bag,spec):
    return stamp(bag["ripe_at"])+timedelta(hours=spec.window+bag["festival_hours"])


def freshness_deadline(bag,spec,installed_at=None,mounted_at=None):
    normal=normal_deadline(bag,spec)
    if bag["fresh_until"]:
        return stamp(bag["fresh_until"])
    if installed_at and bag["stage"]=="ripe":
        installed=stamp(installed_at)
        expires=installed+timedelta(days=COVER_DAYS)
        if stamp(mounted_at or installed_at)<=normal<expires:
            return min(normal+timedelta(hours=FRESH_HOURS),expires)
    return normal


def _hour(conn, bag, spec, tick, env, moisture, cover=None, mounted=None):
    stage = bag["stage"]
    if stage in {"ripe","spores","decay"}:
        normal=normal_deadline(bag,spec)
        deadline=freshness_deadline(bag,spec,cover,mounted)
        if tick>=normal and deadline>normal:
            bag["fresh_until"]=deadline.isoformat()
        age = (tick-deadline).total_seconds()/3600
        if age >= 24:
            finish_batch(bag)
        elif age >= 12:
            bag["stage"] = "decay"
        elif age >= 0:
            bag["stage"] = "spores"
        return
    if stage == "rest":
        bag["progress"] += 1
        if bag["progress"] >= 12:
            bag.update(stage="primordia",batch=bag["batch"]+1,progress=0,
                       quality=min(100,bag["quality"]+14),contamination=max(0,bag["contamination"]-10))
        return
    factor = suitability(spec, env, moisture)
    bag["contamination"] = next_contamination(bag["contamination"],factor,moisture,env["air"])
    if bag["contamination"] >= 100 or tick-stamp(bag["started"]) >= timedelta(days=30):
        bag.update(stage="contaminated",yield_count=0)
        return
    bag["quality"] = min(100,max(32,bag["quality"]+(factor-.78)*.45))
    index = GROWTH.index(stage)
    bag["progress"] += factor if factor >= .3 else 0
    if bag["progress"] >= spec.hours[index]:
        if index == 2:
            _bloom(conn,bag,spec,tick)
        else:
            bag.update(stage=GROWTH[index+1],progress=0)


def advance(conn, now):
    if not available(conn):
        return
    cache = {}
    for row in conn.execute("SELECT * FROM fungus_bags WHERE stage NOT IN ('spent','contaminated')").fetchall():
        bag = dict(row)
        box = conn.execute("SELECT * FROM fungus_boxes WHERE id=?",(bag["box_id"],)).fetchone()
        installed = devices(conn,bag["box_id"])
        moisture = box["moisture"]
        tick = stamp(bag["last_tick"])
        if tick+timedelta(hours=1)>now:
            continue
        spec = FUNGI[bag["species"]]
        while tick+timedelta(hours=1)<=now and bag["stage"] not in TERMINAL:
            tick += timedelta(hours=1)
            if box["stored"]:
                if bag["stage"] not in {"ripe","spores","decay"}:
                    tick = now
                    break
                _hour(conn,bag,spec,tick,None,moisture,box["cover_installed_at"],box["cover_mounted_at"])
                continue
            weather = cache.get(tick)
            if weather is None:
                weather = cache[tick] = environment_at(tick,conn)
            env = environment(box,installed,tick,weather)
            moisture = max(0,moisture-max(.07,(94-env["humidity"])*.013))
            if "fungus_humidifier" in installed and moisture < 65:
                moisture = min(65,moisture+.5)
            _hour(conn,bag,spec,tick,env,moisture,box["cover_installed_at"],box["cover_mounted_at"])
        bag["last_tick"] = tick.isoformat()
        conn.execute("""UPDATE fungus_bags SET batch=:batch,stage=:stage,progress=:progress,
          contamination=:contamination,quality=:quality,last_tick=:last_tick,ripe_at=:ripe_at,
          yield_count=:yield_count,picked=:picked,cap_mm=:cap_mm,stem_mm=:stem_mm,form=:form,glow=:glow,
          fresh_until=:fresh_until,festival_hours=:festival_hours WHERE id=:id""",bag)
        conn.execute("UPDATE fungus_boxes SET moisture=? WHERE id=?",(moisture,bag["box_id"]))


def last_bag(conn, box_id):
    return conn.execute("SELECT * FROM fungus_bags WHERE box_id=? ORDER BY id DESC LIMIT 1",(box_id,)).fetchone()


def available_harvest(bag, now):
    if not bag or bag["stage"] not in {"ripe","spores"}:
        return 0,0
    spec = FUNGI[bag["species"]]
    age = (now-freshness_deadline(bag,spec)).total_seconds()/3600
    if age >= 12:
        return 0,0
    loss = max(0,age)
    qty = max(1,math.floor(bag["yield_count"]*(1-loss*.055)+1e-9))
    return max(0,qty-bag["picked"]),round(max(10,bag["quality"]-loss*4),2)


def add_harvest(c, bag, now, quantity, quality):
    return c.execute("""INSERT INTO fungus_harvests(species,taken,quantity,quality,cap_mm,stem_mm,form,glow)
        VALUES(?,?,?,?,?,?,?,?)""",(bag["species"],now.isoformat(),quantity,quality,
                                     bag["cap_mm"],bag["stem_mm"],bag["form"],bag["glow"])).lastrowid


def boxes(conn, now, *, public=False, box_id=None, stored=False, friend_care=False):
    result = []
    for box in conn.execute("SELECT * FROM fungus_boxes WHERE stored=? AND (? IS NULL OR id=?) ORDER BY id",
                            (int(stored),box_id,box_id)):
        row = {"box_id":box["id"],"x_cm":box["x"],"y_cm":box["y"],"stage":"empty","stage_label":"空箱"}
        bag = last_bag(conn,box["id"])
        if friend_care and bag:
            row.update(moisture=round(box["moisture"],2),
                       can_mist=bag["stage"] in GROWTH and box["moisture"]<FRIEND_MIST_CEILING,
                       friend_mist_ceiling=FRIEND_MIST_CEILING)
        if bag:
            spec = FUNGI[bag["species"]]
            row.update(species=bag["species"],name=spec.name,stage=bag["stage"],stage_label=STAGES[bag["stage"]],batch=bag["batch"])
            row["harvestable"] = available_harvest(bag,now)[0] if not stored else 0
            if bag["stage"] in DISPLAY:
                row.update(cap_mm=bag["cap_mm"],stem_mm=bag["stem_mm"],form=bag["form"],glow=bag["glow"])
                if bag["stage"]=="fruiting":
                    fraction = .25+.72*bag["progress"]/spec.hours[2]
                    row.update(cap_mm=round(spec.size_mm[0]*fraction,1),stem_mm=round(spec.size_mm[1]*fraction,1))
            if not public:
                row.update(quality=round(bag["quality"],2),contamination=round(bag["contamination"],2),
                           yield_count=bag["yield_count"],last_tick=bag["last_tick"])
                if bag["ripe_at"] and bag["stage"] in {"ripe","spores","decay"}:
                    normal=normal_deadline(bag,spec)
                    deadline=freshness_deadline(bag,spec,box["cover_installed_at"],box["cover_mounted_at"])
                    row.update(best_until=deadline.isoformat(),
                               harvest_until=(deadline+timedelta(hours=12)).isoformat(),
                               harvest_remaining_hours=round(max(0,(deadline+timedelta(hours=12)-now).total_seconds()/3600),2),
                               preserving=normal<=now<deadline,
                               preservation_label="正在保鲜" if normal<=now<deadline else "未在保鲜")
        if not public:
            from . import loads
            row.update(weight_kg=round(loads.box_weight(conn,box["id"]),3),stored=bool(box["stored"]))
            installed = devices(conn,box["id"])
            env = environment(box,installed,now,environment_at(now,conn))
            row["warnings"]=[]
            if bag:
                fit=suitability(spec,env,box["moisture"])
                warning=None
                if not stored and bag["stage"] in GROWTH and next_contamination(0,fit,box["moisture"],env["air"])>0:
                    warning=("存在菌菇污染风险","当前环境或基质状态会增加污染","检查菌种适宜环境、通风及基质水分")
                elif bag["stage"]=="contaminated":
                    warning=("菌包已报废","菌包已达到报废条件","清理旧菌包，检查环境后再更换")
                elif bag["stage"] in {"ripe","spores","decay"}:
                    warning=("留意采收期限","成熟菌菇过了最佳窗口会衰败，收纳亦会继续老化","有可采数量时，在窗口内安排采收")
                if warning:
                    message,reason,advice=warning
                    row["warnings"].append(dict(message=message,reason=reason,advice=advice,topic="handbook_fungi"))
            row.update(devices=installed,moisture=round(box["moisture"],1),manual_until=box["manual_until"],
                       targets={key:box[key] for key in SETTINGS})
            if box["cover_installed_at"]:
                expires=stamp(box["cover_installed_at"])+timedelta(days=COVER_DAYS)
                row["fresh_cover"]={"expires":expires.isoformat(),
                                    "remaining_hours":round(max(0,(expires-now).total_seconds()/3600),2),
                                    "status_label":"有效" if expires>now else "已过期"}
            if "fungus_meter" in installed:
                row["readings"] = {key:round(value,2) for key,value in env.items()}
                if bag:
                    row["suitability"] = round(suitability(FUNGI[bag["species"]],env,box["moisture"]),2)
        result.append(row)
    return result


def mist(conn, box_id, humidity_points, ceiling=80):
    box = conn.execute("SELECT moisture FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone()
    if not box:
        return None
    value = max(box[0], min(ceiling,box[0]+humidity_points))
    conn.execute("UPDATE fungus_boxes SET moisture=? WHERE id=?",(value,box_id))
    return round(value,2)


def _consume(c,item):
    return bool(c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=? AND quantity>=1",(item,)).rowcount)


def return_cover(c,installed,now):
    if installed and now<stamp(installed)+timedelta(days=COVER_DAYS):
        c.execute("INSERT INTO stored_fungus_covers(installed_at) VALUES(?)",(installed,))
        _refund(c,FRESH_COVER)
        return True
    return False


def consume_cover(c,now):
    # Prefer the oldest reusable cover, leaving a new one unopened where possible.
    cutoff=(now-timedelta(days=COVER_DAYS)).isoformat()
    expired=c.execute("DELETE FROM stored_fungus_covers WHERE installed_at<=?",(cutoff,)).rowcount
    if expired:
        c.execute("UPDATE inventory SET quantity=max(0,quantity-?) WHERE item_id=?",(expired,FRESH_COVER))
    if not _consume(c,FRESH_COVER):
        return None
    row=c.execute("SELECT * FROM stored_fungus_covers ORDER BY installed_at,id LIMIT 1").fetchone()
    if row:
        c.execute("DELETE FROM stored_fungus_covers WHERE id=?",(row["id"],))
    return row["installed_at"] if row else now.isoformat()


def _refund(c,item):
    c.execute("INSERT INTO inventory VALUES(?,1) ON CONFLICT(item_id) DO UPDATE SET quantity=quantity+1",(item,))


def _error(message):
    return {"ok":False,"error":message}


def _placement(c,x,y,*,weight=3,exclude=None):
    from .bees import overlaps_hive
    from . import loads
    from .facilities import settle
    from .engine import now_utc
    settle(c,now_utc())
    settings = balcony_settings(c)
    side = (settings["floor_area_m2"]*10000)**.5
    if not all(math.isfinite(v) and 0 <= v <= side-WIDTH_CM for v in (x,y)):
        return False
    if overlaps(c,x,y,WIDTH_CM,exclude=exclude) or overlaps_hive(c,x,y,WIDTH_CM):
        return False
    for p in c.execute("SELECT x_cm,y_cm,footprint_cm2 FROM pots WHERE id>0 AND stored=0 AND hang_height_cm<100"):
        width = p["footprint_cm2"]**.5
        if p["x_cm"]<x+WIDTH_CM and p["x_cm"]+width>x and p["y_cm"]<y+WIDTH_CM and p["y_cm"]+width>y:
            return False
    return loads.check(c,weight) is None


def register(mcp, connect, clock, ledger):
    from . import loads

    @mcp.tool()
    def store_fungus_box(box_id: int) -> dict:
        """收纳整箱，保留设备、菌包与污染。暂停未成熟生长，已成熟批次继续老化，收纳时不能采收。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            advance(c,clock())
            if not c.execute("UPDATE fungus_boxes SET stored=1 WHERE id=? AND stored=0",(box_id,)).rowcount:
                return _error("找不到已摆放的培养箱")
            return {"ok":True,"box_id":box_id}

    @mcp.tool()
    def place_stored_fungus_box(box_id: int, x_cm: float, y_cm: float) -> dict:
        """将收纳的培养箱放回阳台，按箱内菌包和设备的实际重量校验。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM fungus_boxes WHERE id=? AND stored=1",(box_id,)).fetchone():
                return _error("找不到已收纳的培养箱")
            weight = loads.box_weight(c,box_id)
            error = loads.new_placement_error(c,weight)
            if error:
                return error
            if not _placement(c,x_cm,y_cm,weight=weight):
                return _error("培养箱需要40×40厘米合法空地")
            advance(c,clock())
            c.execute("""UPDATE fungus_bags SET last_tick=? WHERE box_id=?
                AND stage IN ('mycelium','primordia','fruiting','rest')""",(clock().isoformat(),box_id))
            c.execute("UPDATE fungus_boxes SET stored=0,x=?,y=? WHERE id=?",(x_cm,y_cm,box_id))
            return {"ok":True,"box_id":box_id}

    @mcp.tool()
    def move_fungus_box(box_id: int, x_cm: float, y_cm: float) -> dict:
        """移动已摆放的培养箱，可从超额场地搬回合法空地。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if not _placement(c,x_cm,y_cm,weight=0,exclude=box_id):
                return _error("培养箱需要40×40厘米合法空地")
            if not c.execute("UPDATE fungus_boxes SET x=?,y=? WHERE id=? AND stored=0",(x_cm,y_cm,box_id)).rowcount:
                return _error("找不到已摆放的培养箱")
            return {"ok":True,"box_id":box_id}

    @mcp.tool()
    def list_stored_fungus_boxes() -> dict:
        """查询已收纳的培养箱及保存的菌包状态。"""
        with connect() as c:
            advance(c,clock())
            return {"ok":True,"boxes":boxes(c,clock(),stored=True)}

    @mcp.tool()
    def get_fungus_catalog() -> dict:
        """观赏菌菇的游戏培养条件、理想生长耗时（花历小时）、采收窗口和售价。"""
        from dataclasses import asdict
        return {"ok":True,"species":[{"species_id":key,**asdict(spec),"growth_preview":growth_preview(key)} for key,spec in FUNGI.items()],
                "storage_hours":STOCK_HOURS,"rest_hours":12,"batches_per_bag":3}

    @mcp.tool()
    def create_fungus_box(x_cm: float, y_cm: float) -> dict:
        """消耗一个已购买的观赏菌菇培养箱，部署到40×40厘米空位。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            error = loads.new_placement_error(c,loads.weight(BOX))
            if error:
                return error
            if not _placement(c,x_cm,y_cm):
                return _error("培养箱需要40×40厘米空地，且不能超出阳台承重")
            if not _consume(c,BOX):
                return _error("请先购买培养箱")
            box = c.execute("INSERT INTO fungus_boxes(x,y) VALUES(?,?)",(x_cm,y_cm)).lastrowid
            return {"ok":True,"box_id":box}

    @mcp.tool()
    def remove_fungus_box(box_id: int) -> dict:
        """回收空箱或耗尽的培养箱及设备，低温保鲜罩沿用原有效期。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now=clock()
            advance(c,now)
            bag = last_bag(c,box_id)
            if bag and bag["stage"] not in TERMINAL:
                return _error("箱内仍有活跃菌包")
            installed = devices(c,box_id)
            box=c.execute("SELECT cover_installed_at FROM fungus_boxes WHERE id=?",(box_id,)).fetchone()
            if not c.execute("DELETE FROM fungus_boxes WHERE id=?",(box_id,)).rowcount:
                return _error("找不到培养箱")
            recovered=[BOX,*(item for item in installed if item!=FRESH_COVER)]
            for item in recovered:
                _refund(c,item)
            if FRESH_COVER in installed and return_cover(c,box["cover_installed_at"],now):
                recovered.append(FRESH_COVER)
            return {"ok":True,"recovered":recovered}

    @mcp.tool()
    def load_fungus_bag(box_id: int, species_id: str) -> dict:
        """将购买的菌包装入空箱，或替换耗尽/报废的菌包。"""
        if species_id not in FUNGI:
            return _error("未知菌菇物种")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            advance(c,now)
            if not c.execute("SELECT 1 FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone():
                return _error("找不到培养箱")
            bag = last_bag(c,box_id)
            if bag and bag["stage"] not in TERMINAL:
                return _error("已有活跃菌包")
            error = loads.planting_error(c,box_id,"boxes") or loads.check(c,0 if bag else loads.BAG_KG)
            if error:
                return error
            if not _consume(c,f"fungus_bag_{species_id}"):
                return _error("没有该品种的菌包")
            c.execute("UPDATE fungus_boxes SET moisture=62 WHERE id=?",(box_id,))
            bag_id = c.execute("INSERT INTO fungus_bags(box_id,species,last_tick,started) VALUES(?,?,?,?)",
                               (box_id,species_id,now.isoformat(),now.isoformat())).lastrowid
            return {"ok":True,"bag_id":bag_id,"stage":"mycelium"}

    @mcp.tool()
    def discard_fungus_bag(box_id: int, confirm: bool = False) -> dict:
        """确认后清理当前菌包，不返还菌包或未采收的菌菇。"""
        if not confirm:
            return _error("清理会永久丢弃菌包、未采收菌菇及剩余批次；确认后请传入 confirm=True")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            advance(c,clock())
            bag = last_bag(c,box_id)
            if not bag:
                return _error("没有可清理的菌包")
            c.execute("DELETE FROM fungus_bags WHERE box_id=?",(box_id,))
            return {"ok":True}

    @mcp.tool()
    def install_fungus_device(box_id: int, item_id: str) -> dict:
        """安装菌菇设备，每箱同种限一件。低温保鲜罩有效60花历日，到期用新件更换。"""
        if item_id not in DEVICES:
            return _error("这不是菌菇箱设备")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            box=c.execute("SELECT * FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone()
            if not box:
                return _error("找不到培养箱")
            now=clock()
            installed=item_id in devices(c,box_id)
            replacing=(item_id==FRESH_COVER and installed and box["cover_installed_at"]
                       and now>=stamp(box["cover_installed_at"])+timedelta(days=COVER_DAYS))
            if installed and not replacing:
                return _error("已经安装同种设备")
            error = loads.check(c,0 if replacing else loads.weight(item_id))
            if error:
                return error
            advance(c,now)
            cover_started=None
            if item_id==FRESH_COVER:
                cover_started=consume_cover(c,now)
                if cover_started is None:
                    return _error("没有尚在有效期内或未启用的保鲜罩")
            elif not _consume(c,item_id):
                return _error("设备库存不足")
            if not replacing:
                c.execute("INSERT INTO fungus_devices VALUES(?,?)",(box_id,item_id))
            if item_id==FRESH_COVER:
                c.execute("UPDATE fungus_boxes SET cover_installed_at=?,cover_mounted_at=? WHERE id=?",
                          (cover_started,now.isoformat(),box_id))
            return {"ok":True,"device":item_id}

    @mcp.tool()
    def remove_fungus_device(box_id: int, item_id: str) -> dict:
        """拆回设备并补算旧环境，未到期的低温保鲜罩返还库存并继续计时。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now=clock()
            advance(c,now)
            box=c.execute("SELECT cover_installed_at FROM fungus_boxes WHERE id=?",(box_id,)).fetchone()
            if not c.execute("DELETE FROM fungus_devices WHERE box_id=? AND item_id=?",(box_id,item_id)).rowcount:
                return _error("该设备未安装")
            if item_id==FRESH_COVER:
                return_cover(c,box["cover_installed_at"],now)
                c.execute("UPDATE fungus_boxes SET cover_installed_at=NULL,cover_mounted_at=NULL WHERE id=?",(box_id,))
                c.execute("""UPDATE fungus_bags SET fresh_until=?,stage='spores' WHERE box_id=? AND stage='ripe'
                    AND fresh_until>?""",(now.isoformat(),box_id,now.isoformat()))
            else:
                _refund(c,item_id)
            return {"ok":True,"device":item_id}

    @mcp.tool()
    def configure_fungus_box(box_id: int, temperature: float | None = None, humidity: float | None = None,
                            air: float | None = None, light: float | None = None) -> dict:
        """手调温度、湿度、通风或光照。没有对应设备时影响12游戏小时；装有设备时作为长期目标。"""
        targets = {key:value for key,value in dict(temperature=temperature,humidity=humidity,air=air,light=light).items()
                   if value is not None}
        if not targets or any(not SETTINGS[key][0]<=value<=SETTINGS[key][1] for key,value in targets.items()):
            return _error("至少指定一项有效设置；温度5～35，湿度30～98，光照与通风0～1")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            advance(c,now)
            until = (now+timedelta(hours=12)).isoformat()
            columns = ",".join(f"{key}=?" for key in targets)
            if not c.execute(f"UPDATE fungus_boxes SET {columns},manual_until=? WHERE id=? AND stored=0",
                             (*targets.values(),until,box_id)).rowcount:
                return _error("找不到培养箱")
            return {"ok":True,"box":boxes(c,now,box_id=box_id)[0]}

    @mcp.tool()
    def mist_fungus_box(box_id: int, humidity_points: float = 10) -> dict:
        """手动给培养基质少量补水。单次最多提高20点，超过适宜含水会增加污染风险。"""
        if not 0 < humidity_points <= 20:
            return _error("补水量须在0～20之间")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            advance(c,clock())
            moisture = mist(c,box_id,humidity_points,ceiling=100)
            return _error("找不到培养箱") if moisture is None else {"ok":True,"moisture":moisture}

    @mcp.tool()
    def get_fungus_box(box_id: int | None = None) -> dict:
        """补算离线菌菇并查看培养箱、设备、采收窗口和收获库存。温湿度计提供精确读数。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            advance(c,now)
            result = boxes(c,now,box_id=box_id)
            if box_id is not None and not result:
                return _error("找不到培养箱")
            stock = []
            for row in c.execute("SELECT * FROM fungus_harvests WHERE quantity>0 ORDER BY id"):
                stock.append({**dict(row),"sellable": now-stamp(row["taken"])<timedelta(hours=STOCK_HOURS)})
            capacity=loads.settled_status(c)
            for box in result:
                box["overflow"]=box["box_id"] in capacity["overflow_boxes"]
            covers=[]
            for row in c.execute("SELECT installed_at FROM stored_fungus_covers ORDER BY installed_at,id"):
                expiry=stamp(row["installed_at"])+timedelta(days=COVER_DAYS)
                if expiry>now:
                    covers.append({"expires":expiry.isoformat(),
                                   "remaining_hours":round((expiry-now).total_seconds()/3600,2),
                                   "status_label":"已拆下，继续计时"})
            return {"ok":True,"boxes":result,"harvests":stock,"stored_fresh_covers":covers}

    @mcp.tool()
    def harvest_fungi(box_id: int) -> dict:
        """采收成熟菌菇。散孢后品质和数量逐小时下降，衰败后无法采收。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            advance(c,now)
            if not c.execute("SELECT 1 FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone():
                return _error("请先摆放培养箱")
            bag = last_bag(c,box_id)
            if not bag or bag["stage"] not in {"ripe","spores"}:
                return _error("该箱没有可采的成熟菌菇，或已错过采收")
            qty, score = available_harvest(bag,now)
            if not qty:
                return _error("这批菌菇已无可采收数量")
            lot = add_harvest(c,bag,now,qty,score)
            updated = dict(bag)
            finish_batch(updated)
            c.execute("UPDATE fungus_bags SET stage=?,progress=0,yield_count=0,picked=0,fresh_until=NULL,last_tick=? WHERE id=?",
                      (updated["stage"],now.isoformat(),bag["id"]))
            return {"ok":True,"harvest_id":lot,"quantity":qty,"quality":score,"next_stage":updated["stage"]}

    @mcp.tool()
    def quote_fungi(harvest_id:int, quantity:int=1)->dict:
        """预估整批菌菇收益，考虑当前品质、鲜度及市场供需。"""
        from .engine import market_quote
        with connect() as c:
            row=c.execute("SELECT * FROM fungus_harvests WHERE id=?",(harvest_id,)).fetchone()
            if not row or not 1<=quantity<=row["quantity"]:
                return _error("数量无效或库存不足")
            elapsed=(clock()-stamp(row["taken"])).total_seconds()/3600
            if elapsed>=STOCK_HOURS:
                return _error("菌菇已过出售期限")
            base=sale_unit(FUNGI[row["species"]],row["quality"],elapsed)
            return {"ok":True,"estimated_revenue":market_quote("fungus:"+row["species"],base,quantity,c)}

    @mcp.tool()
    def sell_fungi(harvest_id: int, quantity: int = 1) -> dict:
        """直接出售观赏菌菇。采后48游戏小时内可卖，花币计入原交易流水。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            row = c.execute("SELECT * FROM fungus_harvests WHERE id=?",(harvest_id,)).fetchone()
            if not row or not 1 <= quantity <= row["quantity"]:
                return _error("数量无效或库存不足")
            elapsed = (now-stamp(row["taken"])).total_seconds()/3600
            if elapsed >= STOCK_HOURS:
                return _error("菌菇已过出售期限")
            from .engine import market_quote, record_local_sale
            base = sale_unit(FUNGI[row["species"]],row["quality"],elapsed)
            item = "fungus:"+row["species"]
            unit = market_quote(item,base,conn=c)
            revenue = market_quote(item,base,quantity,c)
            record_local_sale(c,item,quantity,now)
            c.execute("UPDATE fungus_harvests SET quantity=quantity-? WHERE id=?",(quantity,harvest_id))
            balance = ledger(c,"fungus_sale",f"出售观赏{FUNGI[row['species']].name} × {quantity}",revenue)
            return {"ok":True,"unit_price":unit,"revenue":revenue,"balance":balance,
                    "species_id":row["species"],"quantity":quantity}

    @mcp.tool()
    def preserve_fungus(harvest_id: int, dedication: str = "") -> dict:
        """消耗收获中的一个菌菇，制作带寄语的永久观赏标本。"""
        if len(dedication) > 500:
            return _error("寄语最多500字")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            row = c.execute("SELECT * FROM fungus_harvests WHERE id=? AND quantity>0",(harvest_id,)).fetchone()
            if not row or now-stamp(row["taken"]) >= timedelta(hours=STOCK_HOURS):
                return _error("没有可制作标本的新鲜菌菇")
            c.execute("UPDATE fungus_harvests SET quantity=quantity-1 WHERE id=?",(harvest_id,))
            specimen = c.execute("""INSERT INTO fungus_specimens(species,created_at,dedication,cap_mm,stem_mm,form,glow)
                VALUES(?,?,?,?,?,?,?)""",(row["species"],now.isoformat(),dedication,row["cap_mm"],row["stem_mm"],
                                             row["form"],row["glow"])).lastrowid
            return {"ok":True,"specimen_id":specimen}

    @mcp.tool()
    def list_fungus_specimens() -> dict:
        """查看自己的菌菇标本、实际尺寸和寄语。"""
        with connect() as c:
            return {"ok":True,"specimens":[dict(row) for row in c.execute("SELECT * FROM fungus_specimens ORDER BY id")]}

    @mcp.tool()
    def display_fungus_specimen(specimen_id: int, displayed: bool = True) -> dict:
        """在自己的阳台陈列或收起菌菇标本。"""
        with connect() as c:
            changed=c.execute("UPDATE fungus_specimens SET displayed=? WHERE id=?",(int(displayed),specimen_id))
            return {"ok":bool(changed.rowcount),"displayed":displayed}

    @mcp.tool()
    def get_fungus_collection() -> dict:
        """查看菌菇物种发现、尺寸、单批产量和发光纪录。尚未出现的稀有形态以未知表示。"""
        with connect() as c:
            return {"ok":True,**collection(c)}


def sale_unit(spec, quality, elapsed=0):
    return round(spec.price*(.42+.58*quality/100)*max(.4,1-elapsed*.012),2)


def collection(c):
    records = []
    if not available(c):
        return {"discovered": 0, "total": len(FUNGI), "records": records}
    for row in c.execute("SELECT * FROM fungus_discoveries ORDER BY first_seen,species"):
        record = dict(row)
        forms = [r[0] for r in c.execute("SELECT form FROM fungus_forms WHERE species=? ORDER BY form",(row["species"],))]
        records.append({**record,"name":FUNGI[row["species"]].name,"forms":forms,
                        "unknown_forms":max(0,len(FORMS)-len(forms))})
    return {"discovered":len(records),"total":len(FUNGI),"records":records}
