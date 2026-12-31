"""Live-flower pollination and separately stored, sterile F1 seeds."""
import json
from datetime import datetime, timedelta
from random import Random, SystemRandom

from . import discovery, pro_breeding
from .catalog import SPECIES
from .db import connect
from .fair import draw_color, is_rare_color
from .seasons import genes

BRUSH = "pollination_brush"


def add_brushes(conn, count):
    from .catalog import ITEMS

    conn.executemany("INSERT INTO pollination_brushes(durability) VALUES(?)",
                     ((ITEMS[BRUSH]["durability"],) for _ in range(count)))


def migrate_brushes(conn):
    stock = conn.execute("SELECT quantity FROM inventory WHERE item_id=?", (BRUSH,)).fetchone()
    if stock and stock["quantity"] > 0:
        tracked = conn.execute("SELECT COUNT(*) FROM pollination_brushes").fetchone()[0]
        add_brushes(conn, max(0, int(stock["quantity"]) - tracked))


def brush_stock(conn):
    return [dict(row) for row in conn.execute("SELECT id,durability FROM pollination_brushes ORDER BY id")]
MIN_DAYS, MAX_DAYS = 3, 7
MIN_SEEDS, MAX_SEEDS = 1, 3
POD_LABELS = {"growing": "结籽中", "ripe": "可以采种", "failed": "母株损失，结籽失败",
              "harvested": "已采种"}


def sterile(conn, plant_id):
    # Legacy vegetative copies retain the sterility of their original F1.
    return conn.execute("""WITH RECURSIVE lineage AS (
        SELECT plant_id,parent_a,parent_b FROM cultivars WHERE plant_id=?
        UNION
        SELECT c.plant_id,c.parent_a,c.parent_b FROM cultivars c
        JOIN lineage l ON c.plant_id=l.parent_a WHERE l.parent_b IS NULL
    ) SELECT 1 FROM lineage WHERE parent_b IS NOT NULL LIMIT 1""", (plant_id,)).fetchone() is not None


def flower_multiplier(conn, flower):
    if flower["breeding_multiplier"] is not None:
        return flower["breeding_multiplier"]
    if not sterile(conn, flower["plant_id"]):
        return 1.0
    color = genes(conn, flower["plant_id"])[0]
    return 1.5 if is_rare_color(flower["species_id"], color) else 1.2


def seed_count(conn):
    return conn.execute("SELECT count(*) FROM hybrid_seeds WHERE plant_id IS NULL AND transferred=0 AND nursery_sown=0").fetchone()[0]


def successful_breedings(conn):
    return conn.execute("""SELECT
        (SELECT count(*) FROM pollinated_flowers WHERE harvested_at IS NOT NULL) +
        (SELECT count(*) FROM cultivars c WHERE parent_b IS NOT NULL
         AND NOT EXISTS (SELECT 1 FROM hybrid_seeds s WHERE s.plant_id=c.plant_id))""").fetchone()[0]


def mother_lost(conn, plant_id, at):
    conn.execute("""UPDATE pollinated_flowers SET failed=1
        WHERE mother_id=? AND ready_at>? AND failed=0 AND harvested_at IS NULL""",
        (plant_id, at.isoformat()))


def _pod(row, now):
    ready = datetime.fromisoformat(row["ready_at"])
    status = ("harvested" if row["harvested_at"] else "failed" if row["failed"]
              else "ripe" if ready <= now else "growing")
    remaining = max(0.0, (ready - now).total_seconds())
    elapsed_fraction = 1 - remaining / (ready - datetime.fromisoformat(row["pollinated_at"])).total_seconds()
    return {key: row[key] for key in ("id", "species_id", "mother_id", "father_id",
            "pollinated_at", "ready_at", "harvested_at")} | {
        "species": SPECIES[row["species_id"]]["name"], "status": status,
        "status_label": POD_LABELS[status],
        "progress_percent": None if status == "failed" else max(0, int(elapsed_fraction*100))}


def provenance(conn, plant_id):
    row=conn.execute("SELECT * FROM hybrid_seeds WHERE plant_id=?",(plant_id,)).fetchone()
    return pro_breeding.seed_origin(conn,row) if row else None


def status(conn, now, plant_id=None):
    params = () if plant_id is None else (plant_id,)
    filter_by = "" if plant_id is None else " AND mother_id=?"
    pods = [_pod(row, now) for row in conn.execute(
        "SELECT * FROM pollinated_flowers WHERE harvested_at IS NULL" + filter_by + " ORDER BY id DESC", params)]
    seeds = [pro_breeding.public_seed(conn,row) for row in conn.execute("""SELECT * FROM hybrid_seeds
             WHERE plant_id IS NULL AND transferred=0 AND nursery_sown=0 ORDER BY id""")] if plant_id is None else []
    registry,owner=pro_breeding.scope(conn)
    brushes = brush_stock(conn)
    return {"ok": True, "has_brush": bool(brushes), "brushes": brushes, "pods": pods, "seeds": seeds,
            "first_discoveries":pro_breeding.discovery_count(registry,owner)}


def public_pods(conn,now):
    result={}
    for row in conn.execute("SELECT * FROM pollinated_flowers WHERE failed=0 AND harvested_at IS NULL ORDER BY id"):
        pod=_pod(row,now)
        result.setdefault(row["mother_id"],[]).append({key:pod[key] for key in
            ("status","status_label","progress_percent")})
    return result


def _inherit(species_id, parents, rng):
    a, b = parents
    traits = [rng.choice(pair) for pair in zip(a[:3], b[:3])]
    if rng.random() < .1:
        traits[0] = draw_color(species_id, rng, (a[0], b[0]))
    resistance = min(20, max(0, round((a[3]+b[3])/2)+rng.randint(-2, 3)))
    return [*traits, resistance]


def available_seed(conn, seed_id):
    return conn.execute("""SELECT * FROM hybrid_seeds WHERE id=? AND plant_id IS NULL
        AND transferred=0 AND nursery_sown=0 AND listing_id IS NULL""", (seed_id,)).fetchone()


def link_hybrid_plant(conn, seed, plant_id):
    origin = pro_breeding.seed_origin(conn,seed)
    cultivar = pro_breeding.local_info(conn,seed["cultivar_id"]) if seed["cultivar_id"] else None
    parents = [origin["father_id"],origin["mother_id"]]
    conn.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,?,?)",
                 (plant_id, (cultivar and cultivar["name"]) or "未命名杂交品种",
                  *json.loads(seed["traits"]), *parents))
    conn.execute("UPDATE hybrid_seeds SET plant_id=? WHERE id=?", (plant_id,seed["id"]))
    if cultivar:
        conn.execute("INSERT INTO plant_registry VALUES(?,?)",(plant_id,cultivar["id"]))
    return {"sterile":True,"discovered":False,"parents":parents}


def register(mcp, plant, clock):
    from .engine import advance_garden

    @mcp.tool()
    def get_breeding_status(plant_id: int | None = None) -> dict:
        """补算结籽并查看可采种的母本、杂交种子及双亲。传 plant_id 时只查看该母株结籽状态。"""
        now = clock()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            advance_garden(conn, now)
            return status(conn, now, plant_id)

    @mcp.tool()
    def pollinate_flowers(father_plant_id: int, mother_plant_id: int) -> dict:
        """为同种不同株的普通活花授粉。成功扣最早购入的可用授粉笔1点耐久，母花结籽，父花保留。"""
        if father_plant_id == mother_plant_id:
            return {"ok": False, "error": "请选择两株不同的植株作为亲本"}
        now = clock()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            brush = conn.execute("SELECT id,durability FROM pollination_brushes ORDER BY id LIMIT 1").fetchone()
            if brush is None:
                return {"ok": False, "error": "没有可用的授粉笔，请先到商店购买"}
            advance_garden(conn, now)
            parents = []
            for key in (father_plant_id, mother_plant_id):
                row = conn.execute("""SELECT p.* FROM plants p JOIN pots b ON b.id=p.pot_id
                    WHERE p.id=? AND p.pot_id>0 AND b.stored=0 AND p.uprooted=0
                    AND p.alive=1 AND p.stage='flowering' AND p.flower_count>0""", (key,)).fetchone()
                if row is None:
                    return {"ok": False, "error": "双亲都须在自己的阳台上，且至少有一朵开放的花"}
                if sterile(conn, key):
                    return {"ok": False, "error": "杂交 F1 不可育，不能作为父本或母本"}
                parents.append(row)
            species_id = parents[0]["species_id"]
            if species_id != parents[1]["species_id"]:
                return {"ok": False, "error": "双亲必须属于同一种花卉"}
            rng = SystemRandom()
            ready = now + timedelta(days=rng.randint(MIN_DAYS, MAX_DAYS))
            frozen_traits = json.dumps([genes(conn, p["id"]) for p in parents], ensure_ascii=False)
            cursor = conn.execute("""INSERT INTO pollinated_flowers
                (species_id,mother_id,father_id,pollinated_at,ready_at,parent_traits,seed_count)
                VALUES(?,?,?,?,?,?,?)""", (species_id, mother_plant_id, father_plant_id,
                now.isoformat(), ready.isoformat(), frozen_traits, rng.randint(MIN_SEEDS, MAX_SEEDS)))
            conn.execute("UPDATE plants SET flower_count=flower_count-1 WHERE id=?", (mother_plant_id,))
            remaining = brush["durability"] - 1
            if remaining:
                conn.execute("UPDATE pollination_brushes SET durability=? WHERE id=?", (remaining, brush["id"]))
            else:
                conn.execute("DELETE FROM pollination_brushes WHERE id=?", (brush["id"],))
                conn.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?", (BRUSH,))
            row = conn.execute("SELECT * FROM pollinated_flowers WHERE id=?", (cursor.lastrowid,)).fetchone()
            return {"ok": True, "pod": _pod(row, now), "mother_open_flower_delta": -1,
                    "brush_used": {"id": brush["id"], "durability": remaining, "depleted": remaining == 0}}

    @mcp.tool()
    def harvest_hybrid_seeds(pollination_id: int) -> dict:
        """采收成熟种荚，把1～3颗不可育F1种子存入背包。"""
        now = clock()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            advance_garden(conn, now)
            row = conn.execute("SELECT * FROM pollinated_flowers WHERE id=?", (pollination_id,)).fetchone()
            if row is None:
                return {"ok": False, "error": "没有找到这条结籽记录"}
            pod = _pod(row, now)
            if pod["status"] != "ripe":
                return {"ok": False, "error": pod["status_label"], "pod": pod}
            parents = json.loads(row["parent_traits"])
            ids = []
            for index in range(row["seed_count"]):
                rng = Random(f"{pollination_id}:{row['pollinated_at']}:{index}")
                traits = _inherit(row["species_id"], parents, rng)
                ids.append(conn.execute("INSERT INTO hybrid_seeds(pollination_id,traits) VALUES(?,?)",
                    (pollination_id, json.dumps(traits, ensure_ascii=False))).lastrowid)
            conn.execute("UPDATE pollinated_flowers SET harvested_at=? WHERE id=?", (now.isoformat(), pollination_id))
            return {"ok": True, "seed_ids": ids, "seeds_harvested": len(ids), "sterile": True}

    @mcp.tool()
    def sow_hybrid_seed(seed_id: int, pot_id: int) -> dict:
        """播种一颗未上架的F1种子。未检测种子首次开花时揭晓性状。"""
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = available_seed(conn,seed_id)
            if row is None:
                return {"ok": False, "error": "这颗杂交种子不在背包，或仍在市场上架"}
            origin=pro_breeding.seed_origin(conn,row)
            result = plant(conn, origin["species_id"], pot_id, False)
            if result["ok"]:
                result.update(link_hybrid_plant(conn,row,result["plant_id"]))
            return result

    @mcp.tool()
    def name_hybrid(plant_id: int, name: str) -> dict:
        """为已经开过花的杂交植株命名，保留其亲本和育种来源。"""
        name = name.strip()
        if not 1 <= len(name) <= 24:
            return {"ok": False, "error": "品种名须为1至24字"}
        now = clock()
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            advance_garden(conn, now)
            if not sterile(conn, plant_id) or not discovery.has_bloom(conn, plant_id):
                return {"ok": False, "error": "只有已经开过花的杂交植株可以命名"}
            entry=pro_breeding.identify_plant(conn,plant_id,now)
            if entry is None:
                return {"ok":False,"error":"需要直接杂交育成的植株"}
            named=pro_breeding.name_cultivar(conn,entry,name)
            if not named["ok"]:
                return named
            conn.execute("UPDATE cultivars SET name=? WHERE plant_id=?", (name, plant_id))
            conn.execute("UPDATE flower_discoveries SET cultivar_name=? WHERE plant_id=?", (name, plant_id))
            return {"ok": True, "plant_id": plant_id, "cultivar": name}

    @mcp.tool()
    def inspect_hybrid_seed(seed_id: int) -> dict:
        """使用检测仪和一份试剂检测背包中的F1种子并匹配品种，已检测种子免费重查。"""
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row=conn.execute("SELECT * FROM hybrid_seeds WHERE id=? AND plant_id IS NULL AND transferred=0 AND nursery_sown=0",(seed_id,)).fetchone()
            if row is None:
                return {"ok":False,"error":"这颗种子不在背包"}
            if row["cultivar_id"]:
                return {"ok":True,"seed":pro_breeding.public_seed(conn,row),"reagent_used":0}
            if not conn.execute("SELECT 1 FROM inventory WHERE item_id='seed_trait_analyzer' AND quantity>=1").fetchone():
                return {"ok":False,"error":"需要种子性状检测仪"}
            if not conn.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id='seed_trait_reagent' AND quantity>=1").rowcount:
                return {"ok":False,"error":"背包缺少检测试剂"}
            species=pro_breeding.seed_origin(conn,row)["species_id"]
            cultivar_id=pro_breeding.discover(conn,species,json.loads(row["traits"]),clock().isoformat())
            conn.execute("UPDATE hybrid_seeds SET cultivar_id=? WHERE id=?",(cultivar_id,seed_id))
            row=conn.execute("SELECT * FROM hybrid_seeds WHERE id=?",(seed_id,)).fetchone()
            return {"ok":True,"seed":pro_breeding.public_seed(conn,row),"reagent_used":1}

    @mcp.tool()
    def get_cultivar_registry(species_id: str = "", offset: int = 0, limit: int = 20) -> dict:
        """分页查看已确认的杂交品种、首育发现者与命名权。单机使用独立登记册。"""
        offset,limit=max(0,offset),max(1,min(limit,100))
        with connect() as local:
            registry,owner=pro_breeding.scope(local)
            rows=registry.execute("""SELECT id FROM cultivar_registry
                WHERE (?='' OR species_id=?) ORDER BY id DESC LIMIT ? OFFSET ?""",
                (species_id,species_id,limit+1,offset)).fetchall()
            return {"ok":True,"entries":[pro_breeding.info(registry,r["id"],owner) for r in rows[:limit]],
                    "next_offset":offset+limit if len(rows)>limit else None}

    @mcp.tool()
    def name_registered_cultivar(cultivar_id: int, name: str) -> dict:
        """首育发现者为尚未命名的登记品种命名，每个登记名全局唯一。"""
        with connect() as local:
            local.execute("BEGIN IMMEDIATE")
            return pro_breeding.name_cultivar(local,cultivar_id,name)
