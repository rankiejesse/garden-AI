"""Permanent, spoiler-free discovery book. Counts derive from the existing catalogs."""
from random import Random

from . import fungi
from .catalog import SPECIES
from .fair import PALETTES, THEMES, RUSH_TEMPLATES
from .bouquet_catalog import BOUQUETS
from .plant_health import ISSUES

BADGES = {
    "flowers": ("花卉", "百花园丁", "✿"),
    "fungi": ("菌菇", "菌林鉴赏家", "🍄"),
    "colors": ("花色", "绘色大师", "◈"),
    "rare_colors": ("稀有色", "寻珍园丁", "✦"),
    "seasonal_cultivars": ("四季限定", "四时花使", "❋"),
    "forms": ("花型", "花形鉴赏家", "❀"),
    "scents": ("香气", "闻香识花", "≈"),
    "bouquets": ("花束", "花束大师", "❧"),
    "orders": ("订单", "金牌花店", "◆"),
    "shows": ("花展", "花展常客", "✧"),
    "medals": ("奖章", "三色桂冠", "★"),
    "issues": ("病虫害", "花园医生", "✚"),
}
MAX_BADGES = 5


def badge_info(key):
    collection, title, symbol = BADGES[key]
    return {"id": key, "collection": collection, "title": title, "symbol": symbol}

SCHEMA = """
CREATE TABLE IF NOT EXISTS flower_discoveries (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id),
 species_id TEXT NOT NULL, color TEXT NOT NULL, form TEXT NOT NULL,
 scent TEXT NOT NULL, resistance INTEGER NOT NULL,
 cultivar_name TEXT, origin TEXT NOT NULL,
 discovered_at TEXT NOT NULL, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issue_discoveries (
 issue_id TEXT PRIMARY KEY,
 discovered_at TEXT NOT NULL, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_migrations (
 name TEXT PRIMARY KEY
);
"""


def record_bloom(conn, plant_id, at, source="bloom"):
    """Freeze actual traits at first bloom; a repeat never replaces the record."""
    if has_bloom(conn, plant_id) or conn.execute("SELECT 1 FROM received_flower_origins WHERE plant_id=?", (plant_id,)).fetchone():
        return False
    from .seasons import genes, LIMITED
    p = conn.execute("SELECT species_id FROM plants WHERE id=?", (plant_id,)).fetchone()
    if not p:
        return False
    v = conn.execute("SELECT * FROM cultivars WHERE plant_id=?", (plant_id,)).fetchone()
    color, form, scent, resistance = genes(conn, plant_id)
    origin = "ordinary"
    name = v["name"] if v else None
    if v:
        if v["parent_b"] is not None:
            origin = "hybrid"
        elif v["parent_a"] is not None:
            origin = "propagated"
        elif any((name, p["species_id"], color, form, scent, resistance) == tuple(x)
                 for x in LIMITED.values()):
            origin = "seasonal"
    stamp = at.isoformat() if hasattr(at, "isoformat") else str(at)
    conn.execute("""INSERT OR IGNORE INTO flower_discoveries
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (plant_id, p["species_id"], color, form, scent, resistance, name, origin, stamp, source))
    if origin == "hybrid":
        from .pro_breeding import identify_plant
        identify_plant(conn,plant_id,stamp)
    return True


def has_bloom(conn, plant_id):
    return conn.execute("SELECT 1 FROM flower_discoveries WHERE plant_id=?", (plant_id,)).fetchone() is not None


def backfill(conn):
    """Recover only evidenced blooms, not age-based guesses about old dead plants."""
    rows = conn.execute("""SELECT p.id,p.last_simulated_at, MIN(f.harvested_at) AS harvested
        FROM plants p LEFT JOIN flowers f ON f.plant_id=p.id
        LEFT JOIN flower_discoveries d ON d.plant_id=p.id
        WHERE d.plant_id IS NULL AND NOT EXISTS (SELECT 1 FROM received_flower_origins g WHERE g.plant_id=p.id)
        GROUP BY p.id HAVING harvested IS NOT NULL OR (p.alive=1 AND p.stage='flowering')
        ORDER BY p.id""").fetchall()
    for p in rows:
        record_bloom(conn, p["id"], p["harvested"] or p["last_simulated_at"],
                     "legacy_harvest" if p["harvested"] else "legacy_flowering")


def discover_issue(conn, issue_id, at, source="diagnosed"):
    if issue_id in ISSUES:
        stamp = at.isoformat() if hasattr(at, "isoformat") else str(at)
        conn.execute("INSERT OR IGNORE INTO issue_discoveries VALUES(?,?,?)",
                     (issue_id, stamp, source))


def backfill_legacy_issues(conn):
    """Only once: old saves lack observation markers, so preserve evidenced cases."""
    if conn.execute("SELECT 1 FROM discovery_migrations WHERE name='issues_v1'").fetchone():
        return
    for row in conn.execute("SELECT DISTINCT issue_id FROM plant_issues"):
        # The old onset_day is plant age in days, not a calendar date.
        discover_issue(conn,row["issue_id"],"legacy","legacy_encounter")
    conn.execute("INSERT INTO discovery_migrations VALUES('issues_v1')")


def public_color(conn, plant_id):
    """Only return a color after this particular plant has flowered."""
    row = conn.execute("SELECT color FROM flower_discoveries WHERE plant_id=?", (plant_id,)).fetchone()
    return row["color"] if row else "未解锁"


def progress(total, entries):
    return {"unlocked":len(entries), "total":total,
            "locked":max(0,total-len(entries)), "entries":entries}


def _order_kind(order_id):
    from .seasons import FESTIVALS
    if order_id.startswith("regular-"):
        return "常驻花店"
    if order_id.startswith("fest-"):
        return FESTIVALS.get(order_id[10:15])
    if order_id.startswith("rush-"):
        try:
            return Random(f"rush-{int(order_id[5:])}").choice(RUSH_TEMPLATES)[0]
        except ValueError:
            pass
    return None


def summary(conn):
    """Read-only view, no mutation or reveal of unknown entries/IDs."""
    from .seasons import LIMITED, FESTIVALS
    rows = [dict(r) for r in conn.execute("SELECT * FROM flower_discoveries ORDER BY discovered_at,plant_id")]
    # Catalog pairs are per species, not unique color strings across the entire game.
    normal = {(sp,col) for sp,palette in PALETTES.items() for col in palette}
    rare = {(sp,col) for sp,palette in PALETTES.items() for col,pct in palette.items() if pct<=5}
    special = {(sp,col) for _,sp,col,*_ in LIMITED.values()} - normal
    all_colors = normal | special
    seen = {(p["species_id"],p["color"]) for p in rows}
    species_entries = []
    color_entries = []
    for sp in SPECIES:
        relevant = [p for p in rows if p["species_id"]==sp]
        if not relevant:
            continue
        pairs = {(sp,p["color"]) for p in relevant}
        available = {(s,x) for s,x in all_colors if s==sp}
        colors = []
        for _,col in sorted(pairs & available):
            e={"color":col,"kind":"seasonal" if (sp,col) in special else "ordinary"}
            if (sp,col) in normal:
                e["probability"]=PALETTES[sp][col]
                e["rare"]=(sp,col) in rare
            colors.append(e)
            color_entries.append({"species":SPECIES[sp]["name"],"species_id":sp,**e})
        species_entries.append({"species_id":sp,"name":SPECIES[sp]["name"],
                                "first_seen_at":relevant[0]["discovered_at"],
                                "colors":progress(len(available),colors),
                                "rare_colors":progress(sum(s==sp for s,_ in rare),
                                    [e for e in colors if e.get("rare")])})
    limited_names = {x[0] for x in LIMITED.values()}
    limited_entries = sorted({p["cultivar_name"] for p in rows
                               if p["origin"]=="seasonal" and p["cultivar_name"] in limited_names})
    names = {p["form"] for p in rows} & {"单瓣","半重瓣","重瓣"}
    scents = {p["scent"] for p in rows} & {"无香","淡香","清甜","浓香"}
    recipes = {r["recipe_id"] for r in conn.execute("SELECT DISTINCT recipe_id FROM bouquets")}
    orders = {_order_kind(r["order_id"]) for r in conn.execute("SELECT order_id FROM fulfilled_orders")}
    order_types = {"常驻花店",*FESTIVALS.values(),*(x[0] for x in RUSH_TEMPLATES)}
    themes = {x[1] for x in THEMES}
    results = [dict(r) for r in conn.execute("SELECT title,grade,score FROM fair_results")]
    show_entries = []
    ranks = {"参展纪念":0,"铜奖":1,"银奖":2,"金奖":3}
    for title in sorted(themes & {r["title"] for r in results}):
        entries=[r for r in results if r["title"]==title]
        show_entries.append({"name":title,"best_grade":max((r["grade"] for r in entries),
            key=lambda g:ranks.get(g,-1)),"best_score":max(r["score"] for r in entries),"entries":len(entries)})
    issues = {r["issue_id"] for r in conn.execute("SELECT issue_id FROM issue_discoveries")}
    cured = {r["issue_id"] for r in conn.execute("SELECT DISTINCT issue_id FROM plant_issues WHERE status='resolved'")}
    from .breeding import provenance, seed_count
    from .pro_breeding import plant_info
    hybrid_blooms = []
    for p in rows:
        if p["origin"]!="hybrid":
            continue
        entry=plant_info(conn,p["plant_id"])
        hybrid_blooms.append({
            "name":(entry and entry["name"]) or p["cultivar_name"],"recorded_name":p["cultivar_name"],
            "species_id":p["species_id"],"sterile":True,"breeding":provenance(conn,p["plant_id"]),
            "color":p["color"],"form":p["form"],"scent":p["scent"],"resistance":p["resistance"],
        })
    mushrooms = fungi.collection(conn)
    return {"flowers":progress(len(SPECIES),species_entries),
            "fungi":progress(mushrooms["total"],mushrooms["records"]),
            "colors":progress(len(all_colors),color_entries),
            "ordinary_colors":progress(len(normal),[e for e in color_entries if e["kind"]=="ordinary"]),
            "rare_colors":progress(len(rare),[e for e in color_entries if e.get("rare")]),
            "seasonal_cultivars":progress(len(LIMITED),limited_entries),
            "forms":progress(3,sorted(names)),
            "scents":progress(4,sorted(scents)),
            "bouquets":progress(len(BOUQUETS),[BOUQUETS[k]["name"] for k in BOUQUETS if k in recipes]),
            "orders":progress(len(order_types),sorted(orders & order_types)),
            "shows":progress(len(themes),show_entries),
            "medals":progress(3,sorted({r["grade"] for r in results} & {"金奖","银奖","铜奖"})),
            "issues":progress(len(ISSUES),[{"id":k,"name":ISSUES[k]["name"],"cured":k in cured} for k in ISSUES if k in issues]),
            "achievements":{"opened_plants":len(rows),"seedlings_transplanted":conn.execute(
                "SELECT (SELECT COUNT(*) FROM seedling_history WHERE outcome='transplanted') + (SELECT COUNT(*) FROM seedlings WHERE status='transplanted')").fetchone()[0],
                "propagations":conn.execute("SELECT COALESCE(SUM(propagation_count),0) FROM plants").fetchone()[0],
                "hybrids_created":conn.execute("SELECT COUNT(*) FROM cultivars WHERE parent_b IS NOT NULL").fetchone()[0],
                "hybrid_seeds_in_bag":seed_count(conn),
                "hybrids_bloomed":len(hybrid_blooms),"hybrids":hybrid_blooms,
                "dried_flowers":conn.execute("SELECT COUNT(*) FROM dried_flowers").fetchone()[0]}}
