"""Prepaid warehouse, consignment and permanent keepsakes."""
from datetime import datetime, timedelta, timezone
from random import randint

from .db import connect
from .fair import fresh
from .seasons import WRAPS

RENT = {60: 20, 150: 45, 400: 100}
FREE = 20
COTTAGE = 3000
COTTAGE_SLOTS = 60
SCHEMA = """
CREATE TABLE IF NOT EXISTS warehouse (
 id INTEGER PRIMARY KEY CHECK(id=1), capacity INTEGER NOT NULL DEFAULT 20,
 expires TEXT, cottage INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO warehouse(id) VALUES(1);
CREATE TABLE IF NOT EXISTS consignments (
 bouquet_id INTEGER PRIMARY KEY REFERENCES bouquets(id), due TEXT NOT NULL,
 bonus REAL NOT NULL, settled TEXT, revenue REAL
);
CREATE TABLE IF NOT EXISTS keepsakes (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL,
 displayed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS keepsake_stems (
 dried_id INTEGER PRIMARY KEY REFERENCES dried_flowers(id),
 keepsake_id INTEGER NOT NULL REFERENCES keepsakes(id)
);
"""


def parse(value):
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def real_sale_time(c,due):
    from .engine import WORLD_REAL_AT
    target=parse(due)
    world_real_at=WORLD_REAL_AT.get()
    if world_real_at:
        return world_real_at(target).isoformat()
    has_clock=c.execute("SELECT 1 FROM sqlite_master WHERE name='garden_clock'").fetchone()
    clock=c.execute("SELECT * FROM garden_clock WHERE id=1").fetchone() if has_clock else None
    if clock is None:
        return target.isoformat()
    if not clock["speed"]:
        return None
    return (parse(clock["real_anchor"])+(target-parse(clock["game_anchor"]))/clock["speed"]).isoformat()


def grade(b, when):
    days = max(0, (when-parse(b["created_at"])).days)
    return max(0, round(b["score"]-3*days, 2))


def storage(c, now):
    w = c.execute("SELECT * FROM warehouse").fetchone()
    active = bool(w["expires"] and parse(w["expires"]) > now)
    cap = (w["capacity"] if active else FREE) + COTTAGE_SLOTS*w["cottage"]
    flowers, bouquets = c.execute("""SELECT (SELECT COUNT(*) FROM flowers WHERE status='inventory'),
        (SELECT COUNT(*) FROM bouquets WHERE status IN ('inventory','listed'))""").fetchone()
    used = flowers + bouquets
    return dict(capacity=cap, used=used, fresh_flower_slots=flowers, bouquet_slots=bouquets, available=max(0,cap-used), cottage=bool(w["cottage"]),
                expires=w["expires"] if active else None, rent_30_days=RENT, cottage_price=COTTAGE,
                cottage_added_slots=COTTAGE_SLOTS)


def bouquet_market_value(c,bouquet,offsets=None):
    from .engine import market_quote
    from .catalog import SPECIES
    from .bouquet_catalog import BOUQUETS
    from .breeding import flower_multiplier
    offsets={} if offsets is None else offsets
    stems=c.execute("""SELECT f.* FROM bouquet_flowers bf
        JOIN flowers f ON f.id=bf.flower_id WHERE bf.bouquet_id=? ORDER BY f.id""",(bouquet["id"],)).fetchall()
    if not stems:
        return bouquet["actual_price"]
    value=0
    species=set()
    for stem in stems:
        key=stem["species_id"]
        species.add(key)
        price=market_quote("flower:"+key,SPECIES[key]["base_flower_price"],conn=c,offset=offsets.get(key,0))
        offsets[key]=offsets.get(key,0)+1
        value += price*stem["score"]/100*flower_multiplier(c,stem)
    recipe=BOUQUETS.get(bouquet["recipe_id"],BOUQUETS["florist_mix"])
    return round(value*recipe["market_multiplier"]*(1+min(3,len(species)-1)*.03),2)


def settle(c, now, ledger):
    """Caller holds the write lock. Price offline sales at the promised sale time."""
    sales = []
    offsets={}
    rows = c.execute("""SELECT b.*,s.due,s.bonus FROM bouquets b LEFT JOIN consignments s
        ON b.id=s.bouquet_id WHERE b.status IN ('inventory','listed') ORDER BY s.due,b.id""").fetchall()
    for b in rows:
        due = parse(b["due"]) if b["due"] else None
        score = grade(b, min(now,due) if due else now)
        if score == 0:
            c.execute("UPDATE bouquets SET status='spoiled',score=0,actual_price=0 WHERE id=?", (b["id"],))
            if due:
                c.execute("UPDATE consignments SET settled=?,revenue=0 WHERE bouquet_id=?",
                          (now.isoformat(),b["id"]))
        elif due and now >= due:
            from .engine import WORLD_SALES
            value=round(bouquet_market_value(c,b,offsets if WORLD_SALES.get() else None)*score/b["score"]*(1+b["bonus"]),2)
            from .engine import record_local_sale
            for stem in c.execute("""SELECT f.species_id,count(*) FROM bouquet_flowers bf
                JOIN flowers f ON f.id=bf.flower_id WHERE bf.bouquet_id=? GROUP BY f.species_id""",(b["id"],)):
                record_local_sale(c,"flower:"+stem[0],stem[1],due)
            ledger(c,"sale",f"寄售花束 #{b['id']}",value)
            c.execute("UPDATE bouquets SET status='sold',score=?,actual_price=? WHERE id=?",
                      (score,value,b["id"]))
            c.execute("UPDATE consignments SET settled=?,revenue=? WHERE bouquet_id=?",
                      (now.isoformat(),value,b["id"]))
            sales.append(dict(bouquet_id=b["id"],revenue=value,score=score))
    return sales


def register(mcp, clock, ledger, balance):
    @mcp.tool()
    def clear_wilted_flowers() -> dict:
        """清理全部零分散花，释放仓位。想留纪念的请先制成干花。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            ids = [f["id"] for f in c.execute("SELECT * FROM flowers WHERE status='inventory'")
                   if fresh(f,now)["score"]<=0]
            c.executemany("UPDATE flowers SET status='spoiled' WHERE id=?",[(i,) for i in ids])
            return dict(ok=True,cleared=ids,warehouse=storage(c,now))

    @mcp.tool()
    def get_warehouse() -> dict:
        """结算到期寄售，查询仓位、花束评分、月租、小屋与永久收藏。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            sales = settle(c,now,ledger)
            result = storage(c,now)
            bouquets = []
            for row in c.execute("""SELECT b.*,s.due FROM bouquets b LEFT JOIN consignments s
                     ON b.id=s.bouquet_id WHERE status IN ('inventory','listed')"""):
                bouquets.append(dict(id=row["id"],name=row["recipe_name"],status=row["status"],
                                     score=grade(row,now),due=row["due"],
                                     estimated_real_sale_at=real_sale_time(c,row["due"]) if row["due"] else None))
            gallery = [dict(k) for k in c.execute("SELECT * FROM keepsakes")]
            for k in gallery:
                k["stems"] = [dict(r) for r in c.execute("""SELECT d.id,d.dedication,f.species_id,f.score
                    FROM keepsake_stems s JOIN dried_flowers d ON d.id=s.dried_id
                    JOIN flowers f ON f.id=d.flower_id WHERE s.keepsake_id=?""",(k["id"],))]
            return dict(result, balance=balance(c), sales=sales, bouquets=bouquets, gallery=gallery,
                        game_time=now.isoformat())

    @mcp.tool()
    def rent_warehouse(capacity: int) -> dict:
        """预付30天租金。可同档续期，升级折抵剩余租金，降档须等到期。"""
        if capacity not in RENT:
            return dict(ok=False,error="可租 60、150、400 格")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            w = c.execute("SELECT * FROM warehouse").fetchone()
            end = parse(w["expires"]) if w["expires"] else now
            cost = RENT[capacity]
            if end > now and capacity < w["capacity"]:
                return dict(ok=False,error="到期后再降档，现有租期不变")
            if end > now and capacity > w["capacity"]:
                days = (end-now).total_seconds()/86400
                cost = max(.01,round((cost-RENT[w["capacity"]])*days/30,2))
            else:
                end = max(end,now)+timedelta(days=30)
            if balance(c)<cost:
                return dict(ok=False,error="花币不足",required=cost)
            ledger(c,"rent",f"租用仓库 {capacity} 格",-cost)
            c.execute("UPDATE warehouse SET capacity=?,expires=?", (capacity,end.isoformat()))
            return dict(storage(c,now),ok=True,cost=cost,balance=balance(c))

    @mcp.tool()
    def buy_cottage() -> dict:
        """购买永久小屋，基础售价3000花币，增加60格并解锁干花束陈列。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if storage(c,clock())["cottage"]:
                return dict(ok=False,error="已拥有小屋")
            from . import festival
            cost=festival.price(COTTAGE,festival.SHOP_FACTOR,clock())
            if balance(c)<cost:
                return dict(ok=False,error="花币不足",required=cost)
            c.execute("UPDATE warehouse SET cottage=1")
            return dict(ok=True,balance=ledger(c,"purchase","花园小屋",-cost),cost=cost)

    @mcp.tool()
    def make_dried_bouquet(dried_ids: list[int], name: str) -> dict:
        """用2至30份未成束的干花记录制作永久干花束，原寄语保留。"""
        name = name.strip()
        if not 1<=len(name)<=40 or not 2<=len(dried_ids)<=30 or len(set(dried_ids))!=len(dried_ids):
            return dict(ok=False,error="需要1至40字名称和2至30个不同的干花编号")
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            for i in dried_ids:
                if not c.execute("""SELECT 1 FROM dried_flowers d LEFT JOIN keepsake_stems k
                            ON d.id=k.dried_id WHERE d.id=? AND k.dried_id IS NULL""",(i,)).fetchone():
                    return dict(ok=False,error="干花不存在或已成束",dried_id=i)
            key = c.execute("INSERT INTO keepsakes(name,created) VALUES(?,?)",
                            (name,clock().isoformat())).lastrowid
            c.executemany("INSERT INTO keepsake_stems VALUES(?,?)",[(i,key) for i in dried_ids])
            return dict(ok=True,keepsake_id=key,permanent=True)

    @mcp.tool()
    def display_keepsake(keepsake_id: int, displayed: bool=True) -> dict:
        """将干花束摆进小屋或收回图册。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if not storage(c,clock())["cottage"]:
                return dict(ok=False,error="尚未购买小屋")
            if not c.execute("UPDATE keepsakes SET displayed=? WHERE id=?",
                             (int(displayed),keepsake_id)).rowcount:
                return dict(ok=False,error="未找到干花束")
            return dict(ok=True,displayed=displayed)


def consign(c, bouquet_id, now):
    b = c.execute("SELECT * FROM bouquets WHERE id=? AND status='inventory'",(bouquet_id,)).fetchone()
    if not b:
        return dict(ok=False,error="花束不存在、已寄售、已售出或已腐坏")
    wraps = c.execute("SELECT name FROM economy_assets WHERE kind='packaging' AND target_id=?",(bouquet_id,))
    bonus = max((WRAPS.get(x["name"],0) for x in wraps),default=0)
    due = now+timedelta(days=randint(1,3))
    c.execute("INSERT INTO consignments(bouquet_id,due,bonus) VALUES(?,?,?)",
              (bouquet_id,due.isoformat(),bonus))
    c.execute("UPDATE bouquets SET status='listed' WHERE id=?",(bouquet_id,))
    return dict(ok=True,status="listed",bouquet_id=bouquet_id,due=due.isoformat(),
                score=grade(b,now),packaging_bonus=bonus,revenue=None)
