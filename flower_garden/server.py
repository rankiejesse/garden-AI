from . import storage as warehouse
from .lifecycle import LIFESPANS, growth_preview, shop_lifecycle
from . import medicines, aid, discovery, irrigation, bees
import math
from .growth import snapshot as growth_snapshot
from .fair import fresh
from .seasons import CLASSIC_SHOW_FEE, CLASSIC_SHOW_THRESHOLDS, register_seasons, WRAPS, genes
from . import breeding, festival, pro_breeding
from mcp.server.fastmcp import FastMCP
from datetime import datetime, timedelta
import sqlite3
from .facilities import FLOWERHOUSE_TIERS, GRACE_DAYS, REMINDER_DAYS, settle as settle_rent
from . import facilities
from .db import init_db, connect, database_path
from .catalog import SPECIES, ITEMS
from .plant_health import ISSUES, active_issue_effects, plant_warnings
from .bouquet_catalog import BOUQUETS, bouquet_quote
from .engine import now_utc, simulate_all, simulate_plant, harvest_score, market_price, shared_pot_canopy_status, advance_garden, BLOOM_BOOST_MAX_HOURS, BLOOM_BOOST_EXTRA_RATE
from . import reproduction
from .environment import environment_at, balcony_settings
from . import care, expansion, fungi, gallery, loads, shop_usage
from .soil import soil_condition, soil_suitability, rotation_advice, record_soil_event, blend_soil_batch, SOIL_PROFILES, species_ph_range, species_drainage_range


def soil_requirements(species_id):
    return {"ph":species_ph_range(species_id),"drainage":species_drainage_range(species_id)}
from .seedlings import (advance_seedling, seedling_stage, development as seedling_development,
                        HARDEN_DAYS, HARDEN_HOURS, MIN_SESSION_HOURS, MAX_SESSION_HOURS)

mcp = FastMCP("Flower Garden")

def balance(conn):
    return float(conn.execute("SELECT coins FROM account WHERE id=1").fetchone()["coins"])

def ledger(conn, kind, description, amount):
    # Settle any missed aid dates before any new economic transaction.
    aid.settle(conn, now_utc())
    current = balance(conn)+amount
    conn.execute("UPDATE account SET coins=? WHERE id=1", (current,))
    conn.execute("INSERT INTO transactions(created_at,kind,description,amount,balance_after) VALUES(?,?,?,?,?)",
                 (now_utc().isoformat(),kind,description,amount,current))
    return current

def accrue_facility_rent(conn, now=None):
    """Accrue rent by elapsed real days; never auto-debit or punish missed logins."""
    now = now or now_utc()
    lease = conn.execute("SELECT * FROM facility_lease WHERE id=1 AND active=1").fetchone()
    if not lease:
        return 0.0
    if "real_checkpoint" in lease.keys():
        return settle_rent(conn,now) or 0.0
    last = datetime.fromisoformat(lease["last_accrued_at"])
    if last.tzinfo is None:
        last = last.replace(tzinfo=now.tzinfo)
    elapsed_days = max(0.0, (now-last).total_seconds()/86400)
    tier = FLOWERHOUSE_TIERS[lease["tier"]]
    fractional = float(lease["rent_fraction"]) if "rent_fraction" in lease.keys() else 0.0
    total = elapsed_days*tier["rent_per_day"] + fractional
    accrued = round(total, 2)
    remainder = total - accrued
    conn.execute("""UPDATE facility_lease
        SET rent_due=rent_due+?,rent_fraction=?,last_accrued_at=? WHERE id=1""",
        (accrued,remainder,now.isoformat()))
    return accrued

def facility_status(conn, now=None):
    lease=conn.execute("SELECT * FROM facility_lease WHERE id=1").fetchone()
    if not lease:
        return {"kind":"free_balcony","name":"免费阳台","rent_due":0.0,"rent_per_day":0.0}
    tier=FLOWERHOUSE_TIERS[lease["tier"]]
    from .engine import parse_dt
    debt_at = lease["debt_at"] if "debt_at" in lease.keys() else None
    days = max(0,((now or now_utc())-parse_dt(debt_at)).total_seconds()/86400) if debt_at else 0
    return {"kind":"leased","tier":lease["tier"],"name":tier["name"],
            "active":bool(lease["active"]),"rent_per_day":tier["rent_per_day"],
            "rent_due":round(float(lease["rent_due"]),2),
            "extra_area_m2":tier["extra_area_m2"],"extra_load_kg":tier["extra_load_kg"],
            "started_at":lease["started_at"], "arrears_flower_days":round(days,2),
            "grace_flower_days":GRACE_DAYS,
            "remaining_flower_days":round(max(0,GRACE_DAYS-days),2) if lease["active"] else 0,
            "rent_reminder":max((day for day in REMINDER_DAYS if day <= days),default=None) if lease["active"] else None,
            "terminated_at":lease["ended_at"] if "ended_at" in lease.keys() else None}

@mcp.tool()
def get_garden_status() -> dict:
    """查看资金、库存、花盆和植物；先补算离线生长。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        aid_status = aid.settle(c, now_utc())
        warehouse.settle(c,now_utc(),ledger)
        # A sale may have changed the balance since the aid draw.
        aid_status["balance"] = balance(c)
        if aid_status["balance"] >= aid.THRESHOLD:
            aid_status["eligible_today"] = False
        accrue_facility_rent(c)
        current_facility=facility_status(c)
    simulate_all()
    with connect() as c:
        pots=[]
        seedling_now = now_utc()
        seedling_temperature = float(environment_at(seedling_now,conn=c)["temperature"])
        capacity = loads.status(c)
        for row in c.execute("SELECT * FROM pots WHERE id>0 AND stored=0 ORDER BY id"):
            item=dict(row)
            item["weight_kg"]=round(capacity["pot_weights"][item["id"]],3)
            item["overflow"]=item["id"] in capacity["overflow_pots"]
            used,count=_pot_root_space(c,item["id"])
            item["plant_count"]=count
            item["root_space_used_l"]=round(used,2)
            item["root_space_remaining_l"]=round(max(0,float(item["soil_l"])-used),2)
            item["equipment"]=[dict(e) for e in c.execute("SELECT item_id,installed_at FROM pot_equipment WHERE pot_id=?", (item["id"],))]
            item["slow_feed"]=care.feed_status(c,item["soil_batch_id"])
            label=c.execute("SELECT label FROM garden_labels WHERE target='pot' AND target_id=?", (item["id"],)).fetchone()
            item["label"]=label[0] if label else None
            item["plants"]=[{"id":p["id"],"species_id":p["species_id"],"alive":bool(p["alive"])}
                            for p in c.execute("SELECT id,species_id,alive FROM plants WHERE pot_id=? AND uprooted=0 ORDER BY id",(item["id"],))]
            pots.append(item)
        boxes=fungi.boxes(c,now_utc())
        for box in boxes:
            box["overflow"]=box["box_id"] in capacity["overflow_boxes"]
        breeding_view=breeding.status(c,now_utc())
        return {"coins":balance(c),"gardener_aid":aid_status,"facility":current_facility,"warehouse":warehouse.storage(c,now_utc()),
          "festival":festival.status(now_utc()),
          "breeding":{"has_brush":breeding_view["has_brush"],"brushes":breeding_view["brushes"],"pods":breeding_view["pods"],
                      "seeds_in_bag":len(breeding_view["seeds"]),"first_discoveries":breeding_view["first_discoveries"]},
          "plants":[{**dict(x),"warnings":plant_warnings(c,x,now_utc()),"sterile":breeding.sterile(c,x["id"])}
                    for x in c.execute("SELECT * FROM plants WHERE pot_id>0 ORDER BY id")],
          "pots":pots, "irrigation":irrigation.status(c,now_utc()), "bees":bees.status(c,now_utc()),
          "seedling_trays":[dict(x) for x in c.execute("SELECT * FROM seedling_trays ORDER BY id")],
          "seedlings":[{"id":x["id"],"tray_id":x["tray_id"],"cell_index":x["cell_index"],
              "species_id":x["species_id"],"species":SPECIES[x["species_id"]]["name"],
              "stage":x["stage"],"age_days":round(float(x["age_hours"])/24,2),
              "health":round(float(x["health"]),2),"moisture":round(float(x["moisture"]),2),
              "status":x["status"],"label":x["label"],"sterile":x["hybrid_seed_id"] is not None,
              **seedling_development(x,seedling_now,seedling_temperature,x["dome_installed"])}
              for x in c.execute("""SELECT s.*,t.dome_installed FROM seedlings s JOIN seedling_trays t ON t.id=s.tray_id
                                    ORDER BY s.tray_id,s.cell_index""")],
          "inventory":get_inventory(), "fungus_boxes":boxes,
          "balcony_expansion":expansion.status(c), "stored_pots":stored_pots(c),
          "balcony_load":capacity, "stored_fungus_boxes":fungi.boxes(c,now_utc(),stored=True)}

@mcp.tool()
def get_collection() -> dict:
    """免费查看不剧透图鉴；补算生长，只展示解锁项与未解锁数量。"""
    simulate_all()
    with connect() as c:
        discovery.backfill(c)
        return discovery.summary(c)

@mcp.tool()
def claim_gardener_aid() -> dict:
    """查询园丁低保。花历每月5/10/15/20/25/30日，余额严格低于10时有50%机会获得1花币，每个判定日仅一次。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        return {"ok": True, **aid.settle(c, now_utc())}


# Optional economy features; records are additive for existing saves.
def _economy_table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS economy_assets (
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
        target_id INTEGER, cost REAL NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(kind,name,target_id))""")

@mcp.tool()
def get_extra_spending_catalog() -> dict:
    """查看额外消费项目；原有免费养护和干花保存仍可使用。"""
    now=now_utc()
    prices={"decoration":{"灯串":25,"风铃":15,"花园铭牌":20},
            "packaging":{"丝带":3,"礼盒":12,"花瓶":20},"memorial":{"干花相框":15,"纪念画框":25}}
    discounts={group:{label:festival.price(amount,festival.PACKAGING_FACTOR if group=="packaging"
                                           else festival.SHOP_FACTOR,now) for label,amount in items.items()}
               for group,items in prices.items()}
    return {"packaging_bonus":WRAPS,**discounts,"market_report":8,
            "exhibition":festival.price(CLASSIC_SHOW_FEE,festival.SHOW_FACTOR,now)}

@mcp.tool()
def purchase_garden_extra(kind: str, name: str, target_id: int=0) -> dict:
    """购买装饰、花束包装或干花相框，永久保存购买记录。"""
    prices=get_extra_spending_catalog()
    cost=prices.get(kind,{}).get(name) if kind in {"decoration","packaging","memorial"} else None
    if cost is None: return {"ok":False,"error":"未知商品"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        _economy_table(c)
        warehouse.settle(c,now_utc(),ledger)
        if kind=="packaging" and not c.execute("SELECT 1 FROM bouquets WHERE id=? AND status='inventory'",(target_id,)).fetchone():
            return {"ok":False,"error":"需要未出售的花束"}
        if kind=="memorial" and not c.execute("SELECT 1 FROM dried_flowers WHERE id=?",(target_id,)).fetchone():
            return {"ok":False,"error":"需要已有干花"}
        if kind=="decoration": target_id=0
        if c.execute("SELECT 1 FROM economy_assets WHERE kind=? AND name=? AND target_id=?",(kind,name,target_id)).fetchone():
            return {"ok":False,"error":"已购买"}
        if balance(c)<cost: return {"ok":False,"error":"花币不足"}
        c.execute("INSERT INTO economy_assets(kind,name,target_id,cost,created_at) VALUES(?,?,?,?,?)",(kind,name,target_id,cost,now_utc().isoformat()))
        ledger(c,"purchase",name,-cost)
        return {"ok":True,"cost":cost,"balance":balance(c)}

@mcp.tool()
def get_garden_extras() -> list[dict]:
    """查看已购买装饰、包装、纪念品和参展记录。"""
    with connect() as c:
        _economy_table(c)
        return [dict(x) for x in c.execute("SELECT * FROM economy_assets ORDER BY id")]

@mcp.tool()
def get_market_prices() -> dict:
    """查看单机独立行情，包括需求容量、基价与近七花历日销量。"""
    from . import market
    from .engine import local_sale_count
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        warehouse.settle(c,now,ledger)
        return {"ok":True,"items":market.rows(lambda item:local_sale_count(c,item,now),1)}


@mcp.tool()
def purchase_market_report() -> dict:
    """购买当前全部品种市场行情，不保证未来售价。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if balance(c)<8: return {"ok":False,"error":"花币不足"}
        prices={k:market_price(k,c) for k in SPECIES}
        ledger(c,"service","市场行情报告",-8)
        return {"ok":True,"cost":8,"prices":prices,"balance":balance(c)}

@mcp.tool()
def enter_flower_exhibition(flower_id: int) -> dict:
    """支付20花币参展，每朵花仅可参展一次；按品质获得纪念评定。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        _economy_table(c)
        f=c.execute("SELECT * FROM flowers WHERE id=? AND status='inventory'",(flower_id,)).fetchone()
        if not f: return {"ok":False,"error":"需要库存鲜花"}
        if c.execute("SELECT 1 FROM economy_assets WHERE kind='exhibition' AND target_id=?",(flower_id,)).fetchone():
            return {"ok":False,"error":"已参展"}
        f=fresh(f,now_utc())
        fee=festival.price(CLASSIC_SHOW_FEE,festival.SHOW_FACTOR,now_utc())
        if balance(c)<fee: return {"ok":False,"error":"花币不足"}
        grade=["金奖","银奖","铜奖","参展纪念"][sum(f["score"]<line for line in CLASSIC_SHOW_THRESHOLDS)]
        c.execute("INSERT INTO economy_assets(kind,name,target_id,cost,created_at) VALUES('exhibition',?,?,?,?)",(grade,flower_id,fee,now_utc().isoformat()))
        remaining=ledger(c,"exhibition","花展报名",-fee)
        return {"ok":True,"grade":grade,"score":f["score"],"cost":fee,"balance":remaining,
                "receipt":{"title":"单花纪念评定结果","grade":grade,"score":f["score"],"fee":fee,
                           "coins_delta":-fee,"balance":remaining,"flower_ids":[flower_id],"flowers_delta":0}}

@mcp.tool()
def purchase_soil_analysis(pot_id: int) -> dict:
    """支付15花币获得专业盆土检测报告，无需自备检测仪。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot or not pot["soil_batch_id"]:
            return {"ok":False,"error":"花盆不存在或尚未装土"}
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone()
        if not batch:
            return {"ok":False,"error":"土壤记录不存在"}
        if balance(c)<15:
            return {"ok":False,"error":"花币不足","required":15}
        ledger(c,"service","专业盆土检测", -15)
        return {"ok":True,"cost":15,"balance":balance(c),"pot_id":pot_id,
                "soil":dict(batch), "analysis":care.soil_report(c,pot_id,batch),
                "professional": {"rotation": [rotation_advice(c,pot_id,p[0]) for p in c.execute("SELECT DISTINCT species_id FROM plants WHERE pot_id=? AND alive=1", (pot_id,))],
                                 "pathogen_load":batch["disease_load"]}}

@mcp.tool()
def purchase_soil_sanitation(pot_id: int) -> dict:
    """支付花币处理空盆旧土，降低病原负荷；不能用于有活株的花盆。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot or not pot["soil_batch_id"]:
            return {"ok":False,"error":"花盆不存在或尚未装土"}
        if c.execute("SELECT 1 FROM plants WHERE pot_id=? AND uprooted=0",(pot_id,)).fetchone():
            return {"ok":False,"error":"请先清除盆内植株及残根"}
        cost=round(10+2*float(pot["soil_l"]),2)
        if balance(c)<cost:
            return {"ok":False,"error":"花币不足","required":cost}
        ledger(c,"service","空盆土壤消毒",-cost)
        c.execute("UPDATE soil_batches SET disease_load=disease_load*0.2 WHERE id=?",(pot["soil_batch_id"],))
        return {"ok":True,"cost":cost,"balance":balance(c),"pot_id":pot_id,"disease_reduction":0.8}

@mcp.tool()
def get_pot_canopy_status(pot_id: int) -> dict:
    """查看同盆植株的冠幅占地、拥挤程度和逐株遮阴影响。"""
    with connect() as c:
        pot=c.execute("SELECT id,item_id,footprint_cm2 FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot:
            return {"ok":False,"error":"花盆不存在"}
        status=shared_pot_canopy_status(c,pot_id)
        status.update({"ok":True,"pot_id":pot_id,"pot_item_id":pot["item_id"]})
        return status


@mcp.tool()
def install_pot_cover(pot_id: int, item_id: str, replace_item_id: str = "") -> dict:
    """为花盆安装遮阳网、防寒罩或防虫网，并影响盆内所有植株。"""
    item=ITEMS.get(item_id)
    if not item or item.get("kind")!="pot_cover":
        return {"ok":False,"error":"该商品不是花盆防护罩"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT id FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone():
            return {"ok":False,"error":"花盆不存在"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        if not inv or float(inv["quantity"])<1:
            return {"ok":False,"error":"防护用品库存不足"}
        if c.execute("SELECT id FROM pot_equipment WHERE pot_id=? AND item_id=?",(pot_id,item_id)).fetchone():
            return {"ok":False,"error":"该防护用品已经安装"}
        if replace_item_id and not c.execute("SELECT 1 FROM pot_equipment WHERE pot_id=? AND item_id=?",
                                           (pot_id, replace_item_id)).fetchone():
            return {"ok":False,"error":"待换下的罩没有安装"}
        advance_garden(c,now_utc())
        error = loads.check(c,loads.weight(item_id)-loads.weight(replace_item_id))
        if error:
            return error
        if replace_item_id:
            c.execute("DELETE FROM pot_equipment WHERE pot_id=? AND item_id=?", (pot_id,replace_item_id))
            c.execute("INSERT INTO inventory VALUES(?,1) ON CONFLICT(item_id) DO UPDATE SET quantity=quantity+1",
                      (replace_item_id,))
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(item_id,))
        c.execute("INSERT INTO pot_equipment(pot_id,item_id,durability,installed_at) VALUES(?,?,100,?)",
                  (pot_id,item_id,now_utc().isoformat()))
        return {"ok":True,"pot_id":pot_id,"item_id":item_id,"item":item["name"]}


@mcp.tool()
def install_plant_support(plant_id: int, item_id: str, replace: bool = False) -> dict:
    """给指定植株安装攀爬架或支撑杆，引导株型并提供直立支撑。"""
    item=ITEMS.get(item_id)
    if not item or item.get("kind")!="plant_support":
        return {"ok":False,"error":"该商品不是植株支架"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        plant=c.execute("SELECT id,alive FROM plants WHERE id=? AND uprooted=0",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"找不到存活的在盆植株"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        cost = .2 if item_id == "plant_stakes" else 1
        if not inv or inv["quantity"]+1e-9<cost:
            return {"ok":False,"error":"支架库存不足"}
        previous = c.execute("SELECT item_id FROM plant_equipment WHERE plant_id=?",(plant_id,)).fetchone()
        if previous and (not replace or previous["item_id"] == item_id):
            return {"ok":False,"error":"该植株已经安装支架"}
        advance_garden(c,now_utc())
        error = loads.check(c,loads.weight(item_id)-(loads.weight(previous["item_id"]) if previous else 0))
        if error:
            return error
        if previous:
            c.execute("DELETE FROM plant_equipment WHERE plant_id=?", (plant_id,))
            c.execute("INSERT INTO inventory VALUES(?,?) ON CONFLICT(item_id) DO UPDATE SET quantity=quantity+excluded.quantity",
                      (previous["item_id"], .2 if previous["item_id"] == "plant_stakes" else 1))
        c.execute("UPDATE inventory SET quantity=MAX(0,quantity-?) WHERE item_id=?",(cost,item_id))
        c.execute("INSERT INTO plant_equipment(plant_id,item_id,durability,installed_at) VALUES(?,?,100,?)",
                  (plant_id,item_id,now_utc().isoformat()))
        return {"ok":True,"plant_id":plant_id,"item_id":item_id,"item":item["name"],
                "supported_height_cm":item["height_cm"]}


@mcp.tool()
def apply_solid_fertilizer(pot_id: int, item_id: str, amount_g: float) -> dict:
    """向整盆土壤施用颗粒肥；按克扣库存，补充NPK/微量元素并给盆内植株少量营养。"""
    item=ITEMS.get(item_id)
    if not item or item.get("kind")!="solid_fertilizer":
        return {"ok":False,"error":"该商品不是颗粒肥"}
    if not 0 < amount_g <= float(item["grams"]):
        return {"ok":False,"error":f"单次用量必须在0至{item['grams']}g之间"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        if not pot["soil_batch_id"]: return {"ok":False,"error":"花盆尚未装入土壤"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        available=(float(inv["quantity"] or 0)*float(item["grams"])) if inv else 0
        if available+1e-9<amount_g: return {"ok":False,"error":"颗粒肥库存不足"}
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone()
        now = now_utc()
        advance_garden(c, now)
        dose=amount_g/100.0
        n,pv,k=item["npk"]
        if item_id == "fertilizer_slow":
            c.execute("INSERT INTO slow_feed(batch_id,started,ends,nitrogen,phosphorus,potassium) VALUES(?,?,?,?,?,?)",
                      (batch["id"], now.isoformat(), (now+timedelta(days=25)).isoformat(), n*dose,pv*dose,k*dose))
            n=pv=k=0

        iron=float(item.get("iron",0))*dose
        columns={row["name"] for row in c.execute("PRAGMA table_info(soil_batches)")}
        if "iron" in columns:
            c.execute("""UPDATE soil_batches SET nitrogen=MIN(100,nitrogen+?),
                phosphorus=MIN(100,phosphorus+?),potassium=MIN(100,potassium+?),
                iron=MIN(100,iron+?),salinity=MIN(100,salinity+?) WHERE id=?""",
                (n*dose,pv*dose,k*dose,iron,float(item["salinity"])*dose,batch["id"]))
        else:
            c.execute("""UPDATE soil_batches SET nitrogen=MIN(100,nitrogen+?),
                phosphorus=MIN(100,phosphorus+?),potassium=MIN(100,potassium+?),
                salinity=MIN(100,salinity+?) WHERE id=?""",
                (n*dose,pv*dose,k*dose,float(item["salinity"])*dose,batch["id"]))
        c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id=?",(amount_g/float(item["grams"]),item_id))
        plants=c.execute("SELECT id FROM plants WHERE pot_id=? AND alive=1 AND uprooted=0",(pot_id,)).fetchall()
        gain=0 if item_id in ("fertilizer_slow","fertilizer_iron") else min(8.0,amount_g*.015)
        for plant in plants:
            c.execute("UPDATE plants SET nutrients=MIN(100,nutrients+?) WHERE id=?",(gain,plant["id"]))
        c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,event_type,volume_l,detail,created_at)
            VALUES(?,?,'solid_fertilized',0,?,?)""",
            (pot_id,batch["id"],f"{item['name']} {amount_g:g}g；补充NPK/微量元素并增加盐分",now_utc().isoformat()))
        fresh=c.execute("SELECT nitrogen,phosphorus,potassium,salinity FROM soil_batches WHERE id=?",(batch["id"],)).fetchone()
        return {"ok":True,"pot_id":pot_id,"item":item["name"],"used_g":amount_g,
                "plants_fed":len(plants),"per_plant_nutrient_gain":round(gain,2),"soil":dict(fresh),"slow_feed":care.feed_status(c,batch["id"])}


@mcp.tool()
def inspect_soil_with_meter(pot_id: int) -> dict:
    """使用土壤检测仪读取盆土pH、NPK、盐分、有机质和排水状态。"""
    with connect() as c:
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        meter=c.execute("SELECT quantity FROM inventory WHERE item_id='soil_meter'").fetchone()
        if not meter or float(meter["quantity"])<1:
            return {"ok":False,"error":"需要先购买土壤检测仪"}
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone() if pot["soil_batch_id"] else None
        if not batch: return {"ok":False,"error":"花盆没有土壤批次"}
        plants=c.execute("SELECT id,water,nutrients FROM plants WHERE pot_id=? AND alive=1 AND uprooted=0",(pot_id,)).fetchall()
        return {"ok":True,"pot_id":pot_id,"soil":{k:batch[k] for k in
            ("ph","nitrogen","phosphorus","potassium","iron","salinity","organic_matter","drainage","aeration","disease_load")},
            "analysis":care.soil_report(c,pot_id,batch),
            "plants":[{"plant_id":p["id"],"water":p["water"],"nutrients":p["nutrients"]} for p in plants]}


@mcp.tool()
def get_pot_equipment(pot_id: int) -> dict:
    """查看花盆已安装的防护用品。"""
    with connect() as c:
        if not c.execute("SELECT id FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone():
            return {"ok":False,"error":"花盆不存在"}
        rows=c.execute("SELECT item_id,durability,installed_at FROM pot_equipment WHERE pot_id=? ORDER BY id",(pot_id,)).fetchall()
        return {"ok":True,"pot_id":pot_id,"equipment":[{"item_id":r["item_id"],
            "name":ITEMS.get(r["item_id"],{}).get("name",r["item_id"]),
            "permanent":True,"installed_at":r["installed_at"]} for r in rows],
            "sticky_trap":dict(trap) if (trap:=c.execute("SELECT expires,(expires>?) AS active FROM sticky_traps WHERE pot_id=?", (now_utc().isoformat(),pot_id)).fetchone()) else None}


@mcp.tool()
def get_species_catalog() -> list[dict]:
    """查看植物品种、偏好和理想条件下首次开花及各阶段耗时（花历小时）。"""
    return [{"species_id":k,**v,"growth_preview":growth_preview(k)} for k,v in SPECIES.items()]

def shop_catalog(assets=None, *, now=None):
    products = [{"item_id":k,**v,"weight_kg":loads.weight(k),**shop_usage.usage(k,v,mcp._tool_manager)} for k,v in ITEMS.items()]
    for product in products:
        if preview := shop_usage.product_growth(product):
            product["growth_preview"] = preview
        if species_id := product.get("species_id"):
            product["lifecycle"] = shop_lifecycle(species_id)
    entries=products + (expansion.shop_entries() if assets is None else assets)
    if now is None:
        return entries
    return [{**item,"base_price":item["price"],"price":festival.price(item["price"],festival.SHOP_FACTOR,now)}
            for item in entries]


@mcp.tool()
def get_shop_catalog(lifecycle: str = "all") -> list[dict] | dict:
    """查看商店；lifecycle 可选 all、annual 或 perennial，后两项只返回对应种子、种苗和种球。"""
    if lifecycle not in {"all","annual","perennial"}:
        return {"ok":False,"error":"生命周期筛选须为 all、annual 或 perennial"}
    if lifecycle!="all":
        return [item for item in shop_catalog([],now=now_utc()) if item.get("lifecycle",{}).get("type")==lifecycle]
    if database_path().is_file():
        with connect() as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='warehouse'").fetchone():
                owned = warehouse.storage(c,now_utc())["cottage"]
                return shop_catalog(expansion.shop_entries(expansion.status(c)["tiers"], cottage_owned=owned),now=now_utc())
    return shop_catalog(now=now_utc())


@mcp.tool()
def get_inventory() -> list[dict]:
    """查看库存。"""
    with connect() as c:
        items = [dict(x) for x in c.execute("SELECT i.*,coalesce(o.remaining,0) AS opened_units FROM inventory i LEFT JOIN opened_supplies o USING(item_id) WHERE i.quantity>0 OR o.remaining>0 ORDER BY item_id")]
        owned, mounted = c.execute("SELECT count(*),count(sketch_id) FROM sketch_frames").fetchone()
        if owned:
            items.append({"item_id":"sketch_frame","quantity":owned,"mounted":mounted,"available":owned-mounted})
        seeds = breeding.seed_count(c)
        if seeds:
            items.append({"item_id":"hybrid_seed","name":"杂交种子（F1，不可育）","quantity":seeds,
                          "unit":"颗","usage":"get_breeding_status 查询种子，sow_hybrid_seed 播种"})
        for item in items:
            definition = ITEMS.get(item["item_id"])
            if definition:
                if item["item_id"] == fungi.FRESH_COVER:
                    cutoff=(now_utc()-timedelta(days=fungi.COVER_DAYS)).isoformat()
                    expired=c.execute("SELECT count(*) FROM stored_fungus_covers WHERE installed_at<=?",
                                      (cutoff,)).fetchone()[0]
                    item["quantity"]=max(0,item["quantity"]-expired)
                if item["item_id"] == "plant_stakes":
                    item["stakes_available"] = round(item["quantity"]*5)
                item.update(name=definition["name"], **shop_usage.usage(item["item_id"], definition, mcp._tool_manager))
            if item["item_id"] == "watering_can" and item["quantity"] >= 1:
                row = c.execute("SELECT durability FROM watering_can_state WHERE id=1").fetchone()
                item["durability"] = row["durability"] if row else ITEMS["watering_can"]["durability"]
            if item["item_id"] == breeding.BRUSH:
                item["brushes"] = breeding.brush_stock(c)
        return [item for item in items if item["item_id"]!=fungi.FRESH_COVER or item["quantity"]>0]

@mcp.tool()
def buy_item(item_id: str, quantity: float=1) -> dict:
    """购买商店里的商品。土壤和改良颗粒按升，其他商品按整件；使用时按各商品单位消耗。"""
    if item_id not in ITEMS or not math.isfinite(quantity) or quantity<=0:
        return {"ok":False,"error":"商品不存在或数量无效"}
    item=ITEMS[item_id]
    if item["kind"] in ("water_tank", "drip_kit", "beehive", "bee_sugar", "bee_queen") and quantity != int(quantity):
        return {"ok":False,"error":"水箱、滴灌、蜂箱、蜂王与养蜂糖须按整件购买"}
    if item["kind"] not in ("soil", "amendment") and quantity != int(quantity):
        return {"ok":False,"error":"此商品须按整件购买"}
    cost=festival.price(float(item["price"])*quantity,festival.SHOP_FACTOR,now_utc())
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if item_id == "sketch_frame":
            owned = c.execute("SELECT count(*) FROM sketch_frames").fetchone()[0]
            if owned + quantity > gallery.MAX_FRAMES:
                return {"ok": False, "error": "每座阳台最多额外购买10个写生画框"}
            if balance(c) < cost:
                return {"ok": False, "error": "花币不足", "required": cost, "balance": balance(c)}
            c.executemany("INSERT INTO sketch_frames(id) VALUES(?)",
                          [(number,) for number in range(owned+1,owned+int(quantity)+1)])
            coins = ledger(c, "purchase", f"购买写生画框 × {quantity:g}", -cost)
            return {"ok": True, "balance": coins, "cost": cost, "frame_count": owned+int(quantity)}
        if item_id == "sketch_album":
            owned = c.execute("SELECT count(*) FROM sketch_albums").fetchone()[0]
            if owned + quantity > 2:
                return {"ok": False, "error": "每座阳台最多购买两本额外画册"}
            if balance(c) < cost:
                return {"ok": False, "error": "花币不足", "required": cost, "balance": balance(c)}
            c.executemany("INSERT INTO sketch_albums VALUES(?)",
                          [(number,) for number in range(2+owned, 2+owned+int(quantity))])
            coins = ledger(c, "purchase", f"购买写生画册 × {quantity:g}", -cost)
            return {"ok": True, "balance": coins, "cost": cost, "album_count": 1+owned+int(quantity),
                    "capacity": 100*(1+owned+int(quantity))}
        if item["kind"]=="beehive" and (quantity!=1 or c.execute("SELECT 1 FROM bee_hive").fetchone()
                or c.execute("SELECT 1 FROM inventory WHERE item_id='beehive' AND quantity>=1").fetchone()):
            return {"ok":False,"error":"每座花园只需一个永久蜂箱；蜂群离开后可重新引入"}
        if balance(c)<cost:
            return {"ok":False,"error":"花币不足","required":cost,"balance":balance(c)}
        if item.get("kind")=="treatment":
            if quantity != int(quantity):
                return {"ok":False,"error":"药剂须按整瓶购买"}
            medicines.sync(c,now_utc())
        ledger(c,"purchase",f"购买 {item['name']} × {quantity:g}",-cost)
        c.execute("INSERT OR IGNORE INTO inventory(item_id,quantity) VALUES(?,0)",(item_id,))
        c.execute("UPDATE inventory SET quantity=quantity+? WHERE item_id=?",(quantity,item_id))
        if item_id == breeding.BRUSH:
            breeding.add_brushes(c, int(quantity))
        if item.get("kind")=="treatment":
            medicines.sync(c,now_utc())
        return {"ok":True,"item":item["name"],"quantity":quantity,"cost":cost,"balance":balance(c)}

def _settle_irrigation(c, now):
    if bees.active_hive(c):
        advance_garden(c,now)
        return {p["id"] for p in c.execute("SELECT id FROM plants WHERE alive=1")}
    return irrigation.advance_connected(c,now)


@mcp.tool()
def get_bee_status() -> dict:
    """补算离线养蜂，查看蜜蜂、糖、捕捉冷却，以及当前产蜜倍率、进度和预计产出时间。"""
    simulate_all()
    with connect() as c:
        return {"ok":True,**bees.status(c,now_utc())}


def _consume_bee_item(c,item_id):
    return c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=? AND quantity>=1",
                     (item_id,)).rowcount==1


def _start_bee_food(c,now):
    # Prefer flowers; if there are none, use one explicit shop sugar portion.
    if bees.has_nectar(c):
        return True,None
    if _consume_bee_item(c,"bee_sugar"):
        return True,(now+timedelta(hours=bees.FOOD_HOURS)).isoformat()
    return False,None


@mcp.tool()
def install_beehive(x_cm: float | None = None, y_cm: float | None = None) -> dict:
    """部署40×40cm永久蜂箱（含蜂王与首群）；指定坐标或省略两坐标自动找空地；需花蜜或糖。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        if c.execute("SELECT 1 FROM bee_hive WHERE id=1").fetchone():
            return {"ok":False,"error":"已有蜂箱；离群后使用 restart_beehive"}
        if not c.execute("SELECT 1 FROM inventory WHERE item_id='beehive' AND quantity>=1").fetchone():
            return {"ok":False,"error":"请先购买蜂箱"}
        location=bees.choose_hive_position(c,x_cm,y_cm)
        if location is None:return {"ok":False,"error":"蜂箱需40×40cm空地；坐标无效、越界或与花盆重叠"}
        error = loads.new_placement_error(c,loads.weight("beehive"))
        if error:
            return error
        food,until=_start_bee_food(c,now)
        if not food:return {"ok":False,"error":"没有正在开花的花或库存糖，无法安置蜂群"}
        _consume_bee_item(c,"beehive")
        bees.ensure_stock(c)
        c.execute("""INSERT INTO bee_hive(id,active,installed_at,last_checked_at,sugar_until,x_cm,y_cm)
            VALUES(1,1,?,?,?,?,?)""",(now.isoformat(),now.isoformat(),until,*location))
        return {"ok":True, "used_sugar":bool(until),**bees.status(c,now)}


@mcp.tool()
def move_beehive(x_cm: float | None = None,y_cm: float | None = None) -> dict:
    """免费移动现有蜂箱或放置尚未定位的旧存档蜂箱；坐标需40×40cm独立空地。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        hive=c.execute("SELECT * FROM bee_hive WHERE id=1").fetchone()
        if not hive:return {"ok":False,"error":"尚未部署蜂箱"}
        accrue_facility_rent(c)
        error = loads.new_placement_error(c,loads.weight("beehive")) if hive["stored"] else None
        if error:
            return error
        loc=bees.choose_hive_position(c,x_cm,y_cm)
        if loc is None:return {"ok":False,"error":"蜂箱位置无效、越界或与花盆重叠"}
        advance_garden(c,now)
        if hive["stored"] or hive["x_cm"] is None or hive["y_cm"] is None:
            c.execute("UPDATE bee_hive SET stored=0,x_cm=?,y_cm=?,last_checked_at=? WHERE id=1",(*loc,now.isoformat()))
        else:
            c.execute("UPDATE bee_hive SET x_cm=?,y_cm=? WHERE id=1",loc)
        return {"ok":True,**bees.status(c,now)}


@mcp.tool()
def store_beehive() -> dict:
    """收纳蜂箱，保留蜂群和产蜜进度；收纳期间停止生产，糖的期限照常流逝。用 move_beehive 重新部署。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now_utc())
        if not c.execute("UPDATE bee_hive SET stored=1 WHERE id=1 AND stored=0").rowcount:
            return {"ok":False,"error":"没有可收纳的蜂箱"}
        return {"ok":True}


@mcp.tool()
def get_honey_catalog() -> list[dict]:
    """查看可生产的蜂蜜种类、当前每罐售价与已有库存（单机固定价、联机共享市场浮动）。"""
    simulate_all()
    with connect() as c:
        stocks={r["honey_type"]:r["quantity"] for r in bees.honey_inventory(c)}
        from .engine import market_quote
        return [{"honey_type":kind,**item,"price":market_quote("honey:"+kind,item["price"],conn=c),"quantity":stocks.get(kind,0)}
                for kind,item in bees.honey_catalog().items()]


@mcp.tool()
def quote_honey(honey_type:str,quantity:int=1)->dict:
    """预估整批蜂蜜收益。确认出售时重新计算。"""
    from .engine import market_quote
    item=bees.honey_catalog().get(honey_type)
    if not item or not 1<=quantity<=100000:
        return {"ok":False,"error":"蜂蜜种类或数量无效"}
    with connect() as c:
        return {"ok":True,"estimated_revenue":market_quote("honey:"+honey_type,item["price"],quantity,c)}


@mcp.tool()
def sell_honey(honey_type: str,quantity: int=1) -> dict:
    """出售已实际生产的蜂蜜；整罐计价，不自动出售，收入立即到账。"""
    catalog=bees.honey_catalog()
    if honey_type not in catalog or type(quantity) is not int or quantity<=0:
        return {"ok":False,"error":"蜂蜜种类或整罐数量无效"}
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        changed=c.execute("UPDATE bee_honey_stock SET quantity=quantity-? WHERE honey_type=? AND quantity>=?",
                         (quantity,honey_type,quantity)).rowcount
        if not changed:return {"ok":False,"error":"库存蜂蜜不足"}
        c.execute("""UPDATE received_honey SET quantity=min(quantity,
            (SELECT quantity FROM bee_honey_stock WHERE honey_type=?)) WHERE honey_type=?""",(honey_type,honey_type))
        item=catalog[honey_type]
        from .engine import honey_market_revenue, record_local_sale
        revenue=honey_market_revenue(honey_type,item["price"],quantity,c)
        record_local_sale(c,"honey:"+honey_type,quantity,now)
        coins=ledger(c,"honey_sale",f"出售 {item['name']} × {quantity}",revenue)
        return {"ok":True,"honey_type":honey_type,"name":item["name"],"quantity":quantity,
                "revenue":revenue,"balance":coins}


@mcp.tool()
def feed_bees(quantity: int = 1) -> dict:
    """提前或批量喂糖。默认1份，每份续5花历日，最多储备30花历日。超过上限或库存不足时整笔拒绝。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        result=bees.renew_sugar(c,now,quantity)
        return {**result,**bees.status(c,now)} if result["ok"] else result


@mcp.tool()
def capture_bee() -> dict:
    """有开放花朵时免费捕捉，通常成功率30%，园丁节50%。尝试后冷却5花历日。"""
    from .engine import parse_dt
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        bees.ensure_stock(c)
        stock=c.execute("SELECT * FROM bee_stock WHERE id=1").fetchone()
        if stock["last_capture_at"]:
            until=parse_dt(stock["last_capture_at"])+timedelta(hours=bees.FOOD_HOURS)
            if now<until:
                return {"ok":False,"error":"捕蜂冷却中","next_capture_at":until.isoformat()}
        if not bees.has_nectar(c):
            return {"ok":False,"error":"需要至少一株仍有开放鲜花的存活植物"}
        attempt=stock["capture_attempts"]+1
        caught=(bees.capture_roll(c,attempt,festival.CAPTURE_CHANCE) if festival.active(now)
                else bees.capture_roll(c,attempt))
        queen=caught and bees.capture_queen_roll(c,attempt)
        c.execute("""UPDATE bee_stock SET capture_attempts=?,last_capture_at=?,wild_bees=wild_bees+?
            WHERE id=1""",(attempt,now.isoformat(),int(caught and not queen)))
        if queen:
            c.execute("""INSERT INTO inventory(item_id,quantity) VALUES('bee_queen',1)
                ON CONFLICT(item_id) DO UPDATE SET quantity=quantity+1""")
        kind="queen" if queen else "worker" if caught else None
        message="成功捕获一只蜂王！" if queen else "成功捕获一只工蜂" if caught else "蜜蜂飞走了，捕捉失败"
        return {"ok":True,"caught":caught,"caught_kind":kind,"message":message,
                "receipt":{"title":message,"wild_bees_delta":int(caught and not queen),"queen_delta":int(queen),
                           "next_capture_at":(now+timedelta(hours=bees.FOOD_HOURS)).isoformat()},
                **bees.status(c,now)}


@mcp.tool()
def restart_beehive() -> dict:
    """蜂群离开后保留永久蜂箱，消耗一只购得或捕获的蜂王重新安置；须有花蜜或糖。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        hive=c.execute("SELECT * FROM bee_hive WHERE id=1").fetchone()
        if not hive or hive["active"]:
            return {"ok":False,"error":"需要一个已经离群的蜂箱"}
        if bees.hive_position(c) is None:return {"ok":False,"error":"先用 move_beehive 安放蜂箱"}
        if not c.execute("SELECT 1 FROM inventory WHERE item_id='bee_queen' AND quantity>=1").fetchone():
            return {"ok":False,"error":"需要一只蜂王（商店购买或捕获），工蜂不能繁殖蜂群"}
        food,until=_start_bee_food(c,now)
        if not food:return {"ok":False,"error":"没有花蜜或糖，无法重新安置蜂群"}
        _consume_bee_item(c,"bee_queen")
        c.execute("""UPDATE bee_hive SET active=1,last_checked_at=?,sugar_until=?,fed_hours=0,
            departed_at=NULL,honey_hours=0,nectar_mix='{}' WHERE id=1""",(now.isoformat(),until))
        return {"ok":True,"used_sugar":bool(until),**bees.status(c,now)}


def _wish_options(c,plant_id):
    p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
    if not p or not p["alive"] or p["uprooted"]:
        return {"ok":False,"error":"需要存活植株"}
    if discovery.has_bloom(c,plant_id) or p["stage"]=="flowering":
        return {"ok":False,"error":"已开花，不能再改变首次开花的花色"}
    if c.execute("SELECT 1 FROM cultivars WHERE plant_id=?",(plant_id,)).fetchone():
        return {"ok":False,"error":"限定、杂交、无性繁殖品种的遗传花色已固定；蜜蜂许愿仅适用于普通未开花植株"}
    if bees.wish_status(c,plant_id):
        return {"ok":False,"error":"本株已经许愿，不可叠加或更换代号"}
    n=len(bees.ranked_palette(p["species_id"]))
    bonus=festival.WISH_BONUS if festival.active(now_utc()) else bees.WISH_BONUS
    return {"ok":True,"plant_id":plant_id,"color_codes":list(range(1,n+1)),
            "rule":f"此品种普通自然花色共{n}种。代号1最常见，{n}最稀有；同概率按固定顺序编号。所选代号增加{bonus:g}个百分点，开花后揭晓。",
            "bonus_percentage_points":bonus}


@mcp.tool()
def get_bee_wish_options(plant_id: int) -> dict:
    """查看普通未开花植株的颜色稀有代号规则；不公开颜色名称、原始概率或对应关系。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        return _wish_options(c,plant_id)


@mcp.tool()
def use_bee(plant_id: int, color_code: int | None = None) -> dict:
    """首次开花前每株可许愿一次。通常增加2个百分点，园丁节增加4；省略代号查看规则。"""
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now)
        options=_wish_options(c,plant_id)
        if not options["ok"] or color_code is None:return options
        if type(color_code) is not int or color_code not in options["color_codes"]:
            return {"ok":False,"error":"代号无效",**{k:v for k,v in options.items() if k!="ok"}}
        bees.ensure_stock(c)
        stock=c.execute("SELECT * FROM bee_stock WHERE id=1").fetchone()
        source="raised" if stock["raised_bees"] else "wild" if stock["wild_bees"] else None
        if not source:return {"ok":False,"error":"没有可用蜜蜂"}
        species=c.execute("SELECT species_id FROM plants WHERE id=?",(plant_id,)).fetchone()[0]
        target=bees.ranked_palette(species)[color_code-1]
        c.execute("INSERT INTO bee_wishes VALUES(?,?,?,?,?)",(plant_id,color_code,target,now.isoformat(),source))
        if festival.active(now):
            c.execute("INSERT INTO bee_festival_wishes VALUES(?,?)",(plant_id,festival.WISH_BONUS))
        column="raised_bees" if source=="raised" else "wild_bees"
        c.execute(f"UPDATE bee_stock SET {column}={column}-1 WHERE id=1")
        return {**options,"color_code":color_code,"source":source,
                "available_bees":stock["raised_bees"]+stock["wild_bees"]-1,
                "hive":bees.status(c,now)["hive"],
                "message":"已许愿；具体花色开花后才揭晓，不保证获得目标花色"}


@mcp.tool()
def get_irrigation_status() -> dict:
    """查询永久储水箱、剩余水量、每盆滴灌设置、游戏时间到期日；补算离线灌溉。"""
    simulate_all()
    with connect() as c:
        return {"ok": True, **irrigation.status(c, now_utc())}


def _consume_irrigation_item(c, item_id):
    return c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=? AND quantity>=1",
                     (item_id,)).rowcount == 1


@mcp.tool()
def install_water_tank(item_id: str) -> dict:
    """部署已购储水箱；永久使用，初始为空，须免费补水。可部署多个。"""
    item = irrigation.TANK_ITEMS.get(item_id)
    if not item:
        return {"ok": False, "error": "不是储水箱商品"}
    now = now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        error = loads.new_placement_error(c,loads.weight(item_id))
        if error:
            return error
        if not _consume_irrigation_item(c, item_id):
            return {"ok": False, "error": "水箱库存不足，先 buy_item"}
        cur = c.execute("INSERT INTO irrigation_tanks(item_id,capacity_ml,installed_at) VALUES(?,?,?)",
                        (item_id,item["capacity_ml"],now.isoformat()))
        return {"ok":True,"tank_id":cur.lastrowid,"capacity_ml":item["capacity_ml"],"water_ml":0}


@mcp.tool()
def refill_water_tank(tank_id: int, amount_ml: float | None = None) -> dict:
    """免费补水；省略数量则补满。先按旧存水补算离线灌溉，不会倒补过去。"""
    if amount_ml is not None and (not math.isfinite(amount_ml) or amount_ml <= 0):
        return {"ok":False,"error":"补水量必须为有限正数"}
    now = now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM irrigation_tanks WHERE id=? AND stored=0", (tank_id,)).fetchone():
            return {"ok":False,"error":"水箱不存在"}
        _settle_irrigation(c,now)
        row=c.execute("SELECT * FROM irrigation_tanks WHERE id=?", (tank_id,)).fetchone()
        added=min(row["capacity_ml"]-row["water_ml"],
                  amount_ml if amount_ml is not None else row["capacity_ml"])
        accrue_facility_rent(c)
        added=min(added,loads.status(c)["remaining_kg"]*1000)
        if not added and row["water_ml"] < row["capacity_ml"]:
            return {"ok":False,"error":"阳台承重不足，无法补水"}
        value=row["water_ml"]+added
        c.execute("UPDATE irrigation_tanks SET water_ml=? WHERE id=?",(value,tank_id))
        return {"ok":True,"tank_id":tank_id,"added_ml":round(added,3),"water_ml":round(value,3),
                "capacity_ml":row["capacity_ml"],"weight_kg":round(loads.weight(row["item_id"])+value/1000,3)}


@mcp.tool()
def drain_water_tank(tank_id: int, amount_ml: float | None = None) -> dict:
    """排出水箱的部分或全部储水，减轻承重。"""
    if amount_ml is not None and (not math.isfinite(amount_ml) or amount_ml <= 0):
        return {"ok":False,"error":"排水量必须为有限正数"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        _settle_irrigation(c,now_utc())
        row=c.execute("SELECT water_ml FROM irrigation_tanks WHERE id=? AND stored=0",(tank_id,)).fetchone()
        if not row:
            return {"ok":False,"error":"找不到已部署的水箱"}
        kept=max(0,row["water_ml"]-amount_ml) if amount_ml is not None else 0
        c.execute("UPDATE irrigation_tanks SET water_ml=? WHERE id=?",(kept,tank_id))
        return {"ok":True,"water_ml":kept,"drained_ml":row["water_ml"]-kept}


@mcp.tool()
def store_water_tank(tank_id: int) -> dict:
    """收纳未连接滴灌的水箱，保留储水。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        _settle_irrigation(c,now_utc())
        if c.execute("SELECT 1 FROM pot_drips WHERE tank_id=?",(tank_id,)).fetchone():
            return {"ok":False,"error":"请先拆卸滴灌或改接其他水箱"}
        if not c.execute("UPDATE irrigation_tanks SET stored=1 WHERE id=? AND stored=0",(tank_id,)).rowcount:
            return {"ok":False,"error":"找不到已部署的水箱"}
        return {"ok":True}


@mcp.tool()
def place_stored_water_tank(tank_id: int) -> dict:
    """重新部署水箱，按空载加储水的实际重量校验。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM irrigation_tanks WHERE id=? AND stored=1",(tank_id,)).fetchone()
        if not row:
            return {"ok":False,"error":"找不到已收纳的水箱"}
        error=loads.new_placement_error(c,loads.tank_weight(row))
        if error:
            return error
        c.execute("UPDATE irrigation_tanks SET stored=0 WHERE id=?",(tank_id,))
        return {"ok":True}


@mcp.tool()
def install_drip(pot_id: int, tank_id: int) -> dict:
    """消耗一套已购滴灌，绑定一盆和一个水箱，5个游戏自然月后到期；到期后可重新安装。"""
    from .engine import parse_dt
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone():
            return {"ok":False,"error":"花盆不存在"}
        if not c.execute("SELECT 1 FROM irrigation_tanks WHERE id=? AND stored=0",(tank_id,)).fetchone():
            return {"ok":False,"error":"水箱不存在"}
        old=c.execute("SELECT * FROM pot_drips WHERE pot_id=?",(pot_id,)).fetchone()
        if old and now < parse_dt(old["expires_at"]):
            return {"ok":False,"error":"已有未到期的滴灌；可用 configure_drip 更换水箱或调整设置"}
        error = loads.check(c,0 if old else loads.weight("drip_kit"))
        if error:
            return error
        if not _consume_irrigation_item(c,"drip_kit"):
            return {"ok":False,"error":"滴灌库存不足，先 buy_item('drip_kit')"}
        # Settle the old system and unconnected plants before installation.
        connected=_settle_irrigation(c,now)
        for plant in c.execute("SELECT * FROM plants WHERE pot_id=? AND alive=1 AND uprooted=0",(pot_id,)).fetchall():
            if plant["id"] not in connected:
                simulate_plant(c,plant,now)
        until=irrigation.expiry(now).isoformat()
        c.execute("""INSERT INTO pot_drips(pot_id,tank_id,installed_at,expires_at)
            VALUES(?,?,?,?) ON CONFLICT(pot_id) DO UPDATE SET tank_id=excluded.tank_id,
            installed_at=excluded.installed_at,expires_at=excluded.expires_at,enabled=1""",
            (pot_id,tank_id,now.isoformat(),until))
        return {"ok":True,**next(d for d in irrigation.status(c,now)["drips"] if d["pot_id"]==pot_id)}


@mcp.tool()
def configure_drip(pot_id: int, tank_id: int | None = None,
                   trigger_pct: float | None = None, target_pct: float | None = None,
                   enabled: bool | None = None) -> dict:
    """免费调整未到期的单盆滴灌开关、绑定水箱和水分阈值；不延长使用期限。"""
    from .engine import parse_dt
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM pot_drips WHERE pot_id=?",(pot_id,)).fetchone()
        if not row or now >= parse_dt(row["expires_at"]):
            return {"ok":False,"error":"没有未到期的滴灌"}
        tank_id=row["tank_id"] if tank_id is None else tank_id
        trigger=row["trigger_pct"] if trigger_pct is None else trigger_pct
        target=row["target_pct"] if target_pct is None else target_pct
        if not irrigation.valid_thresholds(trigger,target):
            return {"ok":False,"error":"需要 0≤启动阈值<目标水分≤100"}
        if not c.execute("SELECT 1 FROM irrigation_tanks WHERE id=? AND stored=0",(tank_id,)).fetchone():
            return {"ok":False,"error":"水箱不存在"}
        _settle_irrigation(c,now)
        c.execute("UPDATE pot_drips SET tank_id=?,trigger_pct=?,target_pct=?,enabled=? WHERE pot_id=?",
                  (tank_id,trigger,target,row["enabled"] if enabled is None else int(enabled),pot_id))
        return {"ok":True,**next(d for d in irrigation.status(c,now)["drips"] if d["pot_id"]==pot_id)}


def pot_placement_error(c, item_id, footprint_cm2, placement_load, x_cm, y_cm, hang_height_cm, *, moving_id=None):
    accrue_facility_rent(c)
    settings=balcony_settings(c)
    side=(float(settings["floor_area_m2"])*10000)**0.5
    width=footprint_cm2**0.5
    if not math.isfinite(x_cm) or not math.isfinite(y_cm) or x_cm<0 or y_cm<0 or x_cm+width>side or y_cm+width>side:
        return {"ok":False,"error":"花盆超出阳台可用边界"}
    if not math.isfinite(hang_height_cm) or (hang_height_cm != 0 and (
        item_id != "pot_hanging" or not 100 <= hang_height_cm <= settings["height_m"]*100-25
    )):
        return {"ok":False,"error":"仅吊盆可在100cm以上悬挂，且须保留顶部净距"}
    if hang_height_cm == 0 and (bees.overlaps_hive(c,x_cm,y_cm,width) or fungi.overlaps(c,x_cm,y_cm,width)):
        return {"ok":False,"error":"与现有蜂箱或菌菇培养箱空间重叠"}
    overlap=c.execute("""SELECT id FROM pots WHERE
        id>0 AND stored=0 AND id<>? AND abs(hang_height_cm-?)<100 AND
        NOT (x_cm+?<=? OR ?+?<=x_cm OR y_cm+?<=? OR ?+?<=y_cm)""",
        (moving_id or 0,hang_height_cm,width,x_cm,x_cm,width,width,y_cm,y_cm,width)).fetchone()
    if overlap:
        return {"ok":False,"error":f"与现有花盆 #{overlap['id']} 空间重叠"}
    return loads.new_placement_error(c,placement_load) if moving_id is None else None


@mcp.tool()
def move_pot(pot_id: int, x_cm: float, y_cm: float, hang_height_cm: float | None = None) -> dict:
    """移动已摆放的花盆，保留盆土、所有植株及设备。可将超额花盆搬回合法区域。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot=c.execute("SELECT * FROM pots WHERE id=? AND id>0 AND stored=0",(pot_id,)).fetchone()
        if not pot:
            return {"ok":False,"error":"找不到已摆放的花盆"}
        height=pot["hang_height_cm"] if hang_height_cm is None else hang_height_cm
        error=pot_placement_error(c,pot["item_id"],pot["footprint_cm2"],0,x_cm,y_cm,height,moving_id=pot_id)
        if error:
            return error
        advance_garden(c,now_utc())
        c.execute("UPDATE pots SET x_cm=?,y_cm=?,hang_height_cm=? WHERE id=?",(x_cm,y_cm,height,pot_id))
        return {"ok":True,"pot_id":pot_id}


@mcp.tool()
def create_pot(item_id: str, x_cm: float=0, y_cm: float=0, hang_height_cm: float=0) -> dict:
    """将库存花盆部署到阳台。"""
    item=ITEMS.get(item_id)
    if not item or item["kind"]!="pot":
        return {"ok":False,"error":"指定商品不是花盆"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        if not row or row["quantity"]<1:
            return {"ok":False,"error":"花盆库存不足"}
        error = pot_placement_error(c, item_id, item["footprint_cm2"], loads.weight(item_id),
                                    x_cm, y_cm, hang_height_cm)
        if error:
            return error
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(item_id,))
        cur=c.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm,hang_height_cm)
            VALUES(?,?,?,?,?,?,?,?)""",
          (item_id,item["capacity_l"],0,item["durability"],item["footprint_cm2"],x_cm,y_cm,hang_height_cm))
        return {"ok":True,"pot_id":cur.lastrowid,"capacity_l":item["capacity_l"],"hang_height_cm":hang_height_cm}

def stored_pots(c):
    rows = c.execute("""SELECT p.id AS pot_id,p.item_id,p.soil_l,p.capacity_l,p.footprint_cm2,
        p.hang_height_cm,p.durability,l.label
        FROM pots p LEFT JOIN garden_labels l ON l.target='pot' AND l.target_id=p.id
        WHERE p.id>0 AND p.stored=1 ORDER BY p.id""")
    return [{**dict(row), "name":ITEMS[row["item_id"]]["name"]} for row in rows]


@mcp.tool()
def list_stored_pots() -> dict:
    """查看已收起的花盆及随盆保存的原土，使用 place_stored_pot 重新摆放。"""
    with connect() as c:
        return {"ok":True, "pots":stored_pots(c)}


@mcp.tool()
def store_pot(pot_id: int) -> dict:
    """收起没有植株的花盆，同时保留原土、花盆标签和防护罩。先拆下滴灌。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot = c.execute("SELECT soil_l,stored FROM pots WHERE id=? AND id>0", (pot_id,)).fetchone()
        if not pot:
            return {"ok":False, "error":"找不到花盆"}
        if pot["stored"]:
            return {"ok":False, "error":"花盆已经收起"}
        if c.execute("SELECT 1 FROM plants WHERE pot_id=? AND uprooted=0", (pot_id,)).fetchone():
            return {"ok":False, "error":"盆里还有植株，清空后才能收起"}
        if c.execute("SELECT 1 FROM pot_drips WHERE pot_id=?", (pot_id,)).fetchone():
            return {"ok":False, "error":"请先拆下这个花盆的滴灌"}
        c.execute("DELETE FROM drip_pulses WHERE pot_id=?", (pot_id,))
        c.execute("UPDATE pots SET stored=1,occupied_by=NULL WHERE id=?", (pot_id,))
        return {"ok":True, "pot_id":pot_id, "soil_l":pot["soil_l"]}


@mcp.tool()
def place_stored_pot(pot_id: int, x_cm: float, y_cm: float, hang_height_cm: float | None = None) -> dict:
    """把收起的花盆连同原土放到新位置。默认保留原来的悬挂高度。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot = c.execute("SELECT * FROM pots WHERE id=? AND id>0 AND stored=1", (pot_id,)).fetchone()
        if not pot:
            return {"ok":False, "error":"找不到已收起的花盆"}
        height = pot["hang_height_cm"] if hang_height_cm is None else hang_height_cm
        load = loads.pot_weight(c,pot)
        error = pot_placement_error(c,pot["item_id"],pot["footprint_cm2"],load,x_cm,y_cm,height)
        if error:
            return error
        c.execute("UPDATE pots SET stored=0,x_cm=?,y_cm=?,hang_height_cm=? WHERE id=?", (x_cm,y_cm,height,pot_id))
        return {"ok":True, "pot_id":pot_id, "soil_l":pot["soil_l"], "hang_height_cm":height}


@mcp.tool()
def fill_pot(pot_id: int, soil_l: float, soil_item_id: str="soil_basic") -> dict:
    """向花盆补充基质；可为空盆填土，也可为已有植株适量覆土，不能超过盆容量。"""
    if soil_l<=0: return {"ok":False,"error":"土壤量必须大于零"}
    if soil_item_id not in SOIL_PROFILES: return {"ok":False,"error":"未知基质类型"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(soil_item_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        # Adding a small top-dressing layer is allowed around established plants;
        # replacing/removing the root-zone batch remains a separate empty-pot operation.
        if soil_l>pot["capacity_l"]-pot["soil_l"]+1e-9: return {"ok":False,"error":"超过花盆剩余容量"}
        if not inv or inv["quantity"]<soil_l: return {"ok":False,"error":"该类基质库存不足"}
        error = loads.check(c,soil_l*loads.SOIL_KG_L)
        if error:
            return error
        c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id=?",(soil_l,soil_item_id))
        batch_id=blend_soil_batch(c,pot,soil_item_id,soil_l)
        total=pot["soil_l"]+soil_l
        c.execute("UPDATE pots SET soil_l=?,soil_batch_id=? WHERE id=?",(total,batch_id,pot_id))
        c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,event_type,volume_l,detail,created_at)
            VALUES(?,?,'soil_added',?,?,?)""",
            (pot_id,batch_id,soil_l,f"添加{SOIL_PROFILES[soil_item_id]['name']}",now_utc().isoformat()))
        return {"ok":True,"pot_id":pot_id,"soil_l":total,"added_l":soil_l,
                "soil_type":SOIL_PROFILES[soil_item_id]["name"],"soil_batch_id":batch_id}

def _pot_root_space(c, pot_id: int) -> tuple[float, int]:
    """Return occupied mature-root allowance (70% of species root volume) and plant count."""
    rows=c.execute("SELECT species_id,root_volume_l FROM plants WHERE pot_id=? AND uprooted=0",(pot_id,)).fetchall()
    used=sum(max(float(row["root_volume_l"] or 0),float(SPECIES[row["species_id"]]["root_volume_l"]))*.7
             for row in rows)
    return used,len(rows)


@mcp.tool()
def plant_seed(species_id: str, pot_id: int) -> dict:
    """在花盆中种植；允许多株共盆，按每株根系空间需求与土壤体积限制数量。"""
    if species_id not in SPECIES: return {"ok":False,"error":"未知品种"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        return _plant(c, species_id, pot_id, True)


def _plant(c, species_id, pot_id, consume_seed):
    sp = SPECIES[species_id]
    root_space = sp["root_volume_l"] * .7
    pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
    if not pot: return {"ok":False,"error":"花盆不存在"}
    error = loads.planting_error(c,pot_id)
    if error:
        return error
    used,count=_pot_root_space(c,pot_id)
    if float(pot["soil_l"])+1e-9 < used+root_space:
        return {"ok":False,"error":f"根系空间不足：当前已使用{used:.2f}L，本株需要{root_space:.2f}L，花盆土壤共{pot['soil_l']:.2f}L"}
    if consume_seed:
        seed=f"seed_{species_id}"
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(seed,)).fetchone()
        if not inv or inv["quantity"]<1: return {"ok":False,"error":"种子库存不足"}
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(seed,))
    now=now_utc().isoformat()
    cur=c.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,root_volume_l)
                     VALUES(?,?,?,?,?)""",
                  (species_id,pot_id,now,now,sp["root_volume_l"]))
    c.execute("UPDATE pots SET occupied_by=COALESCE(occupied_by,?) WHERE id=?",(cur.lastrowid,pot_id))
    advice=rotation_advice(c,pot_id,species_id)
    pot_batch=c.execute("SELECT soil_batch_id FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
    if advice["risk"]=="high" and pot_batch and pot_batch["soil_batch_id"]:
        c.execute("UPDATE soil_batches SET disease_load=MIN(100,disease_load+6) WHERE id=?",
                  (pot_batch["soil_batch_id"],))
    record_soil_event(c,pot_id,cur.lastrowid,species_id,"crop_planted",f"种植{sp['name']}")
    new_used,new_count=_pot_root_space(c,pot_id)
    return {"ok":True,"plant_id":cur.lastrowid,"species":sp["name"],"stage":"seed",
            "pot_plant_count":new_count,"root_space_used_l":round(new_used,2),
            "root_space_remaining_l":round(max(0,float(pot["soil_l"])-new_used),2),
            "rotation":advice,"soil_disease_load_increased":advice["risk"]=="high"}

@mcp.tool()
def create_seedling_tray() -> dict:
    """消耗一个72穴育苗盘库存，创建可重复使用的育苗盘实例。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id='seedling_tray'").fetchone()
        if not inv or float(inv["quantity"])<1:
            return {"ok":False,"error":"育苗盘库存不足"}
        error = loads.new_placement_error(c,loads.weight("seedling_tray"))
        if error:
            return error
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id='seedling_tray'")
        now=now_utc().isoformat()
        cur=c.execute("INSERT INTO seedling_trays(cell_count,created_at) VALUES(72,?)",(now,))
        return {"ok":True,"tray_id":cur.lastrowid,"cell_count":72,"reusable":True}


@mcp.tool()
def store_seedling_tray(tray_id: int) -> dict:
    """收纳育苗盘，保留基质和保湿罩；有活苗须先移栽或清理。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        advance_garden(c,now_utc())
        if c.execute("SELECT 1 FROM seedlings WHERE tray_id=? AND status='active'",(tray_id,)).fetchone():
            return {"ok":False,"error":"先移栽或清理仍在育苗的植株"}
        if not c.execute("UPDATE seedling_trays SET stored=1 WHERE id=? AND stored=0",(tray_id,)).rowcount:
            return {"ok":False,"error":"找不到已部署的育苗盘"}
        return {"ok":True}


@mcp.tool()
def place_stored_seedling_tray(tray_id: int) -> dict:
    """按实际重量重新部署已收纳的育苗盘。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=? AND stored=1",(tray_id,)).fetchone()
        if not tray:
            return {"ok":False,"error":"找不到已收纳的育苗盘"}
        error=loads.new_placement_error(c,loads.tray_weight(c,tray))
        if error:
            return error
        c.execute("UPDATE seedling_trays SET stored=0 WHERE id=?",(tray_id,))
        return {"ok":True}


@mcp.tool()
def fill_seedling_tray(tray_id: int, soil_l: float=1.5) -> dict:
    """用无菌育苗基质填充育苗盘；72穴盘最多2L，推荐1.5L。"""
    if soil_l<=0 or soil_l>2.0:
        return {"ok":False,"error":"育苗基质用量需大于0且不超过2L"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=? AND stored=0",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        if float(tray["substrate_l"])>0:
            return {"ok":False,"error":"育苗盘已有基质，请先清理已完成的育苗盘"}
        active=c.execute("SELECT COUNT(*) n FROM seedlings WHERE tray_id=? AND status='active'",(tray_id,)).fetchone()["n"]
        if active: return {"ok":False,"error":"育苗盘仍有生长中的幼苗"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id='soil_seedling'").fetchone()
        if not inv or float(inv["quantity"])<soil_l:
            return {"ok":False,"error":"无菌育苗基质库存不足"}
        error = loads.check(c,soil_l*loads.SOIL_KG_L)
        if error:
            return error
        c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id='soil_seedling'",(soil_l,))
        c.execute("UPDATE seedling_trays SET substrate_l=? WHERE id=?",(soil_l,tray_id))
        return {"ok":True,"tray_id":tray_id,"substrate_l":soil_l,
                "filled_cells":72,"medium":"无菌育苗基质"}


@mcp.tool()
def install_seedling_dome(tray_id: int) -> dict:
    """为育苗盘安装保湿透明罩，降低育苗期水分蒸发。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=? AND stored=0",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        if tray["dome_installed"]: return {"ok":False,"error":"育苗盘已经安装保湿罩"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id='seedling_dome'").fetchone()
        if not inv or float(inv["quantity"])<1: return {"ok":False,"error":"保湿罩库存不足"}
        error = loads.check(c,loads.weight("seedling_dome"))
        if error:
            return error
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id='seedling_dome'")
        c.execute("UPDATE seedling_trays SET dome_installed=1 WHERE id=?",(tray_id,))
        return {"ok":True,"tray_id":tray_id,"dome_installed":True,
                "effect":"降低育苗期水分蒸发；幼苗出土后仍需及时检查并移除罩体"}


@mcp.tool()
def remove_seedling_dome(tray_id: int) -> dict:
    """移除育苗盘透明保湿罩；幼苗出土后应逐步增加通风。"""
    with connect() as c:
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=?",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        if not tray["dome_installed"]: return {"ok":False,"error":"育苗盘尚未安装保湿罩"}
        c.execute("UPDATE seedling_trays SET dome_installed=0 WHERE id=?",(tray_id,))
        c.execute("INSERT OR IGNORE INTO inventory(item_id,quantity) VALUES('seedling_dome',0)")
        c.execute("UPDATE inventory SET quantity=quantity+1 WHERE item_id='seedling_dome'")
        return {"ok":True,"tray_id":tray_id,"dome_installed":False,"returned_to_inventory":True}


@mcp.tool()
def sow_seedling(tray_id: int, species_id: str | None = None, cell_index: int = 0,
                 hybrid_seed_id: int | None = None) -> dict:
    """在育苗盘播种。指定 cell_index 和普通种子的 species_id，或以 hybrid_seed_id 选择背包中的 F1 种子。"""
    if (species_id is None)==(hybrid_seed_id is None):
        return {"ok":False,"error":"请选择一种普通种子或一颗杂交种子"}
    if cell_index<1 or cell_index>72: return {"ok":False,"error":"穴位编号必须在1至72之间"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=? AND stored=0",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        if float(tray["substrate_l"])<1.0: return {"ok":False,"error":"请先填充至少1L无菌育苗基质"}
        occupied=c.execute("SELECT id FROM seedlings WHERE tray_id=? AND cell_index=? AND status='active'",
                           (tray_id,cell_index)).fetchone()
        if occupied: return {"ok":False,"error":f"第{cell_index}穴已有生长中的幼苗"}
        if hybrid_seed_id is not None:
            hybrid=breeding.available_seed(c,hybrid_seed_id)
            if hybrid is None:
                return {"ok":False,"error":"这颗杂交种子不在背包，或仍在市场上架"}
            species_id=pro_breeding.seed_origin(c,hybrid)["species_id"]
            c.execute("UPDATE hybrid_seeds SET nursery_sown=1 WHERE id=?",(hybrid_seed_id,))
        else:
            if species_id not in SPECIES: return {"ok":False,"error":"未知品种"}
            if SPECIES[species_id]["propagation"]!="seed":
                return {"ok":False,"error":"该品种当前采用扦插或球根繁殖，不能使用种子育苗盘"}
            item_id=f"seed_{species_id}"
            inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
            if not inv or float(inv["quantity"])<1: return {"ok":False,"error":"对应品种种子库存不足"}
            c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(item_id,))
        now=now_utc().isoformat()
        cur=c.execute("""INSERT INTO seedlings(tray_id,cell_index,species_id,sown_at,last_simulated_at,
            stage,health,moisture,vigor,hybrid_seed_id) VALUES(?,?,?,?,?,'germinating',100,65,60,?)""",
            (tray_id,cell_index,species_id,now,now,hybrid_seed_id))
        return {"ok":True,"seedling_id":cur.lastrowid,"tray_id":tray_id,
                "cell_index":cell_index,"species":SPECIES[species_id]["name"],
                "stage":"germinating","sterile":hybrid_seed_id is not None,
                "estimated_germination_days":SPECIES[species_id]["germination_days"]}


@mcp.tool()
def water_seedling(seedling_id: int, amount_ml: float) -> dict:
    """为单穴幼苗补水；每毫升提升2.5点基质含水状态，建议少量多次。"""
    if amount_ml<=0 or amount_ml>30: return {"ok":False,"error":"单次补水需在0至30ml之间"}
    with connect() as c:
        seedling=c.execute("SELECT * FROM seedlings WHERE id=?",(seedling_id,)).fetchone()
        if not seedling or seedling["status"]!="active": return {"ok":False,"error":"幼苗不存在或已结束"}
        seedling=advance_seedling(c,seedling)
        if seedling["status"]!="active": return {"ok":False,"error":"幼苗已失败，无法继续补水"}
        moisture=min(100.0,float(seedling["moisture"])+amount_ml*2.5)
        c.execute("UPDATE seedlings SET moisture=? WHERE id=?",(moisture,seedling_id))
        return {"ok":True,"seedling_id":seedling_id,"moisture":round(moisture,2)}


@mcp.tool()
def assign_seedling_label(seedling_id: int, label: str) -> dict:
    """给幼苗添加品种/批次备注标签；首次使用时消耗一包20枚标签牌。"""
    label=(label or "").strip()
    if not label or len(label)>60: return {"ok":False,"error":"标签内容需为1至60个字符"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        seedling=c.execute("SELECT * FROM seedlings WHERE id=? AND status='active'",(seedling_id,)).fetchone()
        if not seedling: return {"ok":False,"error":"找不到生长中的幼苗"}
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=?",(seedling["tray_id"],)).fetchone()
        remaining=int(tray["labels_remaining"])
        if seedling["label"]:
            c.execute("UPDATE seedlings SET label=? WHERE id=?", (label, seedling_id))
            return {"ok": True, "seedling_id": seedling_id, "label": label, "labels_remaining": remaining}
        error=loads.check(c,loads.weight("plant_labels"))
        if error:
            return error
        if remaining<=0:
            inv=c.execute("SELECT quantity FROM inventory WHERE item_id='plant_labels'").fetchone()
            if not inv or float(inv["quantity"])<1: return {"ok":False,"error":"标签牌库存不足"}
            c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id='plant_labels'")
            remaining=20
        remaining-=1
        c.execute("UPDATE seedling_trays SET labels_remaining=? WHERE id=?",(remaining,seedling["tray_id"]))
        c.execute("UPDATE seedlings SET label=? WHERE id=?",(label,seedling_id))
        return {"ok":True,"seedling_id":seedling_id,"label":label,"labels_remaining":remaining}


@mcp.tool()
def get_seedling_status(seedling_id: int) -> dict:
    """查看单株幼苗的阶段、年龄、健康、水分、活力和炼苗进度。"""
    with connect() as c:
        seedling=c.execute("SELECT * FROM seedlings WHERE id=?",(seedling_id,)).fetchone()
        if not seedling: return {"ok":False,"error":"幼苗不存在"}
        now=now_utc()
        seedling=advance_seedling(c,seedling,now)
        tray=c.execute("SELECT dome_installed FROM seedling_trays WHERE id=?",(seedling["tray_id"],)).fetchone()
        development=seedling_development(seedling,now,float(environment_at(now,conn=c)["temperature"]),
                                         bool(tray and tray["dome_installed"]))
        return {"ok":True,"seedling_id":seedling_id,"species":SPECIES[seedling["species_id"]]["name"],**development,
            "tray_id":seedling["tray_id"],"cell_index":seedling["cell_index"],
            "sterile":seedling["hybrid_seed_id"] is not None,
            "stage":seedling["stage"],"age_days":round(float(seedling["age_hours"])/24,2),
            "health":round(float(seedling["health"]),2),"moisture":round(float(seedling["moisture"]),2),
            "vigor":round(float(seedling["vigor"]),2),"hardening_sessions":seedling["hardening_sessions"],
            "hardening_hours":seedling["hardening_hours"],"label":seedling["label"],
            "status":seedling["status"],"transplanted_plant_id":seedling["transplanted_plant_id"]}


@mcp.tool()
def get_seedling_tray_status(tray_id: int) -> dict:
    """查看育苗盘空穴数、罩体、基质和所有幼苗当前状态。"""
    with connect() as c:
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=?",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        rows=c.execute("SELECT * FROM seedlings WHERE tray_id=? ORDER BY cell_index,id",(tray_id,)).fetchall()
        now=now_utc()
        temperature=float(environment_at(now,conn=c)["temperature"])
        result=[]
        for row in rows:
            fresh=advance_seedling(c,row,now)
            result.append({"seedling_id":fresh["id"],"cell_index":fresh["cell_index"],
                "species":SPECIES[fresh["species_id"]]["name"],"stage":fresh["stage"],
                "health":round(float(fresh["health"]),1),"moisture":round(float(fresh["moisture"]),1),
                **seedling_development(fresh,now,temperature,tray["dome_installed"]),
                "status":fresh["status"],"label":fresh["label"],"sterile":fresh["hybrid_seed_id"] is not None})
        active=sum(1 for x in result if x["status"]=="active")
        return {"ok":True,"tray_id":tray_id,"cell_count":tray["cell_count"],
            "empty_cells":int(tray["cell_count"])-active,"substrate_l":tray["substrate_l"],
            "dome_installed":bool(tray["dome_installed"]),"labels_remaining":tray["labels_remaining"],
            "active_seedlings":active,"seedlings":result}


@mcp.tool()
def harden_seedling(seedling_id: int, exposure_hours: float=2) -> dict:
    """进行当天一次炼苗训练；每天逐步增加户外暴露，至少7个不同日期且累计14小时才可移栽。"""
    if not MIN_SESSION_HOURS<=exposure_hours<=MAX_SESSION_HOURS:
        return {"ok":False,"error":f"单次炼苗时长需在{MIN_SESSION_HOURS}至{MAX_SESSION_HOURS}小时之间"}
    with connect() as c:
        seedling=c.execute("SELECT * FROM seedlings WHERE id=?",(seedling_id,)).fetchone()
        if not seedling or seedling["status"]!="active": return {"ok":False,"error":"幼苗不存在或已结束"}
        now=now_utc()
        seedling=advance_seedling(c,seedling,now)
        tray=c.execute("SELECT dome_installed FROM seedling_trays WHERE id=?",(seedling["tray_id"],)).fetchone()
        temperature=float(environment_at(now,conn=c)["temperature"])
        status=seedling_development(seedling,now,temperature,bool(tray and tray["dome_installed"]))
        if not status["can_harden"]:
            return {"ok":False,"error":status["hardening_block"],"stage":seedling["stage"],
                    "temperature":temperature}
        today=(now+timedelta(hours=8)).date().isoformat()
        sessions=int(seedling["hardening_sessions"])+1
        hours=float(seedling["hardening_hours"])+exposure_hours
        stage=seedling_stage(seedling["species_id"],float(seedling["age_hours"]),sessions,hours)
        c.execute("""UPDATE seedlings SET hardening_sessions=?,hardening_hours=?,
            last_hardening_date=?,stage=? WHERE id=?""",
            (sessions,hours,today,stage,seedling_id))
        return {"ok":True,"seedling_id":seedling_id,"hardening_sessions":sessions,
            "hardening_hours":hours,"stage":stage,"transplant_ready":stage=="transplant_ready",
            "remaining_sessions":max(0,HARDEN_DAYS-sessions),"remaining_exposure_hours":max(0,HARDEN_HOURS-hours)}


@mcp.tool()
def transplant_seedling(seedling_id: int, destination_pot_id: int) -> dict:
    """将完成7日炼苗的幼苗移栽到阳台花盆；保留育苗年龄、健康和品种历史。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        seedling=c.execute("SELECT * FROM seedlings WHERE id=?",(seedling_id,)).fetchone()
        if not seedling or seedling["status"]!="active": return {"ok":False,"error":"幼苗不存在或已结束"}
        seedling=advance_seedling(c,seedling)
        if seedling["stage"]!="transplant_ready":
            return {"ok":False,"error":"幼苗尚未完成炼苗，不能移栽","stage":seedling["stage"],
                "hardening_sessions":seedling["hardening_sessions"],"hardening_hours":seedling["hardening_hours"]}
        species_id=seedling["species_id"]
        sp=SPECIES[species_id]
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(destination_pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"目标花盆不存在"}
        if not pot["soil_batch_id"] or float(pot["soil_l"])<=0:
            return {"ok":False,"error":"目标花盆尚未装土"}
        error = loads.planting_error(c,destination_pot_id)
        if error:
            return error
        used,count=_pot_root_space(c,destination_pot_id)
        root_space=float(sp["root_volume_l"])*.7
        if float(pot["soil_l"])+1e-9<used+root_space:
            return {"ok":False,"error":f"目标花盆根系空间不足：已使用{used:.2f}L，幼苗需要{root_space:.2f}L"}
        now=now_utc().isoformat()
        from .lifecycle import transplant_age, phase_for_age
        from .engine import dimension_targets
        age=transplant_age(species_id,seedling["age_hours"])
        stage=phase_for_age(species_id,age/24)
        height,canopy=dimension_targets(species_id,age/24)
        cur=c.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,age_hours,
            seeded_at,seedling_age_hours,stage,health,water,nutrients,root_volume_l,height_cm,canopy_cm)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (species_id,destination_pot_id,now,now,age,seedling["sown_at"],seedling["age_hours"],stage,
             seedling["health"],seedling["moisture"],45.0,sp["root_volume_l"],height,canopy))
        plant_id=cur.lastrowid
        hybrid_info={}
        if seedling["hybrid_seed_id"] is not None:
            hybrid=c.execute("SELECT * FROM hybrid_seeds WHERE id=?",(seedling["hybrid_seed_id"],)).fetchone()
            hybrid_info=breeding.link_hybrid_plant(c,hybrid,plant_id)
        c.execute("UPDATE pots SET occupied_by=COALESCE(occupied_by,?) WHERE id=?",(plant_id,destination_pot_id))
        advice=rotation_advice(c,destination_pot_id,species_id)
        if advice["risk"]=="high":
            c.execute("UPDATE soil_batches SET disease_load=MIN(100,disease_load+6) WHERE id=?",(pot["soil_batch_id"],))
        record_soil_event(c,destination_pot_id,plant_id,species_id,"crop_transplanted",
                          f"育苗盘第{seedling['cell_index']}穴幼苗移栽；{sp['name']}")
        c.execute("UPDATE seedlings SET status='transplanted',transplanted_plant_id=? WHERE id=?",
                  (plant_id,seedling_id))
        return {"ok":True,"seedling_id":seedling_id,"plant_id":plant_id,
            "species":sp["name"],"age_days":round(float(seedling["age_hours"])/24,2),
            "health":round(float(seedling["health"]),2),"destination_pot_id":destination_pot_id,
            "rotation":advice,"inherited_age_hours":age,"stage":stage,"height_cm":height,"canopy_cm":canopy,**hybrid_info}


@mcp.tool()
def discard_seedling(seedling_id: int) -> dict:
    """清除失败或不再需要的幼苗，保留其育苗历史供复盘。"""
    with connect() as c:
        seedling=c.execute("SELECT * FROM seedlings WHERE id=?",(seedling_id,)).fetchone()
        if not seedling or seedling["status"]!="active": return {"ok":False,"error":"幼苗不存在或已结束"}
        seedling=advance_seedling(c,seedling)
        if seedling["status"]!="active": return {"ok":False,"error":"幼苗已失败，无需再次清除"}
        c.execute("UPDATE seedlings SET status='discarded' WHERE id=?",(seedling_id,))
        return {"ok":True,"seedling_id":seedling_id,"outcome":"discarded",
            "history_preserved":True}


@mcp.tool()
def clean_seedling_tray(tray_id: int) -> dict:
    """清理已完成的育苗盘以便复用；先归档每穴育苗记录，不删除历史。"""
    with connect() as c:
        tray=c.execute("SELECT * FROM seedling_trays WHERE id=?",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        rows=c.execute("SELECT * FROM seedlings WHERE tray_id=?",(tray_id,)).fetchall()
        active=[row for row in rows if row["status"]=="active"]
        if active: return {"ok":False,"error":f"仍有{len(active)}株幼苗未移栽或清除"}
        now=now_utc().isoformat()
        for row in rows:
            c.execute("""INSERT INTO seedling_history(tray_id,cell_index,species_id,sown_at,
                completed_at,final_stage,final_health,final_vigor,outcome,label)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (tray_id,row["cell_index"],row["species_id"],row["sown_at"],now,row["stage"],
                 row["health"],row["vigor"],row["status"],row["label"]))
        c.execute("DELETE FROM seedlings WHERE tray_id=?",(tray_id,))
        c.execute("UPDATE seedling_trays SET substrate_l=0,labels_remaining=0 WHERE id=?",(tray_id,))
        return {"ok":True,"tray_id":tray_id,"archived_seedlings":len(rows),
            "ready_for_refill":True,"dome_installed":bool(tray["dome_installed"])}


@mcp.tool()
def get_seedling_history(tray_id: int) -> dict:
    """查看育苗盘历次使用记录，包括移栽、失败和主动清除的幼苗。"""
    with connect() as c:
        tray=c.execute("SELECT id FROM seedling_trays WHERE id=?",(tray_id,)).fetchone()
        if not tray: return {"ok":False,"error":"育苗盘不存在"}
        rows=c.execute("""SELECT * FROM seedling_history WHERE tray_id=?
            ORDER BY completed_at DESC,id DESC""",(tray_id,)).fetchall()
        return {"ok":True,"tray_id":tray_id,"total":len(rows),
            "history":[{"cell_index":r["cell_index"],"species":SPECIES[r["species_id"]]["name"],
                "sown_at":r["sown_at"],"completed_at":r["completed_at"],
                "final_stage":r["final_stage"],"health":r["final_health"],
                "vigor":r["final_vigor"],"outcome":r["outcome"],"label":r["label"]} for r in rows]}


@mcp.tool()
def get_propagation_status(plant_id: int) -> dict:
    """查看母株繁殖评分、繁殖方式和冷却剩余时间。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p:
            return {"ok":False,"error":"植物不存在"}
        now=now_utc()
        simulate_plant(c,p,now)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        return reproduction.status(c,p,now)

@mcp.tool()
def propagate_plant(mother_plant_id: int, destination_pot_id: int) -> dict:
    """母株首次进入花苞期后解锁，存活且非休眠、评分至少92才可繁殖。成功后按品种进入冷却。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        mother=c.execute("SELECT * FROM plants WHERE id=?",(mother_plant_id,)).fetchone()
        if not mother:
            return {"ok":False,"error":"母株不存在"}
        timestamp=now_utc()
        simulate_plant(c,mother,timestamp)
        mother=c.execute("SELECT * FROM plants WHERE id=?",(mother_plant_id,)).fetchone()
        eligibility=reproduction.status(c,mother,timestamp)
        if not eligibility["eligible"]:
            return {**eligibility,"ok":False,"error":"；".join(eligibility["unmet_conditions"])}
        sp=SPECIES[mother["species_id"]]
        days=eligibility["cooldown_days"]
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(destination_pot_id,)).fetchone()
        if not pot:
            return {"ok":False,"error":"目标花盆不存在"}
        error = loads.planting_error(c,destination_pot_id)
        if error:
            return error
        used,count=_pot_root_space(c,destination_pot_id)
        root_space=sp["root_volume_l"]*.7
        if float(pot["soil_l"])+1e-9 < used+root_space:
            return {"ok":False,"error":f"目标花盆根系空间不足：已使用{used:.2f}L，后代需要{root_space:.2f}L"}
        now=timestamp.isoformat()
        cur=c.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,stage,health,water,nutrients,root_volume_l)
                         VALUES(?,?,?,?,?,?,?,?,?)""",
                      (mother["species_id"],destination_pot_id,now,now,"seedling",90.0,55.0,60.0,sp["root_volume_l"]))
        child_id=cur.lastrowid
        copied=c.execute("INSERT INTO cultivars SELECT ?,name,color,form,scent,resistance,?,NULL FROM cultivars WHERE plant_id=?",
                  (child_id,mother_plant_id,mother_plant_id))
        if not copied.rowcount:
            c.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,?,NULL)",
                      (child_id,sp["name"],*genes(c,mother_plant_id),mother_plant_id))
        c.execute("UPDATE pots SET occupied_by=COALESCE(occupied_by,?) WHERE id=?",(child_id,destination_pot_id))
        # Successful propagation costs the mother a little condition and starts a long recovery period.
        c.execute("UPDATE plants SET last_propagated_at=?,propagation_unlocked=1,propagation_count=propagation_count+1,health=MAX(0,health-2) WHERE id=?",
                  (now,mother_plant_id))
        c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                  (now,mother_plant_id,"propagation",f"繁殖成功，后代植株 #{child_id}；母株进入{days}天冷却期"))
        return {"ok":True,"mother_plant_id":mother_plant_id,"offspring_plant_id":child_id,
                "species":sp["name"],"method":eligibility["propagation_method"],"mother_score":eligibility["mother_score"],
                "cooldown_days":days,"next_available_at":(timestamp+timedelta(days=days)).isoformat()}

@mcp.tool()
def water_plant(plant_id: int, amount_ml: float) -> dict:
    """免费手动给一株植物浇水，指定毫升数，不消耗浇水壶耐久。"""
    if not math.isfinite(amount_ml) or amount_ml<=0: return {"ok":False,"error":"浇水量必须是大于零的有限数值"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p: return {"ok":False,"error":"植物不存在"}
        simulate_plant(c,p)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p["alive"]: return {"ok":False,"error":"植物已死亡"}
        value=min(100,float(p["water"])+amount_ml*irrigation.WATER_PER_ML)
        c.execute("UPDATE plants SET water=? WHERE id=?",(value,plant_id))
        return {"ok":True,"plant_id":plant_id,"water":round(value,2)}


@mcp.tool()
def water_with_can(target_pct: float = 75, pot_id: int | None = None) -> dict:
    """用长嘴浇水壶自动补到目标湿度 0–100%，默认 75%。传 pot_id 只浇一盆，省略则浇全阳台。每盆只扣 1 点耐久。"""
    if not math.isfinite(target_pct) or not 0 <= target_pct <= 100:
        return {"ok": False, "error": "目标湿度须在 0～100%"}
    capacity = ITEMS["watering_can"]["durability"]
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if pot_id is not None and (pot_id <= 0 or not c.execute("SELECT 1 FROM pots WHERE id=? AND stored=0", (pot_id,)).fetchone()):
            return {"ok": False, "error": "花盆不存在"}
        stock = c.execute("SELECT quantity FROM inventory WHERE item_id='watering_can'").fetchone()
        cans = int(stock["quantity"]) if stock else 0
        state = c.execute("SELECT durability FROM watering_can_state WHERE id=1").fetchone()
        durability = (state["durability"] if state else capacity) if cans else 0
        advance_garden(c, now_utc())
        plants = c.execute(
            "SELECT p.id,p.pot_id,p.water,b.capacity_l FROM plants p JOIN pots b ON b.id=p.pot_id "
            "WHERE p.alive=1 AND p.uprooted=0 AND p.pot_id>0 "
            "AND (? IS NULL OR p.pot_id=?) ORDER BY p.pot_id,p.id", (pot_id, pot_id),
        ).fetchall()
        by_pot = {}
        for plant in plants:
            if plant["water"] < target_pct:
                by_pot.setdefault(plant["pot_id"], []).append(plant)
        if by_pot and cans == 0:
            return {"ok": False, "error": "没有可用的长嘴浇水壶，请先购买"}

        available = durability + capacity * (cans - 1) if cans else 0
        watered, pots_watered, skipped, pot_water = [], [], [], []
        for index, (pid, rows) in enumerate(by_pot.items()):
            if index >= available:
                skipped.append(pid)
                continue
            pots_watered.append(pid)
            inputs = []
            for plant in rows:
                amount = (target_pct - plant["water"]) / irrigation.WATER_PER_ML
                c.execute("UPDATE plants SET water=? WHERE id=?", (target_pct, plant["id"]))
                watered.append({"plant_id": plant["id"], "pot_id": pid, "water": target_pct,
                                "amount_ml": round(amount, 2)})
                inputs.append(amount)
            pot_water.append({"pot_id": pid, "amount_ml": round(max(inputs)*max(1, rows[0]["capacity_l"]/2), 2)})
        spent = len(pots_watered)
        broken = 0
        if spent:
            if spent >= durability:
                broken = 1 + (spent - durability) // capacity
            cans -= broken
            remaining = available - spent
            durability = remaining - capacity * (cans - 1) if cans else 0
            c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id='watering_can'", (broken,))
            c.execute("INSERT INTO watering_can_state VALUES(1,?) ON CONFLICT(id) "
                      "DO UPDATE SET durability=excluded.durability", (durability if cans else capacity,))
        return {"ok": True, "target_pct": target_pct, "watered": watered, "pots_watered": pots_watered, "pot_water": pot_water,
                "durability_spent": spent, "durability": durability, "cans_left": cans,
                "broken_cans": broken, "skipped_pot_ids": skipped}

@mcp.tool()
def apply_nutrient(plant_id: int, amount_ml: float, nutrient_item_id: str="nutrient_balanced") -> dict:
    """补充植株营养与土壤NPK；促花液另提供最多72游戏小时的1.5倍适宜状态花期推进。"""
    if amount_ml<=0: return {"ok":False,"error":"用量必须大于零"}
    if nutrient_item_id not in ("nutrient_balanced","nutrient_bloom"): return {"ok":False,"error":"不支持的肥料类型"}
    with connect() as c:
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p or not p["alive"]: return {"ok":False,"error":"植物不存在或已死亡"}
        simulate_plant(c,p)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p or not p["alive"]: return {"ok":False,"error":"植物在离线模拟期间已死亡，不能施肥"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(nutrient_item_id,)).fetchone()
        available=(inv["quantity"] if inv else 0)*100
        if available<amount_ml: return {"ok":False,"error":"对应营养液库存不足"}
        pot=c.execute("SELECT soil_batch_id FROM pots WHERE id=? AND stored=0",(p["pot_id"],)).fetchone()
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone() if pot and pot["soil_batch_id"] else None
        dose=amount_ml/100.0
        n,pv,k,plant_gain=(2.8,1.8,2.6,.12) if nutrient_item_id=="nutrient_balanced" else (1.2,3.2,3.8,.10)
        if batch:
            c.execute("""UPDATE soil_batches SET nitrogen=MIN(100,nitrogen+?),
                phosphorus=MIN(100,phosphorus+?),potassium=MIN(100,potassium+?),
                salinity=MIN(100,salinity+?) WHERE id=?""",
                (n*dose,pv*dose,k*dose,.9*dose,batch["id"]))
            c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,plant_id,crop_family,event_type,
                volume_l,detail,created_at) VALUES(?,?,?,?,?,?,?,?)""",
                (p["pot_id"],batch["id"],plant_id,None,"fertilized",0,
                 f"{nutrient_item_id} {amount_ml:g}ml；补充NPK并增加盐分",now_utc().isoformat()))
        c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id=?",(amount_ml/100,nutrient_item_id))
        new_nutrients=min(100,float(p["nutrients"])+amount_ml*plant_gain)
        boost = float(p["bloom_boost_hours"])
        if nutrient_item_id == "nutrient_bloom":
            boost = min(BLOOM_BOOST_MAX_HOURS, boost + dose*BLOOM_BOOST_MAX_HOURS)
        c.execute("UPDATE plants SET nutrients=?,bloom_boost_hours=? WHERE id=?",(new_nutrients,boost,plant_id))
        return {"ok":True,"plant_id":plant_id,"used_ml":amount_ml,"fertilizer":nutrient_item_id,
                "plant_nutrients":round(new_nutrients,2),"soil_npk_updated":bool(batch),
                "soil_salinity_increase":round(.9*dose,2) if batch else 0,
                "bloom_boost": {"remaining_game_hours":round(boost,2),
                                "rate_when_eligible":1+BLOOM_BOOST_EXTRA_RATE if boost>0 else 1}}

@mcp.tool()
def flush_soil(pot_id: int, water_l: float) -> dict:
    """用清水淋洗花盆降低盐分，同时少量淋失氮钾；排水差时效果较弱。"""
    if water_l<=0: return {"ok":False,"error":"淋洗水量必须大于零"}
    with connect() as c:
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        if not pot["soil_batch_id"]: return {"ok":False,"error":"花盆没有土壤批次"}
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone()
        efficacy=max(.05,min(.65,float(batch["drainage"])/100*water_l/max(1,float(pot["soil_l"])*2)))
        salt_drop=float(batch["salinity"])*efficacy
        n_loss=float(batch["nitrogen"])*efficacy*.08
        k_loss=float(batch["potassium"])*efficacy*.06
        c.execute("""UPDATE soil_batches SET salinity=MAX(0,salinity-?),
            nitrogen=MAX(0,nitrogen-?),potassium=MAX(0,potassium-?) WHERE id=?""",
            (salt_drop,n_loss,k_loss,batch["id"]))
        c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,event_type,volume_l,detail,created_at)
            VALUES(?,?,'soil_flushed',?,?,?)""",
            (pot_id,batch["id"],water_l,f"清水淋洗：盐分-{salt_drop:.2f}，氮-{n_loss:.2f}，钾-{k_loss:.2f}",now_utc().isoformat()))
        fresh=c.execute("SELECT * FROM soil_batches WHERE id=?",(batch["id"],)).fetchone()
        return {"ok":True,"pot_id":pot_id,"water_l":water_l,"salinity_reduced":round(salt_drop,2),
                "nitrogen_lost":round(n_loss,2),"potassium_lost":round(k_loss,2),
                "soil_condition":soil_condition(fresh)}

@mcp.tool()
def replace_soil(pot_id: int) -> dict:
    """清理空花盆中的旧土壤批次；有植物时必须先拔除，旧土不返还库存。"""
    with connect() as c:
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        plant_count=c.execute("SELECT COUNT(*) n FROM plants WHERE pot_id=? AND uprooted=0",(pot_id,)).fetchone()["n"]
        if plant_count: return {"ok":False,"error":"花盆仍有植物；请先逐株拔除，不能清空仍在生长的根区"}
        if not pot["soil_batch_id"]: return {"ok":False,"error":"花盆没有可更换的土壤"}
        old_batch=pot["soil_batch_id"]; old_volume=float(pot["soil_l"])
        c.execute("UPDATE soil_batches SET volume_l=0 WHERE id=?",(old_batch,))
        c.execute("UPDATE pots SET soil_l=0,soil_batch_id=NULL WHERE id=?",(pot_id,))
        c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,event_type,volume_l,detail,created_at)
            VALUES(?,?,'soil_replaced',?,'清理旧土壤；旧土不返还库存',?)""",
            (pot_id,old_batch,old_volume,now_utc().isoformat()))
        return {"ok":True,"pot_id":pot_id,"discarded_soil_l":old_volume,"ready_for_new_substrate":True}

@mcp.tool()
def inspect_plant(plant_id: int) -> dict:
    """查询植物状态并补算离线生长。"""
    with connect() as c:
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p: return {"ok":False,"error":"植物不存在"}
        simulate_plant(c,p)
        result=dict(c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone())
        result["color"]=discovery.public_color(c,plant_id)
        result["sterile"]=breeding.sterile(c,plant_id)
        result["registered_cultivar"]=pro_breeding.plant_info(c,plant_id) if result["sterile"] and discovery.has_bloom(c,plant_id) else None
        result["breeding"]=breeding.provenance(c,plant_id)
        result["seed_pods"]=breeding.status(c,now_utc(),plant_id)["pods"]
        result["warnings"]=plant_warnings(c,result,now_utc())
        result["support"]=care.support_status(c,plant_id).get("support")
        label=c.execute("SELECT label FROM garden_labels WHERE target='plant' AND target_id=?", (plant_id,)).fetchone()
        result["label"]=label[0] if label else None
        result["bee_wish"]=bees.wish_status(c,plant_id)
        result["growth_feedback"]=growth_snapshot(c,result,result["color"],now_utc())
        result["lifespan_days"]=LIFESPANS.get(result["species_id"])
        result["holding_flowers"]=bool(result["alive"] and result["flower_count"])
        result["bloom_boost"] = {"remaining_game_hours":round(float(result["bloom_boost_hours"]),2),
                                "rate_when_eligible":1+BLOOM_BOOST_EXTRA_RATE if result["bloom_boost_hours"]>0 else 1,
                                "gained_game_hours":round(float(result["bloom_bonus_hours"]),2)}
        result["is_isolated"]=bool(result.get("is_isolated",0))
        result["recovery_status"]={
            "recovery_progress":round(float(result.get("recovery_progress",0)),2),
            "resilience":round(float(result.get("resilience",100)),2),
            "leaf_damage":round(float(result.get("leaf_damage",0)),2),
            "recovery_ready":float(result.get("resilience",100))<100 or float(result.get("leaf_damage",0))>0
        }
        result["seasonal_status"]={
            "state":result.get("season_state","active"),
            "dormancy_days":round(float(result.get("dormancy_hours",0))/24,1),
            "winter_damage":round(float(result.get("winter_damage",0)),2),
            "last_wakeup_year":int(result.get("last_season_year",0))
        }
        result["active_preventions"]=[dict(row) for row in c.execute(
            "SELECT issue_id,strength,applied_at,expires_at FROM plant_preventions WHERE plant_id=? AND expires_at>? ORDER BY expires_at",
            (plant_id,now_utc().isoformat())).fetchall()]
        result["active_issues"]=[{
            "issue_id":row["issue_id"],"name":ISSUES[row["issue_id"]]["name"],
            "type":row["issue_type"],"severity":round(float(row["severity"]),1),
            "symptoms":ISSUES[row["issue_id"]]["symptoms"],
            "recommended_treatment":ISSUES[row["issue_id"]]["treatment"],
            "treatment_name":ITEMS[ISSUES[row["issue_id"]]["treatment"]]["name"]
        } for row in c.execute("SELECT * FROM plant_issues WHERE plant_id=? AND status='active' ORDER BY id",(plant_id,)).fetchall()]
        for issue in result["active_issues"]:
            discovery.discover_issue(c,issue["issue_id"],now_utc())
        result["disease_impact"] = {key: round(value, 2) for key, value in
                                    active_issue_effects(c, plant_id).items()}
        return result

@mcp.tool()
def preserve_flower(flower_id: int, dedication: str, image_url: str = None) -> dict:
    """将一朵未使用的库存鲜花制成永久干花纪念品，并保存专属寄语和可选图片链接。干花不可出售或用于普通花束。"""
    dedication=(dedication or "").strip()
    if not dedication:
        return {"ok":False,"error":"请为这朵花写一句寄语"}
    if len(dedication)>200:
        return {"ok":False,"error":"寄语最多200个字符"}
    if image_url is not None:
        image_url=image_url.strip()
        if image_url and not image_url.startswith(("https://","http://")):
            return {"ok":False,"error":"图片链接必须使用 http 或 https"}
        if not image_url:
            image_url=None
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        warehouse.settle(c,now_utc(),ledger)
        flower=c.execute("SELECT * FROM flowers WHERE id=?",(flower_id,)).fetchone()
        if not flower:
            return {"ok":False,"error":"找不到这朵花"}
        if flower["status"]!="inventory":
            return {"ok":False,"error":"只有尚未使用的库存鲜花可以制作干花"}
        now=now_utc().isoformat()
        try:
            cur=c.execute("""INSERT INTO dried_flowers(flower_id,preserved_at,dedication,image_url)
                VALUES(?,?,?,?)""",(flower_id,now,dedication,image_url))
        except sqlite3.IntegrityError:
            return {"ok":False,"error":"这朵花已经被保存，不能重复制作"}
        c.execute("UPDATE flowers SET status='dried' WHERE id=?",(flower_id,))
        return {"ok":True,"dried_flower_id":cur.lastrowid,"flower_id":flower_id,
                "species_id":flower["species_id"],"score":float(flower["score"]),
                "preserved_at":now,"dedication":dedication,"image_url":image_url,
                "permanent":True,"resellable":False}


@mcp.tool()
def get_dried_flower_album(limit: int = 100) -> list[dict]:
    """翻阅永久干花图册，按保存时间从新到旧返回花朵档案和寄语。"""
    limit=max(1,min(500,int(limit)))
    with connect() as c:
        rows=c.execute("""SELECT d.id AS dried_flower_id,d.flower_id,d.preserved_at,
            d.dedication,d.image_url,f.plant_id,f.species_id,f.harvested_at,f.score,
            g.source_garden,g.sender_garden,g.transfer_kind
            FROM dried_flowers d JOIN flowers f ON f.id=d.flower_id
            LEFT JOIN received_flower_origins g ON g.plant_id=f.plant_id
            ORDER BY d.preserved_at DESC,d.id DESC LIMIT ?""",(limit,)).fetchall()
        return [dict(row) for row in rows]


@mcp.tool()
def harvest_flowers(plant_id: int, flower_count: int=1) -> dict:
    """收获花朵，每朵独立评分并永久保存评分。"""
    if flower_count<1 or flower_count>20: return {"ok":False,"error":"数量须在1到20之间"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        warehouse.settle(c,now_utc(),ledger)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p: return {"ok":False,"error":"植物不存在"}
        simulate_plant(c,p)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p["alive"] or p["stage"]!="flowering": return {"ok":False,"error":"尚未进入花期或植物已死亡"}
        if p["flower_count"]<flower_count: return {"ok":False,"error":"可采收花朵不足"}
        room = warehouse.storage(c,now_utc())
        if flower_count > room["available"]:
            return dict(ok=False,error="仓库空间不足，花仍留在植株上",warehouse=room)
        scores=[]
        flower_ids=[]
        flower_damage = active_issue_effects(c, plant_id)["flower_damage"]
        for i in range(flower_count):
            variation=((plant_id*17+(p["flower_count"]-1-i)*13)%15)-7
            score=harvest_score(p["species_id"],p["health"],
              damage=min(100, max(0,8-variation)+flower_damage),
              openness=82+variation-.20*flower_damage,
              form=84+variation-.25*flower_damage,
              color=86+variation-.15*flower_damage,size=80+variation)
            scores.append(score)
            c.execute("INSERT INTO flowers(plant_id,species_id,harvested_at,score) VALUES(?,?,?,?)",
                      (plant_id,p["species_id"],now_utc().isoformat(),score))
            flower_ids.append(c.execute("SELECT last_insert_rowid()").fetchone()[0])
        from .lifecycle import FINAL_BLOOM_HARVESTED, is_final_bloom
        last_harvest=flower_count==p["flower_count"] and is_final_bloom(p)
        c.execute("""UPDATE plants SET flower_count=flower_count-?,
                     final_bloom_harvested=MAX(final_bloom_harvested,?) WHERE id=?""",
                  (flower_count,int(last_harvest),plant_id))
        return {"ok":True,"flower_ids":flower_ids,"plant_id":plant_id,"flowers_harvested":flower_count,
                "individual_scores":scores,**({"final_bloom_note":FINAL_BLOOM_HARVESTED} if last_harvest else {})}

@mcp.tool()
def uproot_plant(plant_id: int, confirm: bool = False) -> dict:
    """清理死亡植株，或使用 confirm=True 主动拔除存活植株；操作不可逆，损耗部分土壤，保留同盆其他植株。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not p:
            return {"ok":False,"error":"植物不存在"}
        if p["uprooted"]:
            return {"ok":False,"error":"植株已拔除"}
        simulate_plant(c,p)
        p=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        was_alive=bool(p["alive"])
        if was_alive and not confirm:
            return {"ok":False,"confirmation_required":True,"error":"植株仍然存活，拔除不可逆；确认后请传入 confirm=True"}
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(p["pot_id"],)).fetchone()
        lost=min(float(pot["soil_l"]),max(.05,float(pot["soil_l"])*.12))
        remaining=max(0,float(pot["soil_l"])-lost)
        c.execute("UPDATE plants SET uprooted=1, alive=0 WHERE id=?",(plant_id,))
        breeding.mother_lost(c,plant_id,now_utc())
        other=c.execute("SELECT id FROM plants WHERE pot_id=? AND id<>? AND alive=1 AND uprooted=0 ORDER BY id LIMIT 1",
                         (p["pot_id"],plant_id)).fetchone()
        c.execute("UPDATE pots SET occupied_by=?,soil_l=? WHERE id=?",
                  (other["id"] if other else None,remaining,p["pot_id"]))
        if pot["soil_batch_id"]:
            c.execute("UPDATE soil_batches SET volume_l=MAX(0,volume_l-?) WHERE id=?",
                      (lost,pot["soil_batch_id"]))
        from .soil import family_for
        c.execute("""INSERT INTO soil_history(pot_id,soil_batch_id,plant_id,crop_family,event_type,
            volume_l,detail,created_at) VALUES(?,?,?,?,?,?,?,?)""",
            (p["pot_id"],pot["soil_batch_id"],plant_id,family_for(p["species_id"]),
             "plant_uprooted",lost,"主动拔除存活植株" if was_alive else "拔除死亡植株，土壤损耗并释放花盆",now_utc().isoformat()))
        return {"ok":True,"plant_id":plant_id,"pot_id":p["pot_id"],
                "soil_lost":round(lost,3),"soil_remaining_l":round(remaining,3),
                "pot_released":other is None,"remaining_plants":int(c.execute("SELECT COUNT(*) n FROM plants WHERE pot_id=? AND id<>? AND alive=1 AND uprooted=0",(p["pot_id"],plant_id)).fetchone()["n"]),"history_preserved":True,"was_alive":was_alive}

@mcp.tool()
def get_gardener_festival() -> dict:
    """查看园丁节的花历日期、剩余时间与优惠。每月18日零点开始，21日零点结束。"""
    return {"ok":True,**festival.status(now_utc())}

@mcp.tool()
def get_bouquet_catalog() -> list[dict]:
    """查看可制作的花束款式、花材要求和描述。"""
    now=now_utc()
    return [{"recipe_id":key, **value, "base_packaging_cost":value["packaging_cost"],
             "packaging_cost":festival.price(value["packaging_cost"],festival.PACKAGING_FACTOR,now)}
            for key,value in BOUQUETS.items()]

@mcp.tool()
def quote_fresh_flower(flower_id: int) -> dict:
    """预览单枝鲜花直售收入。按该物种当前行情七折，再按鲜度及杂交溢价结算。"""
    with connect() as c:
        return _fresh_flower_quote(c,flower_id,now_utc())

FRESH_FLOWER_SALE_FACTOR = 0.70


def _fresh_flower_quote(c,flower_id,now):
    row=c.execute("SELECT * FROM flowers WHERE id=? AND status='inventory'",(flower_id,)).fetchone()
    if not row or (flower:=fresh(row,now))["score"]<=0:
        return {"ok":False,"error":"鲜花不存在、已被使用或已经枯萎"}
    species=row["species_id"]
    multiplier=breeding.flower_multiplier(c,row)
    current_price=market_price(species,c)
    value=round(current_price*FRESH_FLOWER_SALE_FACTOR*flower["score"]/100*multiplier,2)
    return {"ok":True,"flower_id":flower_id,"species_id":species,
            "market_price":current_price,"direct_sale_factor":FRESH_FLOWER_SALE_FACTOR,
            "breeding_multiplier":multiplier,"estimated_revenue":value}

@mcp.tool()
def sell_fresh_flower(flower_id: int) -> dict:
    """免包装直售一枝库存鲜花，即时到账。按原物种行情七折结算并计入销量。"""
    from .engine import record_local_sale
    now=now_utc()
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        quote=_fresh_flower_quote(c,flower_id,now)
        if not quote["ok"]:
            return quote
        c.execute("UPDATE flowers SET status='sold' WHERE id=?",(flower_id,))
        record_local_sale(c,"flower:"+quote["species_id"],1,now)
        amount=quote["estimated_revenue"]
        new_balance=ledger(c,"sale",f"出售鲜花 #{flower_id}",amount)
        return {**quote,"revenue":amount,"balance":new_balance,"receipt":{
            "title":"鲜花已售出","coins_delta":amount,"balance":new_balance,"flowers_delta":-1}}

@mcp.tool()
def make_bouquet(flower_ids: list[int], recipe_id: str = "florist_mix") -> dict:
    """逐枝计价、扣除基础包装费并锁定花材。"""
    return _assemble(flower_ids, recipe_id, True)


@mcp.tool()
def quote_bouquet(flower_ids: list[int], recipe_id: str = "florist_mix") -> dict:
    """预览花束售价及扣包装后的金额，不扣款也不占用鲜花。"""
    return _assemble(flower_ids, recipe_id, False)


def _assemble(flower_ids, recipe_id, commit):
    if not flower_ids or len(flower_ids)>30 or len(set(flower_ids))!=len(flower_ids):
        return {"ok":False,"error":"需提供1到30个不重复花朵ID"}
    recipe=BOUQUETS.get(recipe_id)
    if not recipe:
        return {"ok":False,"error":"未知花束款式，请先查看花束目录"}
    if not recipe["min_flowers"] <= len(flower_ids) <= recipe["max_flowers"]:
        return {"ok":False,"error":f"该款式需要{recipe['min_flowers']}到{recipe['max_flowers']}朵花"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        marks=",".join("?" for _ in flower_ids)
        rows=c.execute(f"SELECT * FROM flowers WHERE id IN ({marks})",flower_ids).fetchall()
        if len(rows)!=len(flower_ids) or any(x["status"]!="inventory" for x in rows):
            return {"ok":False,"error":"花朵不存在或已使用"}
        now = now_utc()
        rows = [fresh(r,now) for r in rows]
        if any(r["score"]<=0 for r in rows):
            return dict(ok=False,error="花材已枯萎")
        from .engine import market_quote
        offsets={}
        prices=[]
        for row in rows:
            key=row["species_id"]
            count=offsets.get(key,0)
            prices.append(market_quote("flower:"+key,SPECIES[key]["base_flower_price"],conn=c,offset=count)
                          * breeding.flower_multiplier(c,row))
            offsets[key]=count+1
        colors = [genes(c,r["plant_id"])[0] for r in rows] if recipe["colors"] else []
        quote = bouquet_quote(rows, recipe, {}, colors, stem_prices=prices)
        if not quote["ok"]:
            return quote
        cost = festival.price(quote["packaging_cost"],festival.PACKAGING_FACTOR,now)
        quote.update(packaging_cost=cost,after_packaging=round(quote["actual_price"]-cost,2))
        quote.update(recipe_id=recipe_id, recipe_name=recipe["name"], flower_count=len(rows),
                     affordable=balance(c)>=cost)
        if not commit:
            return quote
        if not quote["affordable"]:
            return {"ok":False, "error":"基础包装费不足", "required":cost}
        score,market,actual = quote["score"],quote["market_price"],quote["actual_price"]
        cur=c.execute("INSERT INTO bouquets(created_at,score,market_price,actual_price,recipe_id,recipe_name) VALUES(?,?,?,?,?,?)",
          (now_utc().isoformat(),score,market,actual,recipe_id,recipe["name"]))
        bid=cur.lastrowid
        for fid in flower_ids:
            c.execute("INSERT INTO bouquet_flowers(bouquet_id,flower_id) VALUES(?,?)",(bid,fid))
            c.execute("UPDATE flowers SET status='in_bouquet',bouquet_id=? WHERE id=?",(bid,fid))
        quote["balance"] = ledger(c,"purchase",f"基础包装 #{bid}",-cost)
        return dict(quote, bouquet_id=bid)

@mcp.tool()
def quote_bouquet_sale(bouquet_id:int)->dict:
    """按当前市场预估寄售收益。成交时按供需、花束鲜度和包装重新结算。"""
    with connect() as c:
        row=c.execute("SELECT * FROM bouquets WHERE id=? AND status='inventory'",(bouquet_id,)).fetchone()
        if not row or not warehouse.grade(row,now_utc()):
            return {"ok":False,"error":"没有可寄售的花束"}
        value=warehouse.bouquet_market_value(c,row)*warehouse.grade(row,now_utc())/row["score"]
        return {"ok":True,"estimated_revenue":round(value,2)}


@mcp.tool()
def sell_bouquet(bouquet_id: int) -> dict:
    """寄售鲜花束，随机1至3天后成交。用 get_warehouse 查询和结算。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        now = now_utc()
        warehouse.settle(c,now,ledger)
        _economy_table(c)
        return warehouse.consign(c,bouquet_id,now)

@mcp.tool()
def get_transactions(limit: int=20, sales_only: bool=False, before_id: int | None=None,
                     direction: str="all") -> list[dict] | dict:
    """查看所有资金变动。direction 可选 all、income、expense 或 sales，按记录 ID 向前翻页。"""
    if direction not in {"all","income","expense","sales"}:
        return {"ok":False,"error":"请选择全部、收入、支出或出售"}
    limit=max(1,min(100,limit))
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        warehouse.settle(c,now_utc(),ledger)
        return [dict(x) for x in c.execute("""SELECT * FROM transactions
            WHERE (? IS NULL OR id<?)
              AND (?<>'income' OR amount>0) AND (?<>'expense' OR amount<0)
              AND (NOT ? OR (amount>0 AND kind IN ('sale','fungus_sale','honey_sale','seed_sale')))
            ORDER BY id DESC LIMIT ?""",(before_id,before_id,direction,direction,sales_only or direction=="sales",limit))]



def expansion_overview(conn):
    settings = balcony_settings(conn)
    purchased = expansion.status(conn)
    return {**purchased, "floor_area_m2":settings["floor_area_m2"], "load_limit_kg":settings["load_limit_kg"]}


@mcp.tool()
def get_balcony_expansion() -> dict:
    """查看本阳台的永久外围扩容、售价、购买条件、总使用面积与承重。"""
    with connect() as c:
        return {"ok":True, **expansion_overview(c)}


@mcp.tool()
def buy_balcony_expansion(tier: int) -> dict:
    """一次性购买永久阳台扩容。tier=1 或 2，必须依次购买。无需租金，不退款。"""
    if type(tier) is not int or tier not in (1, 2):
        return {"ok":False, "error":"请选择第一层或第二层扩容"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        selected = expansion.status(c)["tiers"][tier - 1]
        if selected["state"] == "owned":
            return {"ok":False, "error":"已购买这一层扩容"}
        if selected["state"] == "locked":
            return {"ok":False, "error":"请先购买阳台外围第一层"}
        now = now_utc()
        price = festival.price(selected["price"],festival.SHOP_FACTOR,now)
        if balance(c) < price:
            return {"ok":False, "error":"花币不足", "required":price, "balance":balance(c)}
        # Complete elapsed cultivation using the previous layout before changing the boundary.
        fungi.advance(c, now)
        c.execute("INSERT INTO balcony_expansions VALUES (?,?)", (tier, now.isoformat()))
        remaining = ledger(c, "purchase", f'购买{selected["name"]}', -price)
        return {"ok":True, "cost":price, "balance":remaining, **expansion_overview(c)}


@mcp.tool()
def get_facility_status() -> dict:
    """查看免费阳台或花房租约、每日租金和累计应付租金。"""
    with connect() as c:
        accrue_facility_rent(c)
        return facility_status(c)

@mcp.tool()
def lease_flowerhouse(tier: str) -> dict:
    """租赁扩建花房。免费阳台无需租金；花房租金按现实天数累计，不自动扣款。"""
    if tier not in FLOWERHOUSE_TIERS:
        return {"ok":False,"error":"可选 small、medium、greenhouse"}
    spec=FLOWERHOUSE_TIERS[tier]
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        accrue_facility_rent(c)
        existing=c.execute("SELECT * FROM facility_lease WHERE id=1").fetchone()
        if existing and (existing["active"] or existing["rent_due"] > 0):
            return {"ok":False,"error":"已有花房租约，或仍有欠租需要结清"}
        if balance(c)<spec["setup_fee"]:
            return {"ok":False,"error":"花币不足以支付花房启用费",
                    "required":spec["setup_fee"],"balance":balance(c)}
        now=now_utc().isoformat()
        real_now=facilities.real_clock().isoformat()
        ledger(c,"facility_setup",f"租赁{spec['name']}启用费", -spec["setup_fee"])
        c.execute("""INSERT OR REPLACE INTO facility_lease
            (id,tier,active,started_at,last_accrued_at,rent_due,real_checkpoint,game_checkpoint)
            VALUES(1,?,1,?,?,0,?,?)""",(tier,now,now,real_now,now))
        return {"ok":True,"facility":spec["name"],"setup_fee":spec["setup_fee"],
                "rent_per_day":spec["rent_per_day"],"extra_area_m2":spec["extra_area_m2"],
                "extra_load_kg":spec["extra_load_kg"],"rent_due":0}

@mcp.tool()
def pay_facility_rent(amount: float=None) -> dict:
    """偿还已累计花房租金；可部分支付，不足余额不会导致自动破产。"""
    if amount is not None and (not math.isfinite(amount) or amount <= 0):
        return {"ok":False,"error":"支付金额必须为有限正数"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        accrue_facility_rent(c)
        lease=c.execute("SELECT * FROM facility_lease WHERE id=1").fetchone()
        if not lease:
            return {"ok":False,"error":"目前只有免费阳台，没有租金"}
        due=round(float(lease["rent_due"]),2)
        if due<=0:
            return {"ok":True,"paid":0,"rent_due":0,"balance":balance(c)}
        requested=due if amount is None else min(due,max(0,float(amount)))
        if requested<=0:
            return {"ok":False,"error":"支付金额必须大于零"}
        paid=math.floor(min(requested,balance(c))*100+1e-8)/100
        if paid<=0:
            return {"ok":False,"error":"花币余额不足","rent_due":due,"balance":balance(c)}
        ledger(c,"rent_payment","支付花房租金", -paid)
        remaining=round(due-paid,2)
        debt_at, intervals=facilities.oldest_after_payment(lease,paid,remaining)
        c.execute("""UPDATE facility_lease SET rent_due=?,debt_at=?,rent_intervals=?,
            rent_fraction=CASE WHEN ?=0 THEN 0 ELSE rent_fraction END WHERE id=1""",(remaining,debt_at,intervals,remaining))
        return {"ok":True,"paid":paid,"rent_due":remaining,"balance":balance(c)}

@mcp.tool()
def get_balcony_environment() -> dict:
    """查看当前阳台微气候、朝向、遮挡与场地参数。"""
    with connect() as c:
        return {"settings":balcony_settings(c),"current":environment_at(now_utc(),c)}

@mcp.tool()
def configure_balcony(orientation: str="south", shade_factor: float=0.15,
                      ventilation: float=0.7, rain_exposure: float=0.65,
                      floor_area_m2: float=4.0, height_m: float=2.6,
                      load_limit_kg: float=180.0) -> dict:
    """设置阳台朝向、遮挡、通风、雨水暴露、面积、高度和承重。"""
    if orientation not in ("north","south","east","west"):
        return {"ok":False,"error":"朝向必须为 north/south/east/west"}
    if not 0<=shade_factor<=0.9 or not 0<=ventilation<=1 or not 0<=rain_exposure<=1:
        return {"ok":False,"error":"遮挡、通风和雨水暴露参数超出范围"}
    if not all(math.isfinite(x) and x>0 for x in (floor_area_m2,height_m,load_limit_kg)):
        return {"ok":False,"error":"场地尺寸和承重必须为有限正数"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        position=bees.hive_position(c)
        facility=facility_status(c)
        permanent = expansion.status(c)
        active_lease = bool(facility.get("active"))
        extra_area = permanent["extra_area_m2"] + (facility.get("extra_area_m2",0) if active_lease else 0)
        extra_load = permanent["extra_load_kg"] + (facility.get("extra_load_kg",0) if active_lease else 0)
        side=math.sqrt((floor_area_m2+extra_area)*10000)
        if c.execute("SELECT 1 FROM fungus_boxes WHERE x+?>? OR y+?>?",(fungi.WIDTH_CM,side,fungi.WIDTH_CM,side)).fetchone():
            return {"ok":False,"error":"缩小后的阳台无法容纳现有菌菇培养箱"}
        if loads.status(c)["used_kg"] > load_limit_kg+extra_load:
            return {"ok":False,"error":"承重低于现有花盆和菌菇培养箱总量"}
        for x, y, footprint, height in c.execute(
            "SELECT x_cm,y_cm,footprint_cm2,hang_height_cm FROM pots WHERE id>0 AND stored=0"
        ):
            if max(x,y) + math.sqrt(footprint) > side or (height and height > height_m*100 - 25):
                return {"ok":False,"error":"缩小后的阳台无法容纳现有花盆"}
        if position:
            if any(v+bees.HIVE_WIDTH_CM>side for v in position):
                return {"ok":False,"error":"缩小后的阳台无法容纳现有蜂箱，请先移动蜂箱"}
        fungi.advance(c,now_utc())
        c.execute("""UPDATE garden_settings SET orientation=?,shade_factor=?,ventilation=?,
            rain_exposure=?,floor_area_m2=?,height_m=?,load_limit_kg=? WHERE id=1""",
            (orientation,shade_factor,ventilation,rain_exposure,floor_area_m2,height_m,load_limit_kg))
        return {"ok":True,"settings":balcony_settings(c)}

@mcp.tool()
def get_soil_status(pot_id: int) -> dict:
    """查看土壤体积、NPK、pH、盐分、轮作历史及当前植物适配度。"""
    with connect() as c:
        pot=c.execute("SELECT * FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone()
        if not pot: return {"ok":False,"error":"花盆不存在"}
        history=[dict(x) for x in c.execute("SELECT * FROM soil_history WHERE pot_id=? ORDER BY id DESC LIMIT 20",(pot_id,))]
        batch=c.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone() if pot["soil_batch_id"] else None
        if batch:
            now=now_utc()
            advance_garden(c,now)
            updated=care.pot_soil(c,pot_id)
            batch=dict(updated)
            care.release_feed(c,batch,now)
            c.execute("UPDATE soil_batches SET nitrogen=?,phosphorus=?,potassium=? WHERE id=?",
                      (batch["nitrogen"],batch["phosphorus"],batch["potassium"],batch["id"]))
        data=dict(batch) if batch else None
        plants=c.execute("SELECT id,species_id,alive FROM plants WHERE pot_id=? AND uprooted=0 ORDER BY id",(pot_id,)).fetchall()
        suitability=[{"plant_id":p["id"],"species_id":p["species_id"],
                       "suitability":soil_suitability(batch,p["species_id"]) if batch else None}
                      for p in plants]
        used,count=_pot_root_space(c,pot_id)
        return {"ok":True,"pot_id":pot_id,"soil_volume_l":pot["soil_l"],"capacity_l":pot["capacity_l"],
                "plant_count":count,"plants":suitability,
                "root_space_used_l":round(used,2),
                "root_space_remaining_l":round(max(0,float(pot["soil_l"])-used),2),
                "soil_batch":data,"condition_score":soil_condition(batch) if batch else None,
                "plant_soil_suitability":(suitability[0]["suitability"] if suitability else None),
                "plant_soil_suitabilities":suitability,"history":history,
                "slow_feed":care.feed_status(c,pot["soil_batch_id"])}

@mcp.tool()
def check_crop_rotation(pot_id: int, species_id: str) -> dict:
    """根据最近种植科属检查轮作风险；建议不等于强制禁止。"""
    if species_id not in SPECIES:
        return {"ok":False,"error":"未知品种"}
    with connect() as c:
        if not c.execute("SELECT id FROM pots WHERE id=? AND stored=0",(pot_id,)).fetchone():
            return {"ok":False,"error":"花盆不存在"}
        return {"ok":True,**rotation_advice(c,pot_id,species_id)}

def main():
    from .deployment_guard import check_production
    check_production(database_path())
    init_db()
    mcp.run()




@mcp.tool()
def isolate_plant(plant_id: int, isolated: bool=True) -> dict:
    """将植物标记为隔离或解除隔离；隔离会降低其向邻株传播及自身受传染的风险。"""
    with connect() as c:
        plant=c.execute("SELECT id,alive FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant:
            return {"ok":False,"error":"植物不存在"}
        if not plant["alive"]:
            return {"ok":False,"error":"已死亡植物无需隔离"}
        c.execute("UPDATE plants SET is_isolated=? WHERE id=?",(1 if isolated else 0,plant_id))
        detail="已隔离，降低邻株传播风险" if isolated else "已解除隔离"
        c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                  (now_utc().isoformat(),plant_id,"isolation",detail))
        return {"ok":True,"plant_id":plant_id,"is_isolated":bool(isolated),"message":detail}


@mcp.tool()
def apply_preventive_care(plant_id: int, item_id: str) -> dict:
    """使用预防护理商品，为其覆盖的病虫害提供限时风险降低；需先购买。"""
    item=ITEMS.get(item_id)
    if not item or item.get("kind")!="prevention":
        return {"ok":False,"error":"该商品不是预防护理用品"}
    with connect() as c:
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物不存在或已死亡"}
        simulate_plant(c,plant)
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物在离线补算期间已死亡"}
        inv=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        if not inv or float(inv["quantity"])<1:
            return {"ok":False,"error":"预防用品库存不足，请先到商店购买"}
        now=now_utc()
        expires=now+timedelta(days=float(item["duration_days"]))
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(item_id,))
        for issue_id in item["prevents"]:
            c.execute("""INSERT INTO plant_preventions(plant_id,issue_id,strength,applied_at,expires_at)
                VALUES(?,?,?,?,?)""",(plant_id,issue_id,float(item["prevention_strength"]),now.isoformat(),expires.isoformat()))
        c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                  (now.isoformat(),plant_id,"prevention",f"使用{item['name']}；覆盖{len(item['prevents'])}类风险，持续{item['duration_days']}天"))
        return {"ok":True,"plant_id":plant_id,"item":item["name"],
                "protected_issues":item["prevents"],"duration_days":item["duration_days"],
                "expires_at":expires.isoformat(),"inventory_remaining":float(inv["quantity"])-1}


@mcp.tool()
def prune_plant(plant_id: int) -> dict:
    """剪除病株的部分受害叶片/嫩梢；需要持有园艺剪。剪下的病残体会暂时留在花园，需另行清理。"""
    foliar_issues={"powdery_mildew","gray_mold","leaf_spot","aphids","spider_mites","whiteflies","thrips"}
    with connect() as c:
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物不存在或已死亡"}
        simulate_plant(c,plant)
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物在离线模拟期间已死亡"}
        shears=c.execute("SELECT quantity FROM inventory WHERE item_id='shears'").fetchone()
        if not shears or float(shears["quantity"])<1:
            return {"ok":False,"error":"需要先购买园艺剪"}
        active=c.execute("SELECT * FROM plant_issues WHERE plant_id=? AND status='active' ORDER BY severity DESC",
                         (plant_id,)).fetchall()
        affected=[row for row in active if row["issue_id"] in foliar_issues]
        if not affected:
            return {"ok":False,"error":"没有适合通过修剪处理的叶部病害或嫩梢虫害；根腐病等需采用其他措施"}
        now=now_utc().isoformat()
        removed=[]
        for issue in affected:
            before=float(issue["severity"])
            reduction=min(before, max(8.0,before*.25))
            c.execute("""INSERT INTO plant_debris(source_plant_id,issue_id,severity,created_at)
                VALUES(?,?,?,?)""",(plant_id,issue["issue_id"],reduction,now))
            after=max(0.0,before-reduction)
            resolved=after<=0
            c.execute("""UPDATE plant_issues SET severity=?,status=?,
                resolved_at=CASE WHEN ? THEN ? ELSE resolved_at END WHERE id=?""",
                (after,"resolved" if resolved else "active",int(resolved),now,issue["id"]))
            removed.append({"issue_id":issue["issue_id"],"severity_reduced":round(reduction,1),
                            "remaining_severity":round(after,1)})
        leaves=max(0,int(plant["leaf_count"])-max(1,int(round(max(1,int(plant["leaf_count"]))*0.08))))
        c.execute("""UPDATE plants SET leaf_count=?,leaf_damage=MIN(100,leaf_damage+20),
            recovery_progress=0,resilience=MAX(35,resilience-1) WHERE id=?""",(leaves,plant_id))
        c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                  (now,plant_id,"pruning",f"修剪受害叶片/嫩梢，处理{len(removed)}类问题；剪下的病残体待清理"))
        return {"ok":True,"plant_id":plant_id,"treated_issues":removed,
                "leaf_count_after":leaves,"debris_created":len(removed),
                "next_step":"使用 clean_pruning_debris 清理剪下的病残体，避免形成附近再感染压力"}


@mcp.tool()
def clean_pruning_debris() -> dict:
    """清理花园内所有未处理的修剪病残体，降低其造成的邻株再感染风险。"""
    with connect() as c:
        rows=c.execute("SELECT COUNT(*) AS n FROM plant_debris WHERE cleaned_at IS NULL").fetchone()
        count=int(rows["n"])
        if count:
            c.execute("UPDATE plant_debris SET cleaned_at=? WHERE cleaned_at IS NULL",(now_utc().isoformat(),))
            c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
                      (now_utc().isoformat(),None,"debris_cleanup",f"清理修剪病残体 {count} 份"))
        return {"ok":True,"cleaned_count":count,"message":"病残体已清理" if count else "没有待清理的病残体"}


@mcp.tool()
def diagnose_plant(plant_id: int) -> dict:
    """诊断植物当前已触发的病害或虫害，返回症状、严重度和推荐药剂。"""
    result=inspect_plant(plant_id)
    if not result.get("ok",True):
        return result
    issues=result.get("active_issues",[])
    if not issues:
        return {"ok":True,"plant_id":plant_id,"diagnosis":"未发现活动病虫害",
                "health":result["health"],"warnings":result["warnings"],"message":"继续观察叶片正反面、嫩梢、花苞和盆土。"}
    return {"ok":True,"plant_id":plant_id,"diagnosis":"发现病虫害","issues":issues,"warnings":result["warnings"],
            "message":"按诊断结果选择对应药剂；先隔离患株，按商品标签使用并观察复查。"}


@mcp.tool()
def get_medicine_stock() -> dict:
    """查看未开封和已开封药剂的有效期、剩余使用次数。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        medicines.sync(c,now_utc())
        rows=[dict(r) for r in c.execute("""SELECT id,item_id,expires,opened,uses_left,status
            FROM medicine_bottles WHERE status IN ('sealed','open') ORDER BY expires,id""")]
        return dict(uses_per_bottle=medicines.USES,shelf_days=medicines.SHELF_DAYS,
                    opened_days=medicines.OPEN_DAYS,bottles=rows)


@mcp.tool()
def treat_plant(plant_id: int, item_id: str, issue_id: str="") -> dict:
    """每次使用药剂一剂，每瓶可用三次，开封14天内有效。"""
    item=ITEMS.get(item_id)
    if not item or item.get("kind")!="treatment":
        return {"ok":False,"error":"该商品不是病虫害防治用品"}
    with connect() as c:
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物不存在或已死亡"}
        simulate_plant(c,plant)
        plant=c.execute("SELECT * FROM plants WHERE id=?",(plant_id,)).fetchone()
        if not plant or not plant["alive"]:
            return {"ok":False,"error":"植物在离线模拟期间已死亡"}
        query="SELECT * FROM plant_issues WHERE plant_id=? AND status='active'"
        params=[plant_id]
        if issue_id:
            query+=" AND issue_id=?"
            params.append(issue_id)
        issue=c.execute(query+" ORDER BY severity DESC LIMIT 1",params).fetchone()
        if not issue:
            return {"ok":False,"error":"没有找到需要处理的活动病虫害"}
        discovery.discover_issue(c,issue["issue_id"],now_utc(),"treatment")
        if issue["issue_id"] not in item.get("treats",[]):
            return {"ok":False,"error":f"{item['name']}不适用于{ISSUES[issue['issue_id']]['name']}",
                    "recommended_item_id":ISSUES[issue["issue_id"]]["treatment"]}
        bottle=medicines.consume(c,item_id,now_utc())
        if not bottle:
            return {"ok":False,"error":"有效药剂库存不足，请先购买","item_id":item_id}
        severity=max(0.0,float(issue["severity"])-float(item["effectiveness"]))
        resolved=severity<=0
        c.execute("""UPDATE plant_issues SET severity=?,status=?,treated_at=?,
            resolved_at=CASE WHEN ? THEN ? ELSE resolved_at END WHERE id=?""",
            (severity,"resolved" if resolved else "active",now_utc().isoformat(),
             int(resolved),now_utc().isoformat(),issue["id"]))
        if resolved:
            c.execute("UPDATE plants SET resilience=MAX(35,resilience-3),recovery_progress=0 WHERE id=?",(plant_id,))
        c.execute("INSERT INTO events(created_at,plant_id,event_type,detail) VALUES(?,?,?,?)",
            (now_utc().isoformat(),plant_id,"treatment",
             f"使用{item['name']}处理{ISSUES[issue['issue_id']]['name']}；剩余严重度{severity:.1f}"))
        return {"ok":True,"plant_id":plant_id,"issue_id":issue["issue_id"],
                "issue_name":ISSUES[issue["issue_id"]]["name"],"item":item["name"],
                "severity_remaining":round(severity,1),"resolved":resolved,
                "message":"已控制并清除该病虫害" if resolved else "严重度已下降，需继续观察并按需复治"}



# Garden sketch gallery: bounded, inert SVG text; no external resources.
def _safe_sketch(svg: str) -> str:
    import re
    import xml.etree.ElementTree as ET
    if len(svg.encode("utf-8")) > 16384 or "<!" in svg or "<?" in svg:
        raise ValueError("SVG限16KB，不允许声明、DTD或实体定义")
    ns = "{http://www.w3.org/2000/svg}"
    root = ET.fromstring(svg)
    tags = {"svg","g","path","rect","circle","ellipse","line","polyline","polygon","text","tspan","title","desc"}
    attrs = {"viewBox","width","height","x","y","x1","y1","x2","y2","cx","cy","r","rx","ry","d","points","fill","stroke","stroke-width","stroke-linecap","stroke-linejoin","opacity","fill-opacity","stroke-opacity","transform","font-size","text-anchor","font-weight"}
    if root.tag not in ("svg", ns+"svg"):
        raise ValueError("需要SVG根元素")
    nodes = list(root.iter())
    if len(nodes) > 256:
        raise ValueError("最多256个图形节点")
    for node in nodes:
        tag = node.tag.removeprefix(ns)
        if tag not in tags or (tag == "svg" and node is not root):
            raise ValueError("不支持的SVG元素")
        node.tag = tag
        for key, value in node.attrib.items():
            if key not in attrs or len(value)>4096 or re.search(r"url\s*\(|[\\:;@]",value,re.I):
                raise ValueError("不支持的SVG属性或外部引用")
    root.set("xmlns","http://www.w3.org/2000/svg")
    root.set("width","640")
    root.set("height","480")
    if "viewBox" not in root.attrib:
        root.set("viewBox","0 0 640 480")
    return ET.tostring(root,encoding="unicode")

def _sketch_table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS garden_sketches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
        svg TEXT NOT NULL, note TEXT NOT NULL, plant_id INTEGER REFERENCES plants(id),
        created_at TEXT NOT NULL, album INTEGER NOT NULL DEFAULT 1)""")
    if "album" not in {row["name"] for row in c.execute("PRAGMA table_info(garden_sketches)")}:
        c.execute("ALTER TABLE garden_sketches ADD COLUMN album INTEGER NOT NULL DEFAULT 1")


def _album_numbers(c):
    return [1, *(row[0] for row in c.execute("SELECT id FROM sketch_albums ORDER BY id"))]

@mcp.tool()
def upload_garden_sketch(title: str, svg: str, note: str="", plant_id: int | None=None, fungus_box_id: int | None=None) -> dict:
    """保存自己绘制的静态SVG花园写生。每幅16KB，可关联植株；从第一本有空位的画册开始填。"""
    try:
        clean = _safe_sketch(svg)
    except (ValueError, SyntaxError) as exc:
        return {"ok":False,"error":str(exc)}
    return store_sketch(title, note, plant_id, fungus_box_id, clean=clean)


def store_sketch(title, note="", plant_id=None, fungus_box_id=None, *, clean="", image_data=None):
    if len(clean.encode("utf-8")) > 16384 or not isinstance(title, str) or not isinstance(note, str) or not title.strip() or len(title)>80 or len(note)>500:
        return {"ok":False,"error":"标题1至80字，题记最多500字"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        _sketch_table(c)
        if plant_id is not None and not c.execute("SELECT id FROM plants WHERE id=?",(plant_id,)).fetchone():
            return {"ok":False,"error":"植株不存在"}
        fungus_species = None
        if fungus_box_id is not None:
            bag = fungi.last_bag(c,fungus_box_id)
            if not bag or plant_id is not None:
                return {"ok":False,"error":"请选择有菌包的培养箱，或单独关联植株"}
            fungus_species = bag["species"]
        counts = dict(c.execute("SELECT album,count(*) FROM garden_sketches GROUP BY album"))
        album = next((number for number in _album_numbers(c) if counts.get(number, 0)<100), None)
        if album is None:
            return {"ok":False,"error":"画册已满，可购买额外画册或删除旧画"}
        cur=c.execute("INSERT INTO garden_sketches(title,svg,note,plant_id,created_at,album,fungus_species,image_data) VALUES(?,?,?,?,?,?,?,?)",
                      (title.strip(),clean,note,plant_id,now_utc().isoformat(),album,fungus_species,image_data))
        return {"ok":True,"sketch_id":cur.lastrowid,"album":album,"position":counts.get(album,0)+1}

@mcp.tool()
def list_garden_sketches() -> dict:
    """查看写生画册目录，不返回SVG正文。"""
    with connect() as c:
        _sketch_table(c)
        rows = [dict(r) for r in c.execute("SELECT id,title,note,plant_id,created_at,album,fungus_species, CASE WHEN image_data IS NULL THEN 'image/svg+xml' ELSE 'image/webp' END AS mime_type FROM garden_sketches ORDER BY id DESC")]
        albums = [{"album": number, "capacity": 100, "used": sum(row["album"]==number for row in rows)}
                  for number in _album_numbers(c)]
        return {"ok":True,"sketches":rows,"albums":albums}

@mcp.tool()
def get_garden_sketch(sketch_id: int) -> dict:
    """获取一幅写生的SVG文本，前端应作为隔离图片渲染，不插入HTML。"""
    with connect() as c:
        _sketch_table(c)
        row=c.execute("SELECT * FROM garden_sketches WHERE id=?",(sketch_id,)).fetchone()
        if not row:
            return {"ok":False,"error":"画作不存在"}
        return {"ok":True, **gallery.art_content(dict(row))}

@mcp.tool()
def delete_garden_sketch(sketch_id: int, confirm: bool=False) -> dict:
    """确认后永久删除画作，释放画册空间。"""
    if not confirm:
        return {"ok":False,"confirmation_required":True}
    with connect() as c:
        _sketch_table(c)
        cur=c.execute("DELETE FROM garden_sketches WHERE id=?",(sketch_id,))
        return {"ok":bool(cur.rowcount),"sketch_id":sketch_id}


@mcp.tool()
def list_sketch_frames() -> dict:
    """查看本阳台所有写生画框，包括空框、已装裱的画和剩余购买数量。"""
    with connect() as c:
        frames = gallery.frames(c)
        return {"ok": True, "frames": frames, "buy_remaining": gallery.MAX_FRAMES-len(frames)}


@mcp.tool()
def mount_garden_sketch(frame_id: int, sketch_id: int) -> dict:
    """把自己的画装进指定画框。已装裱时会换下旧画，不消耗原作。"""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM garden_sketches WHERE id=?", (sketch_id,)).fetchone():
            return {"ok": False, "error": "画作不存在"}
        error = loads.check(c,loads.weight("sketch_frame") if c.execute(
            "SELECT 1 FROM sketch_frames WHERE id=? AND sketch_id IS NULL",(frame_id,)).fetchone() else 0)
        if error:
            return error
        changed = c.execute("UPDATE sketch_frames SET sketch_id=? WHERE id=?", (sketch_id,frame_id))
        if not changed.rowcount:
            return {"ok": False, "error": "画框不存在"}
        return {"ok": True, "frame": gallery.frames(c, frame_id=frame_id)[0]}


@mcp.tool()
def unmount_garden_sketch(frame_id: int) -> dict:
    """撤下指定画框中的作品，原画仍保存在画册。"""
    with connect() as c:
        changed = c.execute("UPDATE sketch_frames SET sketch_id=NULL WHERE id=?", (frame_id,))
        return {"ok": bool(changed.rowcount), "frame_id": frame_id}



@mcp.tool()
def get_game_speed() -> dict:
    """查询当前存档的游戏时间及倍速。0暂停，1正常，5或10加速。"""
    from datetime import timezone
    from .engine import clock_at
    with connect() as c:
        try:
            row=c.execute("SELECT * FROM garden_clock WHERE id=1").fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table: garden_clock" not in str(exc):
                raise
            row=None
        real=datetime.now(timezone.utc)
        return {"ok":True,"speed":row["speed"] if row else 1,
                "game_time":clock_at(row,real).isoformat(),"real_time":real.isoformat(),
                "allowed_speeds":[0,1,5,10],"offline_progress":True}

@mcp.tool()
def set_game_speed(speed: int) -> dict:
    """设置当前存档倍速；0暂停，1正常，5或10加速。离线仍按所选倍速推进，离开前可暂停。"""
    from datetime import timezone
    from .engine import clock_at
    if speed not in (0,1,5,10):
        return {"ok":False,"error":"仅支持0、1、5、10倍速"}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("""CREATE TABLE IF NOT EXISTS garden_clock (
            id INTEGER PRIMARY KEY CHECK(id=1), real_anchor TEXT NOT NULL,
            game_anchor TEXT NOT NULL, speed INTEGER NOT NULL CHECK(speed IN (0,1,5,10)))""")
        row=c.execute("SELECT * FROM garden_clock WHERE id=1").fetchone()
        real=datetime.now(timezone.utc)
        game=clock_at(row,real)
        settle_rent(c,game,real)
        c.execute("""INSERT INTO garden_clock VALUES(1,?,?,?)
            ON CONFLICT(id) DO UPDATE SET real_anchor=excluded.real_anchor,
            game_anchor=excluded.game_anchor,speed=excluded.speed""",
            (real.isoformat(),game.isoformat(),speed))
    return {"ok":True,"speed":speed,"game_time":game.isoformat(),
            "offline_progress":True,"message":"离线前可设置0倍暂停"}

care.register(mcp)
fungi.register(mcp, connect, lambda: now_utc(), lambda c, kind, description, amount: ledger(c, kind, description, amount))
warehouse.register(mcp, lambda: now_utc(), ledger, balance)
register_seasons(mcp, _plant, ledger, lambda: now_utc())
breeding.register(mcp, _plant, lambda: now_utc())

if __name__ == "__main__":
    main()
