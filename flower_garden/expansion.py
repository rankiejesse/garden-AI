"""Permanent balcony extensions. Each save owns its purchases independently."""
import sqlite3


TIERS = (
    {"tier": 1, "name": "阳台外围第一层", "price": 3000, "area_m2": 2, "load_kg": 100},
    {"tier": 2, "name": "阳台外围第二层", "price": 7000, "area_m2": 4, "load_kg": 200},
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS balcony_expansions (
 tier INTEGER PRIMARY KEY CHECK(tier IN (1,2)),
 purchased_at TEXT NOT NULL
);
"""


def status(conn):
    has_table = isinstance(conn, sqlite3.Connection) and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='balcony_expansions'"
    ).fetchone()
    purchased = dict(conn.execute("SELECT tier,purchased_at FROM balcony_expansions")) if has_table else {}
    tiers = [
        {**entry, "purchased_at": purchased.get(entry["tier"]),
         "state": ("owned" if entry["tier"] in purchased else "available"
                   if entry["tier"] == 1 or entry["tier"] - 1 in purchased else "locked")}
        for entry in TIERS
    ]
    return {
        "tiers": tiers,
        "extra_area_m2": sum(entry["area_m2"] for entry in tiers if entry["state"] == "owned"),
        "extra_load_kg": sum(entry["load_kg"] for entry in tiers if entry["state"] == "owned"),
    }


def shop_entries(tiers=TIERS, *, cottage_owned=None):
    from .storage import COTTAGE, COTTAGE_SLOTS

    entries = [{
        "item_id":"permanent_cottage", "name":"永久花园小屋", "price":COTTAGE,
        "purpose":f"永久增加 {COTTAGE_SLOTS} 格鲜花／花束共用仓位，解锁干花束陈列。",
        "limits":"每座阳台限购一座，购买后永久保留。",
        "state":("owned" if cottage_owned else "available") if cottage_owned is not None else None,
        "action":"buy_cottage", "args":{},
    }]
    for entry in tiers:
        tier = entry["tier"]
        entries.append({
            **entry, "item_id":f"balcony_expansion_{tier}",
            "purpose":f'向原阳台外围永久增加 {entry["area_m2"]} ㎡使用面积与 {entry["load_kg"]} kg 承重。',
            "limits":("须先购买第一层；" if tier == 2 else "无需前置扩容；") + "每层仅可购买一次，购买后不可退款。",
            "action":"buy_balcony_expansion", "args":{"tier":tier},
        })
    return [{
        **entry, "kind":"permanent_asset", "unit":"项", "effects":entry["purpose"],
        "consumption_unit":"每座阳台独立购买，购入后立即生效。",
        "use_actions":[{"action":entry["action"], "args":entry["args"]}],
    } for entry in entries]
