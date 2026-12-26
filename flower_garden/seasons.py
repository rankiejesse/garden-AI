"""Seasonal cultivars, inheritance and direct flower orders."""
from datetime import timedelta, timezone
from random import Random

from .db import connect
from .catalog import SPECIES
from .lifecycle import garden_season

WRAPS = {"丝带": .05, "礼盒": .12, "花瓶": .18}
LIMITED = {
    "spring": ("春信", "daisy", "淡粉", "单瓣", "清甜", 6),
    "summer": ("晴昼", "zinnia", "珊瑚红", "重瓣", "淡香", 8),
    "autumn": ("桂月", "marigold", "琥珀", "重瓣", "浓香", 10),
    "winter": ("初雪", "calendula", "乳白", "半重瓣", "清甜", 8),
}
FESTIVALS = {"01-01":"新年花礼", "02-14":"情人节", "03-08":"妇女节",
             "05-20":"心意花礼", "09-10":"教师节", "12-25":"冬日花礼"}


def calendar(now):
    day = now.astimezone(timezone(timedelta(hours=8))).date()
    season = garden_season(day)
    name, species, *traits = LIMITED[season]
    orders = [{"id": day.isoformat(), "title":"每日花店", "min_score":60, "bonus":4}]
    for offset in range(-3, 4):
        date = day + timedelta(days=offset)
        title = FESTIVALS.get(date.strftime("%m-%d"))
        if title:
            orders.append({"id":"fest-"+date.isoformat(), "title":title,
                           "min_score":75, "bonus":18})
    return {"season":season, "name":name, "species_id":species, "traits":traits,
            "seed_item":"seed_"+species, "orders":orders}


def genes(c, plant_id):
    row = c.execute("SELECT color,form,scent,resistance FROM cultivars WHERE plant_id=?",
                    (plant_id,)).fetchone()
    if row:
        return list(row)
    rng = Random(plant_id)
    return [rng.choice(values) for values in (
        ["金黄","粉红","白色","橘红"], ["单瓣","半重瓣","重瓣"],
        ["淡香","无香","清甜"], [0,2,4,6])]


def register_seasons(mcp, plant, ledger, clock):
    @mcp.tool()
    def get_season_board() -> dict:
        """查看当季限定、订单、可用鲜花和已培育品种。"""
        board = calendar(clock())
        with connect() as c:
            for order in board["orders"]:
                order["fulfilled"] = bool(c.execute(
                    "SELECT 1 FROM fulfilled_orders WHERE order_id=?", (order["id"],)).fetchone())
            board["flowers"] = [dict(r) for r in c.execute(
                "SELECT id,plant_id,species_id,score FROM flowers WHERE status='inventory'")]
            for flower in board["flowers"]:
                flower["color"] = genes(c,flower["plant_id"])[0]
            board["cultivars"] = [dict(r) for r in c.execute("SELECT * FROM cultivars")]
        return board

    @mcp.tool()
    def plant_seasonal(pot_id: int) -> dict:
        """消耗一份当季对应的普通种子，直接种出限定品种。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            board = calendar(clock())
            result = plant(c, board["species_id"], pot_id, True)
            if result["ok"]:
                c.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,NULL,NULL)",
                          (result["plant_id"], board["name"], *board["traits"]))
                result["cultivar"] = board["name"]
            return result

    @mcp.tool()
    def cross_flowers(first_id: int, second_id: int, pot_id: int, name: str) -> dict:
        """用同物种不同植株的两朵库存花杂交，直接播入目标盆并命名。"""
        name = name.strip()
        if not 1 <= len(name) <= 24:
            return {"ok":False, "error":"品种名须为 1 至 24 字"}
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute("""SELECT * FROM flowers WHERE id IN (?,?)
                              AND status='inventory' ORDER BY id""", (first_id,second_id)).fetchall()
            if (len(rows)!=2 or rows[0]["species_id"]!=rows[1]["species_id"]
                    or rows[0]["plant_id"]==rows[1]["plant_id"]):
                return {"ok":False, "error":"需要同种、不同株的两朵库存花"}
            parents = [r["plant_id"] for r in rows]
            rng = Random(f"{rows[0]['id']}:{rows[1]['id']}")
            a,b = [genes(c,p) for p in parents]
            traits = [rng.choice(pair) for pair in zip(a[:3], b[:3])]
            if rng.random() < .1:
                traits[0] = "双色渐变"
            resistance = min(20, max(0, round((a[3]+b[3])/2)+rng.randint(-2,3)))
            result = plant(c, rows[0]["species_id"], pot_id, False)
            if result["ok"]:
                c.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,?,?)",
                          (result["plant_id"], name, *traits, resistance, *parents))
                c.execute("UPDATE flowers SET status='bred' WHERE id IN (?,?)", (first_id,second_id))
                result.update(cultivar=name, traits=traits, resistance=resistance, parents=parents)
            return result

    @mcp.tool()
    def deliver_order(order_id: str, flower_id: int) -> dict:
        """交付一朵达标库存鲜花，按基础价、品质和订单奖金结算。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            order = next((o for o in calendar(now)["orders"] if o["id"]==order_id), None)
            if not order or c.execute("SELECT 1 FROM fulfilled_orders WHERE order_id=?", (order_id,)).fetchone():
                return {"ok":False, "error":"订单已完成或不在有效期"}
            f = c.execute("SELECT * FROM flowers WHERE id=? AND status='inventory'", (flower_id,)).fetchone()
            if not f or f["score"] < order["min_score"]:
                return {"ok":False, "error":"需要符合评分要求的库存花"}
            reward = round(SPECIES[f["species_id"]]["base_flower_price"]*f["score"]/100 + order["bonus"], 2)
            c.execute("INSERT INTO fulfilled_orders VALUES(?,?,?,?)",(order_id,flower_id,reward,now.isoformat()))
            c.execute("UPDATE flowers SET status='delivered' WHERE id=?", (flower_id,))
            return {"ok":True, "reward":reward, "balance":ledger(c,"sale",order["title"],reward)}
