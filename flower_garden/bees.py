"""Game-clock honeybee husbandry and spoiler-free one-use color wishes."""
from datetime import timedelta
from random import Random
import sqlite3
import math
import json

HIVE_WIDTH_CM = 40
HIVE_ITEM = {"name":"蜂箱（含蜂王与首群蜜蜂）","kind":"beehive","price":120,"unit":"个",
             "footprint_cm2":HIVE_WIDTH_CM**2}
QUEEN_ITEM = {"name":"蜂王（重建蜂群）","kind":"bee_queen","price":40,"unit":"只"}
SUGAR_ITEM = {"name":"养蜂糖（5游戏日）","kind":"bee_sugar","price":6,"unit":"份"}
FOOD_HOURS = 5 * 24
SUGAR_MAX_HOURS = 30 * 24
HONEY_HOURS = 120
CAPTURE_CHANCE = .30
QUEEN_GIVEN_CAPTURE = .10
HONEY_DOMINANCE = .70
WISH_BONUS = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS bee_stock (
 id INTEGER PRIMARY KEY CHECK(id=1),
 wild_bees INTEGER NOT NULL DEFAULT 0 CHECK(wild_bees>=0),
 raised_bees INTEGER NOT NULL DEFAULT 0 CHECK(raised_bees>=0),
 capture_attempts INTEGER NOT NULL DEFAULT 0,
 last_capture_at TEXT
);
CREATE TABLE IF NOT EXISTS bee_hive (
 id INTEGER PRIMARY KEY CHECK(id=1),
 active INTEGER NOT NULL CHECK(active IN (0,1)),
 installed_at TEXT NOT NULL, last_checked_at TEXT NOT NULL,
 sugar_until TEXT, fed_hours INTEGER NOT NULL DEFAULT 0,
 departed_at TEXT, produced_total INTEGER NOT NULL DEFAULT 0,
 x_cm REAL, y_cm REAL, honey_hours REAL NOT NULL DEFAULT 0,
 nectar_mix TEXT NOT NULL DEFAULT '{}', honey_produced_total INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bee_honey_stock (
 honey_type TEXT PRIMARY KEY, quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity>=0),
 produced_total INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bee_wishes (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id),
 color_code INTEGER NOT NULL CHECK(color_code>0),
 target_color TEXT NOT NULL,
 used_at TEXT NOT NULL,
 source TEXT NOT NULL CHECK(source IN ('wild','raised'))
);
CREATE TABLE IF NOT EXISTS bee_festival_wishes (
 plant_id INTEGER PRIMARY KEY REFERENCES bee_wishes(plant_id),
 bonus REAL NOT NULL
);
"""

def available(conn):
    return isinstance(conn,sqlite3.Connection) and bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='bee_hive'").fetchone())

def active_hive(conn):
    return available(conn) and conn.execute(
        "SELECT * FROM bee_hive WHERE id=1 AND active=1 AND stored=0 AND x_cm IS NOT NULL AND y_cm IS NOT NULL").fetchone()


def sugar_feed_capacity(now, until):
    remaining = max(timedelta(), until-now) if until else timedelta()
    return max(0, (timedelta(hours=SUGAR_MAX_HOURS)-remaining)//timedelta(hours=FOOD_HOURS))


def renew_sugar(conn, now, quantity, *, stock_conn=None):
    from .engine import advance_garden, parse_dt

    if type(quantity) is not int or quantity < 1:
        return {"ok":False,"error":"喂糖份数须为正整数"}
    advance_garden(conn, now)
    hive = active_hive(conn)
    if not hive:
        return {"ok":False,"error":"无活跃蜂群；先安装或重新引入"}
    until = parse_dt(hive["sugar_until"]) if hive["sugar_until"] else None
    capacity = sugar_feed_capacity(now, until)
    if quantity > capacity:
        return {"ok":False,"error":f"最多储备30花历日的糖，目前最多可续{capacity}份",
                "sugar_feed_capacity":capacity}
    source = conn if stock_conn is None else stock_conn
    used = source.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id='bee_sugar' AND quantity>=?",
                          (quantity, quantity)).rowcount
    if not used:
        return {"ok":False,"error":"糖库存不足，请先购买养蜂糖"}
    expiry = (max(now, until) if until else now) + timedelta(hours=FOOD_HOURS*quantity)
    conn.execute("UPDATE bee_hive SET sugar_until=? WHERE id=1",(expiry.isoformat(),))
    return {"ok":True,"sugar_used":quantity,"sugar_until":expiry.isoformat(),
            "sugar_feed_capacity":sugar_feed_capacity(now, expiry)}


def hive_position(conn):
    if not available(conn):return None
    h=conn.execute("SELECT x_cm,y_cm FROM bee_hive WHERE id=1 AND stored=0").fetchone()
    if not h or h["x_cm"] is None or h["y_cm"] is None:return None
    return float(h["x_cm"]),float(h["y_cm"])


def _overlaps(x,y,width,other_x,other_y,other_width):
    return not (x+width<=other_x or other_x+other_width<=x or
                y+width<=other_y or other_y+other_width<=y)


def overlaps_hive(conn,x,y,width):
    location=hive_position(conn)
    return location is not None and _overlaps(x,y,width,*location,HIVE_WIDTH_CM)


def choose_hive_position(conn,x=None,y=None):
    """Explicit placement or deterministic first free rectangle. Ignores old hive position when moving."""
    from .environment import balcony_settings
    from . import fungi
    side=math.sqrt(float(balcony_settings(conn)["floor_area_m2"])*10000)
    pots=[(float(p["x_cm"]),float(p["y_cm"]),math.sqrt(float(p["footprint_cm2"])))
          for p in conn.execute("SELECT x_cm,y_cm,footprint_cm2 FROM pots WHERE stored=0")]
    if fungi.available(conn):
        pots.extend((row["x"],row["y"],fungi.WIDTH_CM) for row in conn.execute("SELECT x,y FROM fungus_boxes WHERE stored=0"))
    def valid(a,b):
        return (math.isfinite(a) and math.isfinite(b) and a>=0 and b>=0 and
                a+HIVE_WIDTH_CM<=side and b+HIVE_WIDTH_CM<=side and
                not any(_overlaps(a,b,HIVE_WIDTH_CM,*pot) for pot in pots))
    if x is not None or y is not None:
        return (x,y) if x is not None and y is not None and valid(x,y) else None
    xs=sorted({0.0,*(a+w for a,b,w in pots)})
    ys=sorted({0.0,*(b+w for a,b,w in pots)})
    return next(((a,b) for b in ys for a in xs if valid(a,b)),None)


def migrate(conn):
    """Add layout and honey state to pre-honey test saves without discarding bees."""
    columns={r["name"] for r in conn.execute("PRAGMA table_info(bee_hive)")}
    for name,definition in {
        "x_cm":"REAL","y_cm":"REAL","honey_hours":"REAL NOT NULL DEFAULT 0",
        "nectar_mix":"TEXT NOT NULL DEFAULT '{}'",
        "honey_produced_total":"INTEGER NOT NULL DEFAULT 0"
    }.items():
        if name not in columns:conn.execute(f"ALTER TABLE bee_hive ADD COLUMN {name} {definition}")
    h=conn.execute("SELECT * FROM bee_hive WHERE id=1").fetchone()
    if h and not h["stored"] and (h["x_cm"] is None or h["y_cm"] is None):
        loc=choose_hive_position(conn)
        if loc:conn.execute("UPDATE bee_hive SET x_cm=?,y_cm=? WHERE id=1",loc)


def honey_catalog():
    from .catalog import SPECIES
    # All 26 flower types, with a small specialty premium for larger or fragrant blooms.
    price={"marigold":12,"calendula":12,"zinnia":12,"cosmos":12,"celosia":12,"balsam":12,
           "sunflower_dwarf":14,"daisy":14,"snapdragon":14,"impatiens":14,"petunia":14,
           "geranium":14,"begonia":14,"african_daisy":14,"chrysanthemum":14,
           "lavender":16,"hydrangea":16,"mini_rose":16,"tulip":14,"hyacinth":16,
           "narcissus":14,"freesia":16,"cyclamen":14,"rose":18,"jasmine":20,"gardenia":20}
    return {"wildflower":{"name":"百花蜜","price":10},
            **{sp:{"name":data["name"]+"蜜","price":price[sp]} for sp,data in SPECIES.items()}}


def honey_inventory(conn):
    catalog=honey_catalog()
    if not available(conn):return []
    return [{"honey_type":r["honey_type"],**catalog[r["honey_type"]],
             "quantity":r["quantity"],"produced_total":r["produced_total"]}
            for r in conn.execute("SELECT * FROM bee_honey_stock ORDER BY honey_type")]


def nectar_counts(conn):
    return {r["species_id"]:int(r["flowers"]) for r in conn.execute(
        """SELECT species_id,SUM(flower_count) flowers FROM plants
        WHERE alive=1 AND uprooted=0 AND stage='flowering' AND flower_count>0
        GROUP BY species_id ORDER BY species_id""")}


def honey_rate_tenths(raised, flowers):
    return 10 + min(raised, flowers - 1, 10) if flowers else 0


def _advance_honey(conn,h,instant,nectar,raised):
    # Missing nectar resets this incomplete batch even when sugar maintains the bees.
    if not nectar:return 0,"{}",0
    mix=json.loads(h["nectar_mix"])
    total=sum(nectar.values())
    progress=round(h["honey_hours"]*10)
    rate=honey_rate_tenths(raised,total)
    batch_size=HONEY_HOURS*10
    # Split the final hour at the jar boundary so excess nectar belongs to the next jar.
    applied=min(rate,batch_size-progress)
    for sp,n in nectar.items():mix[sp]=mix.get(sp,0.0)+applied/10*n/total
    if progress+rate<batch_size:
        return (progress+rate)/10,json.dumps(mix,sort_keys=True),0
    winner=max(mix,key=mix.get)
    kind=winner if mix[winner]>=HONEY_DOMINANCE*HONEY_HOURS-1e-9 else "wildflower"
    conn.execute("""INSERT INTO bee_honey_stock(honey_type,quantity,produced_total) VALUES(?,1,1)
        ON CONFLICT(honey_type) DO UPDATE SET quantity=quantity+1,produced_total=produced_total+1""",(kind,))
    name=honey_catalog()[kind]["name"]
    conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,NULL,?,?)",
                 (instant.isoformat(),"honey_produced",f"采蜜进度已满，产出1罐{name}"))
    remainder=rate-applied
    next_mix={sp:remainder/10*n/total for sp,n in nectar.items()} if remainder else {}
    return remainder/10,json.dumps(next_mix,sort_keys=True),1

def ensure_stock(conn):
    conn.execute("INSERT OR IGNORE INTO bee_stock(id) VALUES(1)")

def has_nectar(conn):
    # Harvested flowers, dead plants and buds cannot feed bees.
    return bool(conn.execute("""SELECT 1 FROM plants WHERE alive=1 AND uprooted=0
        AND stage='flowering' AND flower_count>0 LIMIT 1""").fetchone())

def tick(conn, instant):
    """Settle the preceding game hour after all plants have advanced to its end."""
    from .engine import parse_dt
    h=active_hive(conn)
    if not h:return
    sugar=bool(h["sugar_until"] and instant<=parse_dt(h["sugar_until"]))
    nectar=nectar_counts(conn)
    if not sugar and not nectar:
        ensure_stock(conn)
        lost=conn.execute("SELECT raised_bees FROM bee_stock WHERE id=1").fetchone()[0]
        conn.execute("UPDATE bee_stock SET raised_bees=0 WHERE id=1")
        conn.execute("""UPDATE bee_hive SET active=0,last_checked_at=?,departed_at=?,
            fed_hours=0,sugar_until=NULL,honey_hours=0,nectar_mix='{}' WHERE id=1""",(instant.isoformat(),instant.isoformat()))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,NULL,?,?)",
                     (instant.isoformat(),"bee_departure",f"没有花蜜或糖，蜂群离开，未用养蜂蜜蜂{lost}只随之离开"))
        return
    hours=int(h["fed_hours"])+1
    produced,hours=divmod(hours,FOOD_HOURS)
    ensure_stock(conn)
    raised=conn.execute("SELECT raised_bees FROM bee_stock WHERE id=1").fetchone()[0]
    honey_hours,mix,honey=_advance_honey(conn,h,instant,nectar,raised)
    if produced:
        conn.execute("UPDATE bee_stock SET raised_bees=raised_bees+? WHERE id=1",(produced,))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,NULL,?,?)",
                     (instant.isoformat(),"bee_produced",f"养蜂满5游戏日，新增{produced}只可用蜜蜂"))
    conn.execute("""UPDATE bee_hive SET fed_hours=?,last_checked_at=?,produced_total=produced_total+?,
        honey_hours=?,nectar_mix=?,honey_produced_total=honey_produced_total+? WHERE id=1""",
        (hours,instant.isoformat(),produced,honey_hours,mix,honey))

def next_tick(conn):
    from .engine import parse_dt
    h=active_hive(conn)
    return parse_dt(h["last_checked_at"])+timedelta(hours=1) if h else None

def capture_roll(conn, attempts, chance=CAPTURE_CHANCE):
    """One draw for each persisted attempt; reloading does not reroll it."""
    created=conn.execute("SELECT created_at FROM account WHERE id=1").fetchone()[0]
    return Random(f"bee-capture:{created}:{attempts}").random()<chance

def capture_queen_roll(conn,attempts):
    created=conn.execute("SELECT created_at FROM account WHERE id=1").fetchone()[0]
    return Random(f"bee-queen:{created}:{attempts}").random()<QUEEN_GIVEN_CAPTURE


def ranked_palette(species_id):
    from .fair import PALETTES
    # Stable ties use original, fixed catalog order. Never expose this mapping in MCP.
    return sorted(PALETTES[species_id],key=lambda color:-PALETTES[species_id][color])

def wish_weights(species_id, target, bonus_points=WISH_BONUS):
    """Exactly +2 percentage points, proportionally removed from other colors."""
    from .fair import PALETTES
    palette=PALETTES[species_id]
    total=sum(palette.values())
    weights={c:100.0*p/total for c,p in palette.items()}
    chance=weights[target]
    bonus=min(bonus_points,100-chance)
    scale=(100-chance-bonus)/(100-chance) if chance<100 else 0
    return {c:(chance+bonus if c==target else p*scale) for c,p in weights.items()}

def draw_wished_color(conn,plant_id,species_id,rng):
    from .fair import draw_color
    if not available(conn):
        return draw_color(species_id,rng)
    wish=conn.execute("SELECT target_color FROM bee_wishes WHERE plant_id=?",(plant_id,)).fetchone()
    if not wish:
        return draw_color(species_id,rng)
    festival=conn.execute("SELECT bonus FROM bee_festival_wishes WHERE plant_id=?",(plant_id,)).fetchone()
    weights=wish_weights(species_id,wish["target_color"],festival["bonus"] if festival else WISH_BONUS)
    # Draw once with the same RNG and palette ordering as the ordinary color draw.
    return rng.choices(list(weights),weights=list(weights.values()))[0]

def wish_status(conn,plant_id):
    """No target name or probability is returned, even after a successful wish."""
    if not available(conn):return None
    w=conn.execute("SELECT color_code,used_at,source FROM bee_wishes WHERE plant_id=?",(plant_id,)).fetchone()
    return dict(w) if w else None

def status(conn,now):
    from .engine import parse_dt
    if not available(conn):
        return {"hive":None,"wild_bees":0,"raised_bees":0,"available_bees":0}
    stock=conn.execute("SELECT * FROM bee_stock WHERE id=1").fetchone()
    h=conn.execute("SELECT * FROM bee_hive WHERE id=1").fetchone()
    wild=int(stock["wild_bees"]) if stock else 0
    raised=int(stock["raised_bees"]) if stock else 0
    next_capture=(parse_dt(stock["last_capture_at"])+timedelta(hours=FOOD_HOURS)) if stock and stock["last_capture_at"] else None
    queen=conn.execute("SELECT quantity FROM inventory WHERE item_id='bee_queen'").fetchone()
    hive=None
    flowers=sum(nectar_counts(conn).values())
    if h:
        until=parse_dt(h["sugar_until"]) if h["sugar_until"] else None
        in_service=h["active"] and not h["stored"] and h["x_cm"] is not None and h["y_cm"] is not None
        rate=honey_rate_tenths(raised,flowers) if in_service else 0
        eta=None
        if rate:
            remaining=HONEY_HOURS*10-round(h["honey_hours"]*10)
            ticks=(remaining+rate-1)//rate
            eta=parse_dt(h["last_checked_at"])+timedelta(hours=ticks)
        warnings=[]
        if in_service and not flowers:
            if not until or until<=now:
                warnings.append(dict(message="蜂群有离开风险",reason="当前无花蜜，也没有有效养蜂糖",
                                     advice="在下次结算前喂糖或确保有盛开花朵",topic="handbook_bees"))
            else:
                warnings.append(dict(message="当前断蜜",reason="没有盛开的花，蜂群暂靠养蜂糖维持",
                                     advice="留意糖的到期时间和下一次开花",topic="handbook_bees"))
        elif not h["active"] and h["departed_at"]:
            warnings.append(dict(message="蜂群已离开",reason="上次结算时没有花蜜也没有养蜂糖",
                                 advice="准备蜂王，并确保有花蜜或库存养蜂糖再引蜂",topic="handbook_bees"))
        hive={"active":bool(h["active"] and not h["stored"]),"stored":bool(h["stored"]),"installed_at":h["installed_at"],
              "warnings":warnings,
              "last_checked_at":h["last_checked_at"],"departed_at":h["departed_at"],
              "sugar_until":h["sugar_until"],"sugar_remaining_hours":round(max(0,(until-now).total_seconds()/3600),2) if until else 0,
              "sugar_feed_capacity":sugar_feed_capacity(now,until) if in_service else 0,
              "sugar_max_hours":SUGAR_MAX_HOURS,
              "fed_hours":h["fed_hours"],"hours_to_next_bee":FOOD_HOURS-h["fed_hours"] if h["active"] else None,
              "produced_total":h["produced_total"],"queen_present":bool(h["active"]),
              "x_cm":h["x_cm"],"y_cm":h["y_cm"],"footprint_cm2":HIVE_WIDTH_CM**2,
              "placement_required":h["x_cm"] is None or h["y_cm"] is None,
              "open_flowers":flowers,"honey_multiplier":rate/10,"honey_cycle_hours":HONEY_HOURS,
              "honey_hours":h["honey_hours"],
              "hours_to_next_honey":round(max(0,(eta-now).total_seconds()/3600),2) if eta is not None else None,
              "next_honey_at":eta.isoformat() if eta is not None else None,
              "honey_produced_total":h["honey_produced_total"]}
    return {"hive":hive,"wild_bees":wild,"raised_bees":raised,"available_bees":wild+raised,
            "queen_stock":int(queen["quantity"]) if queen else 0,"honey":honey_inventory(conn),
            "has_nectar":bool(flowers),"capture_attempts":stock["capture_attempts"] if stock else 0,
            "next_capture_at":next_capture.isoformat() if next_capture else None,
            "capture_ready":next_capture is None or now>=next_capture}
