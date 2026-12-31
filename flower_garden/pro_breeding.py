"""Shared cultivar identity and persistent seed inspection."""
import json
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar

from .catalog import SPECIES
from .fair import is_rare_color
from .lifecycle import shop_lifecycle

REGISTRY_SCHEMA = """
CREATE TABLE IF NOT EXISTS cultivar_registry (
 id INTEGER PRIMARY KEY,
 species_id TEXT NOT NULL, color TEXT NOT NULL, form TEXT NOT NULL, scent TEXT NOT NULL,
 discoverer_id INTEGER NOT NULL, discovered_at TEXT NOT NULL,
 name TEXT, name_key TEXT UNIQUE,
 UNIQUE(species_id,color,form,scent)
);
"""
MARKET_SCHEMA = """
CREATE TABLE IF NOT EXISTS hybrid_seed_market (
 id INTEGER PRIMARY KEY,
 seller INTEGER NOT NULL REFERENCES players(id), seed_id INTEGER NOT NULL,
 cultivar_id INTEGER NOT NULL REFERENCES cultivar_registry(id),
 price REAL NOT NULL CHECK(price>0), traits TEXT NOT NULL, origin TEXT NOT NULL,
 listed_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'listed',
 buyer INTEGER REFERENCES players(id), closed_at TEXT, fee REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS hybrid_seed_market_active ON hybrid_seed_market(seller,seed_id)
    WHERE status='listed';
"""

_WORLD = ContextVar("breeding_registry_world", default=None)


@contextmanager
def using_world(conn, player_id):
    token = _WORLD.set((conn, player_id))
    try:
        yield
    finally:
        _WORLD.reset(token)


def scope(local):
    world = _WORLD.get()
    return world if world else (local, 0)


def discover(local, species_id, traits, now, legacy_name=None):
    conn, owner = scope(local)
    params = (species_id,*traits[:3])
    cursor = conn.execute("""INSERT OR IGNORE INTO cultivar_registry
       (species_id,color,form,scent,discoverer_id,discovered_at) VALUES(?,?,?,?,?,?)""",
       (*params,owner,now))
    row = conn.execute("""SELECT * FROM cultivar_registry
       WHERE species_id=? AND color=? AND form=? AND scent=?""",params).fetchone()
    if cursor.rowcount and legacy_name and legacy_name != "未命名杂交品种":
        name_cultivar(local,row["id"],legacy_name)
    return row["id"]


def identify_plant(local, plant_id, at):
    row=local.execute("""SELECT p.species_id,c.* FROM cultivars c JOIN plants p ON p.id=c.plant_id
        WHERE c.plant_id=? AND c.parent_b IS NOT NULL""",(plant_id,)).fetchone()
    if row is None:
        return None
    stamp=at.isoformat() if hasattr(at,"isoformat") else str(at)
    entry=discover(local,row["species_id"],[row["color"],row["form"],row["scent"]],stamp,row["name"])
    local.execute("INSERT OR IGNORE INTO plant_registry VALUES(?,?)",(plant_id,entry))
    return entry


def info(conn, entry_id, viewer):
    row=conn.execute("SELECT * FROM cultivar_registry WHERE id=?",(entry_id,)).fetchone()
    if row is None:
        return None
    data={key:row[key] for key in ("id","species_id","color","form","scent","name","discovered_at")}
    data["name_pending"]=not bool(row["name"])
    data["can_name"]=row["discoverer_id"]==viewer and not row["name"]
    if row["discoverer_id"]:
        owner=conn.execute("SELECT name FROM players WHERE id=?",(row["discoverer_id"],)).fetchone()
        data["discoverer"]={"name":owner["name"],"player_id":f'{row["discoverer_id"]-1:04d}'} if owner else None
    return data


def local_info(local, entry_id):
    conn, owner=scope(local)
    return info(conn,entry_id,owner)


def plant_info(local, plant_id):
    row=local.execute("SELECT cultivar_id FROM plant_registry WHERE plant_id=?",(plant_id,)).fetchone()
    return local_info(local,row["cultivar_id"]) if row else None


def discovery_count(conn, owner):
    return conn.execute("SELECT count(*) FROM cultivar_registry WHERE discoverer_id=?",(owner,)).fetchone()[0]


def backfill(local):
    for row in local.execute("""SELECT d.plant_id,d.discovered_at FROM flower_discoveries d
        WHERE d.origin='hybrid' AND NOT EXISTS (SELECT 1 FROM plant_registry p WHERE p.plant_id=d.plant_id)
        ORDER BY d.discovered_at,d.plant_id""").fetchall():
        identify_plant(local,row["plant_id"],row["discovered_at"])


def name_cultivar(local, entry_id, name):
    conn, owner=scope(local)
    name=name.strip()
    if not 1<=len(name)<=24:
        return {"ok":False,"error":"品种名须为1至24字"}
    key=unicodedata.normalize("NFKC",name).casefold()
    if conn.execute("SELECT 1 FROM cultivar_registry WHERE name_key=?",(key,)).fetchone():
        return {"ok":False,"error":"品种名已被登记"}
    changed=conn.execute("""UPDATE cultivar_registry SET name=?,name_key=?
        WHERE id=? AND discoverer_id=? AND name IS NULL""",(name,key,entry_id,owner)).rowcount
    if not changed:
        return {"ok":False,"error":"只有首育发现者可以为尚未命名的品种命名"}
    return {"ok":True,"cultivar":local_info(local,entry_id)}


def seed_origin(local, seed):
    if seed["origin"]:
        return json.loads(seed["origin"])
    pod=local.execute("SELECT * FROM pollinated_flowers WHERE id=?",(seed["pollination_id"],)).fetchone()
    conn, owner=scope(local)
    origin={key:pod[key] for key in ("species_id","mother_id","father_id","pollinated_at","ready_at","harvested_at")}
    if owner:
        breeder=conn.execute("SELECT name FROM players WHERE id=?",(owner,)).fetchone()
        origin["breeder"]={"name":breeder["name"],"player_id":f"{owner-1:04d}"}
    return origin


def public_seed(local, seed):
    origin=seed_origin(local,seed)
    result={"id":seed["id"],"sterile":True,"species_id":origin["species_id"],
            "species":SPECIES[origin["species_id"]]["name"],"origin":origin,
            "inspected":bool(seed["cultivar_id"]),"listing_id":seed["listing_id"]}
    if seed["cultivar_id"]:
        result["traits"]=dict(zip(("color","form","scent","resistance"),json.loads(seed["traits"])))
        result["rare_color"]=is_rare_color(origin["species_id"],result["traits"]["color"])
        result["cultivar"]=local_info(local,seed["cultivar_id"])
    return result


def market_entry(conn,row,viewer):
    origin=json.loads(row["origin"])
    species=SPECIES[origin["species_id"]]
    price=species["base_seed_price"]
    return {"id":row["id"],"seller_id":f'{row["seller"]-1:04d}',"seller_name":row["seller_name"],
            "rare_color":is_rare_color(origin["species_id"],json.loads(row["traits"])[0]),
            "mine":row["seller"]==viewer,
            "status":row["status"],"price":row["price"],"fee":row["fee"],"listed_at":row["listed_at"],
            "closed_at":row["closed_at"],"origin":origin,"species":species["name"],
            "lifespan":shop_lifecycle(origin["species_id"]),
            "reference_price":[price*2,price*4],
            "traits":dict(zip(("color","form","scent","resistance"),json.loads(row["traits"]))),
            "cultivar":info(conn,row["cultivar_id"],viewer)}
