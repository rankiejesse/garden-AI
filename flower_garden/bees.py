"""Game-clock honeybee husbandry and spoiler-free one-use color wishes."""
from datetime import timedelta
from random import Random
import sqlite3

HIVE_ITEM = {"name":"蜂箱（含首群蜜蜂）","kind":"beehive","price":120,"unit":"个"}
SUGAR_ITEM = {"name":"养蜂糖（5游戏日）","kind":"bee_sugar","price":6,"unit":"份"}
FOOD_HOURS = 5 * 24
CAPTURE_CHANCE = .30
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
 departed_at TEXT, produced_total INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bee_wishes (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id),
 color_code INTEGER NOT NULL CHECK(color_code>0),
 target_color TEXT NOT NULL,
 used_at TEXT NOT NULL,
 source TEXT NOT NULL CHECK(source IN ('wild','raised'))
);
"""

def available(conn):
    return isinstance(conn,sqlite3.Connection) and bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='bee_hive'").fetchone())

def active_hive(conn):
    return available(conn) and conn.execute("SELECT * FROM bee_hive WHERE id=1 AND active=1").fetchone()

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
    if not sugar and not has_nectar(conn):
        ensure_stock(conn)
        lost=conn.execute("SELECT raised_bees FROM bee_stock WHERE id=1").fetchone()[0]
        conn.execute("UPDATE bee_stock SET raised_bees=0 WHERE id=1")
        conn.execute("""UPDATE bee_hive SET active=0,last_checked_at=?,departed_at=?,
            fed_hours=0,sugar_until=NULL WHERE id=1""",(instant.isoformat(),instant.isoformat()))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,NULL,?,?)",
                     (instant.isoformat(),"bee_departure",f"没有花蜜或糖，蜂群离开，未用养蜂蜜蜂{lost}只随之离开"))
        return
    hours=int(h["fed_hours"])+1
    produced,hours=divmod(hours,FOOD_HOURS)
    ensure_stock(conn)
    if produced:
        conn.execute("UPDATE bee_stock SET raised_bees=raised_bees+? WHERE id=1",(produced,))
        conn.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,NULL,?,?)",
                     (instant.isoformat(),"bee_produced",f"养蜂满5游戏日，新增{produced}只可用蜜蜂"))
    conn.execute("""UPDATE bee_hive SET fed_hours=?,last_checked_at=?,
        produced_total=produced_total+? WHERE id=1""",(hours,instant.isoformat(),produced))

def next_tick(conn):
    from .engine import parse_dt
    h=active_hive(conn)
    return parse_dt(h["last_checked_at"])+timedelta(hours=1) if h else None

def capture_roll(conn, attempts):
    """One draw for each persisted attempt; reloading does not reroll it."""
    created=conn.execute("SELECT created_at FROM account WHERE id=1").fetchone()[0]
    return Random(f"bee-capture:{created}:{attempts}").random()<CAPTURE_CHANCE

def ranked_palette(species_id):
    from .fair import PALETTES
    # Stable ties use original, fixed catalog order. Never expose this mapping in MCP.
    return sorted(PALETTES[species_id],key=lambda color:-PALETTES[species_id][color])

def wish_weights(species_id, target):
    """Exactly +2 percentage points, proportionally removed from other colors."""
    from .fair import PALETTES
    palette=PALETTES[species_id]
    total=sum(palette.values())
    weights={c:100.0*p/total for c,p in palette.items()}
    chance=weights[target]
    bonus=min(WISH_BONUS,100-chance)
    scale=(100-chance-bonus)/(100-chance) if chance<100 else 0
    return {c:(chance+bonus if c==target else p*scale) for c,p in weights.items()}

def draw_wished_color(conn,plant_id,species_id,rng):
    from .fair import draw_color
    if not available(conn):
        return draw_color(species_id,rng)
    wish=conn.execute("SELECT target_color FROM bee_wishes WHERE plant_id=?",(plant_id,)).fetchone()
    if not wish:
        return draw_color(species_id,rng)
    weights=wish_weights(species_id,wish["target_color"])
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
    hive=None
    if h:
        until=parse_dt(h["sugar_until"]) if h["sugar_until"] else None
        hive={"active":bool(h["active"]),"installed_at":h["installed_at"],
              "last_checked_at":h["last_checked_at"],"departed_at":h["departed_at"],
              "sugar_until":h["sugar_until"],"sugar_remaining_hours":round(max(0,(until-now).total_seconds()/3600),2) if until else 0,
              "fed_hours":h["fed_hours"],"hours_to_next_bee":FOOD_HOURS-h["fed_hours"] if h["active"] else None,
              "produced_total":h["produced_total"]}
    return {"hive":hive,"wild_bees":wild,"raised_bees":raised,"available_bees":wild+raised,
            "has_nectar":has_nectar(conn),"capture_attempts":stock["capture_attempts"] if stock else 0,
            "next_capture_at":next_capture.isoformat() if next_capture else None,
            "capture_ready":next_capture is None or now>=next_capture}
