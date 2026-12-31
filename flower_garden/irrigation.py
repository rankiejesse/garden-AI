"""Persistent, metered drip irrigation. All dates use the game clock."""
from calendar import monthrange
from datetime import timedelta
from heapq import heappop, heappush
import math
import sqlite3

WATER_PER_ML = .08
DRIP_MONTHS = 5
TANK_ITEMS = {
    f"water_tank_{litres}l": {"name": f"储水箱（{litres}L）", "kind": "water_tank",
                              "capacity_ml": litres * 1000, "price": price, "unit": "个"}
    for litres, price in ((3, 30), (8, 65), (20, 130), (50, 280))
}
DRIP_ITEM = {"name": "单盆滴灌装置（5个月）", "kind": "drip_kit",
             "price": 20, "unit": "套", "duration_months": DRIP_MONTHS}
SCHEMA = """
CREATE TABLE IF NOT EXISTS irrigation_tanks (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 item_id TEXT NOT NULL, capacity_ml REAL NOT NULL CHECK(capacity_ml>0),
 water_ml REAL NOT NULL DEFAULT 0 CHECK(water_ml>=0 AND water_ml<=capacity_ml),
 installed_at TEXT NOT NULL, total_used_ml REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pot_drips (
 pot_id INTEGER PRIMARY KEY REFERENCES pots(id),
 tank_id INTEGER NOT NULL REFERENCES irrigation_tanks(id),
 installed_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 trigger_pct REAL NOT NULL DEFAULT 40, target_pct REAL NOT NULL DEFAULT 65,
 enabled INTEGER NOT NULL DEFAULT 1, total_used_ml REAL NOT NULL DEFAULT 0,
 CHECK(trigger_pct>=0 AND trigger_pct<target_pct AND target_pct<=100)
);
"""


def expiry(now):
    # Clamp e.g. Jan 31 + 5 calendar months to June 30, Beijing game date.
    local = now + timedelta(hours=8)
    year, month0 = divmod(local.year * 12 + local.month - 1 + DRIP_MONTHS, 12)
    month = month0 + 1
    return local.replace(year=year, month=month,
                         day=min(local.day, monthrange(year, month)[1])) - timedelta(hours=8)


def available(conn):
    return isinstance(conn, sqlite3.Connection) and bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='pot_drips'").fetchone())


def supply(conn, plant, instant, water):
    """Draw exactly what is delivered, no negative tank or free water."""
    if not available(conn):
        return water
    from .engine import parse_dt
    row = conn.execute("""SELECT d.*,t.water_ml FROM pot_drips d
        JOIN irrigation_tanks t ON t.id=d.tank_id WHERE pot_id=?""", (plant["pot_id"],)).fetchone()
    if not row or not row["enabled"] or not parse_dt(row["installed_at"]) <= instant < parse_dt(row["expires_at"]):
        return water
    timestamp = instant.isoformat()
    pulse = conn.execute("SELECT amount_ml FROM drip_pulses WHERE pot_id=? AND instant=?",
                         (plant["pot_id"], timestamp)).fetchone()
    supplied = pulse[0] if pulse else 0
    if water >= row["target_pct"] or (water >= row["trigger_pct"] and not supplied):
        return water
    amount = min(float(row["water_ml"]), max(0, (row["target_pct"] - water) / WATER_PER_ML - supplied))
    remaining = max(0.0, float(row["water_ml"]) - amount)
    conn.execute("UPDATE irrigation_tanks SET water_ml=?,total_used_ml=total_used_ml+? WHERE id=?",
                 (remaining, amount, row["tank_id"]))
    conn.execute("UPDATE pot_drips SET total_used_ml=total_used_ml+? WHERE pot_id=?",
                 (amount, row["pot_id"]))
    if amount:
        conn.execute("INSERT OR REPLACE INTO drip_pulses VALUES(?,?,?)",
                     (plant["pot_id"], timestamp, supplied+amount))
    return min(float(row["target_pct"]), water + (supplied+amount) * WATER_PER_ML)


def advance_connected(conn, now, weather=None):
    """Chronological catch-up across shared tanks, independent of queried plant.
    Every living connected plant receives its next hourly tick in timestamp/id order.
    """
    if not available(conn):
        return set()
    from .engine import parse_dt, _simulate_plant
    rows = conn.execute("""SELECT p.*,d.enabled,d.expires_at FROM plants p
        JOIN pot_drips d ON d.pot_id=p.pot_id WHERE p.alive=1 AND p.uprooted=0
        ORDER BY p.id""").fetchall()
    ids = {p["id"] for p in rows}
    queue = []
    for p in rows:
        tick = parse_dt(p["last_simulated_at"]) + timedelta(hours=1)
        # Disabled/expired lines do not contend for water. Keep normal biology.
        if not p["enabled"] or tick >= parse_dt(p["expires_at"]):
            _simulate_plant(conn, p, now, weather)
        elif tick <= now:
            heappush(queue, (tick, p["id"]))
    while queue:
        tick, pid = heappop(queue)
        p = conn.execute("SELECT * FROM plants WHERE id=?", (pid,)).fetchone()
        if not p or not p["alive"] or p["uprooted"]:
            continue
        line = conn.execute("""SELECT d.expires_at,t.water_ml FROM pot_drips d
            JOIN irrigation_tanks t ON t.id=d.tank_id WHERE d.pot_id=?""", (p["pot_id"],)).fetchone()
        if tick >= parse_dt(line["expires_at"]):
            _simulate_plant(conn, p, now, weather)
            continue
        _simulate_plant(conn, p, tick, weather)
        tick += timedelta(hours=1)
        if tick <= now:
            heappush(queue, (tick, pid))
    return ids


def status(conn, now):
    if not available(conn):
        return {"tanks": [], "drips": []}
    from .engine import parse_dt
    from .loads import tank_weight
    tanks = []
    for row in conn.execute("SELECT * FROM irrigation_tanks ORDER BY id"):
        item = dict(row)
        item["name"] = TANK_ITEMS[row["item_id"]]["name"]
        item["water_ml"] = round(row["water_ml"], 3)
        item["total_used_ml"] = round(row["total_used_ml"], 3)
        item["weight_kg"] = round(tank_weight(row),3)
        tanks.append(item)
    drips = []
    levels = {t["id"]: t["water_ml"] for t in tanks}
    for row in conn.execute("SELECT * FROM pot_drips ORDER BY pot_id"):
        d = dict(row)
        d["total_used_ml"] = round(row["total_used_ml"], 3)
        d["remaining_hours"] = round(max(0, (parse_dt(row["expires_at"])-now).total_seconds()/3600), 2)
        d["status"] = ("expired" if now >= parse_dt(row["expires_at"]) else
                       "disabled" if not row["enabled"] else
                       "empty_tank" if levels[row["tank_id"]] <= 0 else "ready")
        drips.append(d)
    return {"tanks": tanks, "drips": drips}


def valid_thresholds(trigger, target):
    return (math.isfinite(trigger) and math.isfinite(target) and 0 <= trigger < target <= 100)
