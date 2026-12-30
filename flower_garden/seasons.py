"""Seasonal cultivars, inheritance and direct flower orders."""
from datetime import date as calendar_date, timedelta, timezone
from random import Random

from .db import connect
from . import discovery
from .fair import PALETTES, draw_color, fresh, premiums, qualifies, rush_orders, shows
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
CLASSIC_SHOW_FEE = 20
CLASSIC_SHOW_THRESHOLDS = (95,85,75)


def calendar(now):
    day = now.astimezone(timezone(timedelta(hours=8))).date()
    season = garden_season(day)
    name, species, *traits = LIMITED[season]
    period = (day - calendar_date(2026,1,1)).days // 25
    start = calendar_date(2026,1,1) + timedelta(days=25*period)
    orders = [{"id":f"regular-{period}","title":"常驻花店","min_score":60,"bonus":4,
               "deadline":(start+timedelta(days=25)).isoformat()}]
    for offset in range(-3, 4):
        date = day + timedelta(days=offset)
        title = FESTIVALS.get(date.strftime("%m-%d"))
        if title:
            orders.append({"id":"fest-"+date.isoformat(), "title":title,
                           "min_score":75, "bonus":18})
    return {"season":season, "name":name, "species_id":species, "traits":traits,
            "seed_item":"seed_"+species, "orders":orders,
            "rush_orders":rush_orders(now), "shows":shows(now), "premiums":premiums(now)}


def season_board_for(c, now):
    board = calendar(now)
    awards = [dict(row) for row in c.execute("SELECT * FROM fair_results ORDER BY entered DESC LIMIT 10")]
    entries = {row[0] for row in c.execute("SELECT event FROM fair_results")}
    orders = {row[0] for row in c.execute("SELECT order_id FROM fulfilled_orders")}
    for show in board["shows"]:
        show["entered"] = show["id"] in entries
    for order in board["orders"]+board["rush_orders"]:
        order["fulfilled"] = order["id"] in orders
    classic_entries = []
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='economy_assets'").fetchone():
        classic_entries = [dict(row) for row in c.execute(
            "SELECT target_id AS flower_id,name AS grade FROM economy_assets WHERE kind='exhibition' ORDER BY id DESC")]
    weekly_entries = [row[0] for row in c.execute("SELECT flower_id FROM fair_entries")]
    return {**board,"results":awards,"fulfilled":sorted(orders),"entered":sorted(entries),
            "weekly_entered_flower_ids":weekly_entries,"classic_show":{"title":"单花纪念评定","fee":CLASSIC_SHOW_FEE,
            "thresholds":list(CLASSIC_SHOW_THRESHOLDS),"entries":classic_entries}}


def genes(c, plant_id):
    row = c.execute("SELECT color,form,scent,resistance FROM cultivars WHERE plant_id=?",
                    (plant_id,)).fetchone()
    if row:
        return list(row)
    plant = c.execute("SELECT species_id,planted_at FROM plants WHERE id=?",(plant_id,)).fetchone()
    rng = Random(f"{plant_id}:{plant['planted_at']}")
    from .bees import draw_wished_color
    color = draw_wished_color(c,plant_id,plant["species_id"],rng)
    return [color]+[rng.choice(values) for values in ( ["单瓣","半重瓣","重瓣"],
        ["淡香","无香","清甜"], [0,2,4,6])]


def register_seasons(mcp, plant, ledger, clock):
    @mcp.tool()
    def get_season_board() -> dict:
        """查看当季限定、订单、可用鲜花和已培育品种。"""
        now = clock()
        from .engine import simulate_all
        simulate_all()
        with connect() as c:
            discovery.backfill(c)
            board = season_board_for(c,now)
            board["flowers"] = [fresh(r,now) for r in c.execute(
                "SELECT id,plant_id,species_id,score,harvested_at FROM flowers WHERE status='inventory'")]
            for flower in board["flowers"]:
                flower["color"] = genes(c,flower["plant_id"])[0]
                origin=c.execute("SELECT source_garden,sender_garden,transfer_kind FROM received_flower_origins WHERE plant_id=?",(flower["plant_id"],)).fetchone()
                if origin: flower["received_from"]=dict(origin)
            board["cultivars"] = []
            for row in c.execute("SELECT * FROM cultivars WHERE plant_id NOT IN (SELECT plant_id FROM received_flower_origins)"):
                cultivar = dict(row)
                if not discovery.has_bloom(c, row["plant_id"]):
                    for key in ("color", "form", "scent", "resistance"):
                        cultivar[key] = None
                    cultivar["discovered"] = False
                else:
                    cultivar["discovered"] = True
                board["cultivars"].append(cultivar)
            # The season name/species is a current planting option; appearance stays hidden until discovered.
            if not c.execute("SELECT 1 FROM flower_discoveries WHERE origin='seasonal' AND cultivar_name=?",
                             (board["name"],)).fetchone():
                board["traits"] = None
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
            if any(fresh(r,clock())["score"]<=0 for r in rows):
                return dict(ok=False,error="枯萎花材不能杂交")
            parents = [r["plant_id"] for r in rows]
            rng = Random(f"{rows[0]['id']}:{rows[1]['id']}")
            a,b = [genes(c,p) for p in parents]
            traits = [rng.choice(pair) for pair in zip(a[:3], b[:3])]
            mutated = rng.random() < .1
            if mutated:
                traits[0] = draw_color(rows[0]["species_id"],rng,(a[0],b[0]))
            resistance = min(20, max(0, round((a[3]+b[3])/2)+rng.randint(-2,3)))
            result = plant(c, rows[0]["species_id"], pot_id, False)
            if result["ok"]:
                c.execute("INSERT INTO cultivars VALUES(?,?,?,?,?,?,?,?)",
                          (result["plant_id"], name, *traits, resistance, *parents))
                c.execute("UPDATE flowers SET status='bred' WHERE id IN (?,?)", (first_id,second_id))
                result.update(mutated=mutated,cultivar=name, traits=None, resistance=None, parents=parents, discovered=False)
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
            f = fresh(f,now) if f else None
            if not f or f["score"] < order["min_score"]:
                return {"ok":False, "error":"需要符合评分要求的库存花"}
            reward = round(SPECIES[f["species_id"]]["base_flower_price"]*f["score"]/100 + order["bonus"], 2)
            c.execute("INSERT INTO fulfilled_orders VALUES(?,?,?,?)",(order_id,flower_id,reward,now.isoformat()))
            c.execute("UPDATE flowers SET status='delivered' WHERE id=?", (flower_id,))
            from .engine import record_local_sale
            record_local_sale(c,"flower:"+f["species_id"],1,now)
            balance=ledger(c,"sale",order["title"],reward)
            return {"ok":True,"reward":reward,"balance":balance,"receipt":{
                "title":f'{order["title"]}已交付',"coins_delta":reward,"balance":balance,
                "bonus":order["bonus"],"flower_ids":[flower_id],"flowers_delta":-1}}

    @mcp.tool()
    def color_guide(species_id: str = "") -> dict:
        """查看已发现普通花色及概率，未知颜色仅返回数量。"""
        if species_id and species_id not in PALETTES:
            return dict(ok=False,error="未知品种")
        from .engine import simulate_all
        simulate_all()
        with connect() as c:
            discovery.backfill(c)
            known = {(r["species_id"],r["color"]) for r in c.execute(
                "SELECT species_id,color FROM flower_discoveries")}
        result = {}
        for k,v in PALETTES.items():
            if species_id and k != species_id:
                continue
            percent={color:pct for color,pct in v.items() if (k,color) in known}
            if species_id or percent:
                result[k]=dict(name=SPECIES[k]["name"],percent=percent,
                               unlocked=len(percent),total=len(v),locked=len(v)-len(percent))
        return {"summary":{"unlocked":sum((k,color) in known for k,v in PALETTES.items() for color in v),
                           "total":sum(map(len,PALETTES.values())),
                           "locked":sum((k,color) not in known for k,v in PALETTES.items() for color in v)},
                **result}

    def select(c, ids, count, now):
        if len(ids)!=count or len(set(ids))!=count:
            return []
        flowers = []
        for key in ids:
            row = c.execute("""SELECT f.*,v.parent_b AS bred FROM flowers f
                LEFT JOIN cultivars v ON v.plant_id=f.plant_id
                WHERE f.id=? AND f.status='inventory'""",(key,)).fetchone()
            if not row:
                return []
            f = fresh(row,now)
            f["color"] = genes(c,f["plant_id"])[0]
            flowers.append(f)
        return flowers

    @mcp.tool()
    def fulfill_rush_order(order_id: str, flower_ids: list[int]) -> dict:
        """按季节板急单一次交齐指定散花，每朵单独验分，立即结算。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            order = next((o for o in rush_orders(now) if o["id"]==order_id),None)
            if not order or c.execute("SELECT 1 FROM fulfilled_orders WHERE order_id=?",(order_id,)).fetchone():
                return dict(ok=False,error="急单已过期或已完成")
            flowers = select(c,flower_ids,order["count"],now)
            if not flowers or any(f["species_id"]!=order["species_id"] or
                    f["score"]<order["min_score"] for f in flowers):
                return dict(ok=False,error="数量、品种或新鲜度不符合要求")
            colors = {f["color"] for f in flowers}
            if (order["same_color"] and len(colors)!=1) or (order["color"] and colors!={order["color"]}):
                return dict(ok=False,error="花色不符合要求")
            base = SPECIES[order["species_id"]]["base_flower_price"]
            reward = round(base*sum(f["score"] for f in flowers)/100+order["bonus"],2)
            c.execute("INSERT INTO fulfilled_orders VALUES(?,?,?,?)",(order_id,flower_ids[0],reward,now.isoformat()))
            c.executemany("UPDATE flowers SET status='delivered' WHERE id=?",[(i,) for i in flower_ids])
            from .engine import record_local_sale
            record_local_sale(c,"flower:"+order["species_id"],len(flowers),now)
            balance=ledger(c,"sale",order["title"],reward)
            return dict(ok=True,reward=reward,balance=balance,receipt={
                "title":f'{order["title"]}已交付',"coins_delta":reward,"balance":balance,
                "bonus":order["bonus"],"flower_ids":flower_ids,"flowers_delta":-len(flower_ids)})

    @mcp.tool()
    def enter_weekly_show(event_id: str, flower_ids: list[int]) -> dict:
        """周赛按平均鲜度品质即时评奖。每场限一次，每朵限一次周赛，赛后可售。"""
        with connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = clock()
            event = next((s for s in shows(now) if s["id"]==event_id),None)
            if not event or c.execute("SELECT 1 FROM fair_results WHERE event=?",(event_id,)).fetchone():
                return dict(ok=False,error="比赛已结束或已报名")
            flowers = select(c,flower_ids,event["count"],now)
            if not flowers or not qualifies(event["theme"],flowers):
                return dict(ok=False,error=event["rule"])
            if any(f["score"]<=0 or c.execute("SELECT 1 FROM fair_entries WHERE flower_id=?",
                    (f["id"],)).fetchone() for f in flowers):
                return dict(ok=False,error="花材已枯萎或已参加花展")
            if c.execute("SELECT coins FROM account WHERE id=1").fetchone()[0]<event["fee"]:
                return dict(ok=False,error="报名费不足")
            score = round(sum(f["score"] for f in flowers)/len(flowers),2)
            rank = sum(score<line for line in event["thresholds"])
            grade = ["金奖","银奖","铜奖","参展纪念"][rank]
            prize = (event["prizes"]+[0])[rank]
            c.execute("INSERT INTO fair_results VALUES(?,?,?,?,?,?)",
                      (event_id,event["title"],grade,score,prize,now.isoformat()))
            c.executemany("INSERT INTO fair_entries VALUES(?,?)",[(i,event_id) for i in flower_ids])
            balance = ledger(c,"exhibition",event["title"],-event["fee"])
            if prize:
                balance = ledger(c,"prize",grade,prize)
            return dict(ok=True,grade=grade,prize=prize,score=score,balance=balance,fee=event["fee"],receipt={
                "title":f'{event["title"]}参展结果',"grade":grade,"score":score,"prize":prize,"fee":event["fee"],
                "coins_delta":prize-event["fee"],"balance":balance,"flower_ids":flower_ids,"flowers_delta":0})
