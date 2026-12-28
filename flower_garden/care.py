"""Shared maintenance actions and time-based soil effects."""
from datetime import datetime, timedelta
import math

from . import db, engine, seedlings, soil
from .catalog import ITEMS


def support_effect(item_id, height, wind_factor, species_id):
    limit = ITEMS.get(item_id, {}).get("height_cm", 0)
    protection = min(1.0, limit/max(1, height))
    wind = max(0, height-28)*max(0, wind_factor-.42)
    damage = min(.025, wind*.00035)*(1-.7*protection)
    guide = protection if item_id in ("trellis_small", "trellis_large") else 0
    return damage, guide if species_id == "jasmine" else guide*.6


def drainage(water, batch):
    if not batch:
        return water
    capacity = 83 - float(batch["drainage"]) * .13
    return water - max(0, water-capacity) * float(batch["drainage"]) / 100


def release_feed(conn, batch, now):
    gains = dict.fromkeys(("nitrogen", "phosphorus", "potassium"), 0.0)
    for row in conn.execute("SELECT * FROM slow_feed WHERE batch_id=? AND released<1 AND started<?",
                            (batch["id"], now.isoformat())).fetchall():
        start, end = (datetime.fromisoformat(row[key]) for key in ("started", "ends"))
        fraction = min(1.0, (now-start)/(end-start))
        delta = max(0, fraction-row["released"])
        if delta:
            for key in gains:
                gains[key] += delta*row[key]
            conn.execute("UPDATE slow_feed SET released=? WHERE id=?", (fraction, row["id"]))
    for key, gain in gains.items():
        batch[key] = min(100, batch[key]+gain)


def feed_status(conn, batch_id):
    return [
        {"ends_at": row["ends"], "remaining_pct": round((1-row["released"])*100, 2),
         **{k: round(row[k]*(1-row["released"]), 3) for k in ("nitrogen", "phosphorus", "potassium")}}
        for row in conn.execute("SELECT * FROM slow_feed WHERE batch_id=? AND released<1", (batch_id,))
    ]


def take_unit(conn, item_id, pack):
    row = conn.execute("SELECT remaining FROM opened_supplies WHERE item_id=?", (item_id,)).fetchone()
    count = row[0] if row else 0
    if count == 0:
        if conn.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=? AND quantity>=1",
                        (item_id,)).rowcount == 0:
            return None
        count = pack
    conn.execute("INSERT INTO opened_supplies VALUES(?,?) ON CONFLICT(item_id) "
                 "DO UPDATE SET remaining=excluded.remaining", (item_id, count-1))
    return count-1


def pot_soil(conn, pot_id):
    return conn.execute("SELECT s.*,p.capacity_l,p.soil_l FROM pots p JOIN soil_batches s "
                        "ON p.soil_batch_id=s.id WHERE p.id=? AND p.stored=0", (pot_id,)).fetchone()


def soil_report(conn, pot_id, batch):
    trends = [dict(row) for row in conn.execute(
        "SELECT event_type,created_at,detail FROM soil_history WHERE pot_id=? ORDER BY id DESC LIMIT 8", (pot_id,)
    )]
    plants = []
    for plant in conn.execute("SELECT id,species_id,water FROM plants WHERE pot_id=? AND alive=1", (pot_id,)):
        fit = soil.soil_suitability(batch, plant["species_id"])
        plants.append({"plant_id": plant["id"], "fit": fit, "water": plant["water"],
                       "target_ph": soil.species_ph_range(plant["species_id"]),
                       "target_drainage": soil.species_drainage_range(plant["species_id"]),
                       "iron_risk": round(soil.iron_risk(batch, plant["species_id"]), 3)})
    advice = []
    if batch["drainage"] < 65:
        advice.append({"action": "loosen_soil", "reason": "排水偏低"})
        litres = min(batch["soil_l"]*.2, batch["capacity_l"]-batch["soil_l"])
        if litres >= .01:
            advice.append({"action": "amend_soil", "item_id": "perlite", "litres": round(litres, 2)})
    if batch["salinity"] > 25:
        advice.append({"action": "flush_soil", "reason": "盐分偏高"})
    return {"recent_soil_history": trends, "plant_fit": plants, "recommendations": advice,
            "slow_feed": feed_status(conn, batch["id"])}


def support_status(c, plant_id):
    row = c.execute("SELECT p.height_cm,e.item_id,e.installed_at FROM plants p "
                    "LEFT JOIN plant_equipment e ON e.plant_id=p.id WHERE p.id=?", (plant_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "植株不存在"}
    item = ITEMS.get(row["item_id"])
    return {"ok": True, "support": None if not item else dict(
        item_id=row["item_id"], name=item["name"], installed_at=row["installed_at"],
        height_cm=item["height_cm"], above_support=row["height_cm"] > item["height_cm"])}


def register(mcp):
    @mcp.tool()
    def mist_seedlings(tray_id: int, seedling_ids: list[int], amount_ml: float = 2) -> dict:
        """用手压喷雾壶给同盘1～12个育苗穴雾化补水，每穴最多4毫升，已达75%跳过。"""
        if not 1 <= len(seedling_ids) <= 12 or len(set(seedling_ids)) != len(seedling_ids) or not 0 < amount_ml <= 4:
            return {"ok": False, "error": "请选择1至12个不同幼苗，每穴用量须大于0且不超过4ml"}
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM inventory WHERE item_id='spray_bottle' AND quantity>=1").fetchone():
                return {"ok": False, "error": "需要手压喷雾壶"}
            rows = [c.execute("SELECT * FROM seedlings WHERE id=? AND tray_id=? AND status='active'",
                              (sid, tray_id)).fetchone() for sid in seedling_ids]
            if any(row is None for row in rows):
                return {"ok": False, "error": "幼苗必须存活且位于指定育苗盘"}
            results = []
            for plant in rows:
                plant = seedlings.advance_seedling(c, plant)
                used = min(amount_ml, max(0, (75-plant["moisture"])/2.5)) if plant["status"] == "active" else 0
                moisture = plant["moisture"] + used*2.5
                c.execute("UPDATE seedlings SET moisture=? WHERE id=?", (moisture, plant["id"]))
                results.append({"seedling_id": plant["id"], "amount_ml": round(used, 3), "moisture": round(moisture, 2)})
            return {"ok": True, "seedlings": results}

    @mcp.tool()
    def install_sticky_trap(pot_id: int) -> dict:
        """部署一片黄粘板，七个花历日内降低蕈蚊的新发风险。"""
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now = engine.now_utc()
            if not c.execute("SELECT 1 FROM pots WHERE id=? AND stored=0 AND id>0", (pot_id,)).fetchone():
                return {"ok": False, "error": "花盆不存在"}
            if c.execute("SELECT 1 FROM sticky_traps WHERE pot_id=? AND expires>?", (pot_id, now.isoformat())).fetchone():
                return {"ok": False, "error": "同盆已有有效粘虫板"}
            engine.advance_garden(c, now)
            from . import loads
            if not c.execute("SELECT 1 FROM sticky_traps WHERE pot_id=?",(pot_id,)).fetchone():
                error=loads.check(c,loads.weight("sticky_trap"))
                if error:
                    return error
            remaining = take_unit(c, "sticky_traps", 10)
            if remaining is None:
                return {"ok": False, "error": "粘虫板不足"}
            end = (now+timedelta(days=7)).isoformat()
            c.execute("INSERT OR REPLACE INTO sticky_traps VALUES(?,?)", (pot_id, end))
            return {"ok": True, "expires_at": end, "open_pack_remaining": remaining}

    @mcp.tool()
    def get_plant_support(plant_id: int) -> dict:
        """查看已装支架、额定高度和当前有效性。"""
        with db.connect() as c:
            return support_status(c, plant_id)

    @mcp.tool()
    def remove_equipment(target: str, target_id: int, item_id: str = "") -> dict:
        """拆除设备：target 选 cover、support、trap、drip 或 tank。罩、支架和空闲水箱可回收，耗材不返还。"""
        targets = {"cover": ("pot_equipment", "pot_id"), "support": ("plant_equipment", "plant_id"),
                   "trap": ("sticky_traps", "pot_id"), "drip": ("pot_drips", "pot_id"),
                   "tank": ("irrigation_tanks", "id")}
        if target not in targets or (target == "cover" and not item_id):
            return {"ok": False, "error": "防护罩需要商品编号，或选择其他设备类型"}
        table, key = targets[target]
        condition = f"{key}=?" + (" AND item_id=?" if target == "cover" else "")
        params = (target_id, item_id) if target == "cover" else (target_id,)
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(f"SELECT * FROM {table} WHERE {condition}", params).fetchone()
            if not row:
                return {"ok": False, "error": "设备未安装"}
            if target == "tank" and c.execute("SELECT 1 FROM pot_drips WHERE tank_id=?", (target_id,)).fetchone():
                return {"ok": False, "error": "请先拆除或更换连接的滴灌"}
            engine.advance_garden(c, engine.now_utc())
            c.execute(f"DELETE FROM {table} WHERE {condition}", params)
            recovered = target in {"cover", "support", "tank"}
            if recovered:
                quantity = .2 if row["item_id"] == "plant_stakes" else 1
                c.execute("INSERT INTO inventory VALUES(?,?) ON CONFLICT(item_id) "
                          "DO UPDATE SET quantity=quantity+excluded.quantity", (row["item_id"], quantity))
            return {"ok": True, "recovered": recovered}

    @mcp.tool()
    def label_garden_item(target: str, target_id: int, label: str) -> dict:
        """给成株、花盆或育苗盘加标签。编辑已有标签不消耗。"""
        table = {"plant": "plants", "pot": "pots", "tray": "seedling_trays"}.get(target)
        label = label.strip()
        if not table or not 1 <= len(label) <= 60 or target_id <= 0:
            return {"ok": False, "error": "指定 plant、pot 或 tray，标签需1至60字"}
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute(f"SELECT 1 FROM {table} WHERE id=?", (target_id,)).fetchone():
                return {"ok": False, "error": "找不到标记对象"}
            old = c.execute("SELECT 1 FROM garden_labels WHERE target=? AND target_id=?", (target, target_id)).fetchone()
            if not old:
                from . import loads
                error=loads.check(c,loads.weight("plant_labels"))
                if error:
                    return error
            if not old and take_unit(c, "plant_labels", 20) is None:
                return {"ok": False, "error": "标签不足"}
            c.execute("INSERT OR REPLACE INTO garden_labels VALUES(?,?,?)", (target, target_id, label))
            return {"ok": True, "label": label}

    @mcp.tool()
    def loosen_soil(pot_id: int) -> dict:
        """免费松表土，提高通气与排水；每盆七个花历日一次。"""
        return change_soil(pot_id, "soil_loosened")

    @mcp.tool()
    def amend_soil(pot_id: int, litres: float) -> dict:
        """按升加入珍珠岩，单盆累计改良量不超过盆容量的20%。"""
        if not math.isfinite(litres) or litres <= 0:
            return {"ok": False, "error": "请提供正体积"}
        return change_soil(pot_id, "soil_amended", litres)

    @mcp.tool()
    def rescue_waterlogged_pot(pot_id: int, soil_item_id: str = "", replace_l: float = 0) -> dict:
        """积水急救，可选更换最多四分之一的盆土。排水和换土会轻微损伤根系。"""
        return change_soil(pot_id, "waterlogging_rescue", replace_l, soil_item_id)


def change_soil(pot_id, kind, litres=0, substrate=""):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        batch = pot_soil(c, pot_id)
        if not batch:
            return {"ok": False, "error": "花盆没有土壤"}
        now = engine.now_utc()
        engine.advance_garden(c, now)
        if kind == "soil_loosened":
            if c.execute("SELECT 1 FROM soil_history WHERE pot_id=? AND event_type=? AND created_at>?",
                         (pot_id, kind, (now-timedelta(days=7)).isoformat())).fetchone():
                return {"ok": False, "error": "距离上次松土不足七日"}
            gain, air = 4, 8
        elif kind == "soil_amended":
            spent = c.execute("SELECT coalesce(sum(volume_l),0) FROM soil_history WHERE soil_batch_id=? AND event_type=?",
                              (batch["id"], kind)).fetchone()[0]
            if spent+litres > batch["capacity_l"]*.2+1e-9 or batch["soil_l"]+litres > batch["capacity_l"]+1e-9:
                return {"ok": False, "error": "超过改良上限或没有剩余容积"}
            from . import loads
            error=loads.check(c,litres*loads.SOIL_KG_L)
            if error:
                return error
            if not c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id='perlite' AND quantity>=?",
                             (litres, litres)).rowcount:
                return {"ok": False, "error": "珍珠岩库存不足"}
            c.execute("UPDATE pots SET soil_l=soil_l+? WHERE id=?", (litres, pot_id))
            c.execute("UPDATE soil_batches SET volume_l=volume_l+? WHERE id=?", (litres, batch["id"]))
            gain = air = 75*litres/(batch["soil_l"]+litres)
        else:
            if not math.isfinite(litres) or not 0 <= litres <= batch["soil_l"]*.25 or bool(litres) != bool(substrate):
                return {"ok": False, "error": "换土最多为原盆土的四分之一，且需指定一种普通花盆基质"}
            if litres:
                stock = c.execute("SELECT quantity FROM inventory WHERE item_id=?", (substrate,)).fetchone()
                if substrate not in soil.SOIL_PROFILES or not stock or stock["quantity"] < litres:
                    return {"ok": False, "error": "基质不适用或库存不足"}
            changed = c.execute("UPDATE plants SET water=min(water,68),root_health=max(1,root_health-3) "
                                "WHERE pot_id=? AND alive=1 AND water>80", (pot_id,)).rowcount
            if not changed:
                return {"ok": False, "error": "盆内没有需要急救的积水植株"}
            if litres:
                c.execute("UPDATE inventory SET quantity=quantity-? WHERE item_id=?", (litres,substrate))
                soil.blend_soil_batch(c, {"soil_l": batch["soil_l"]-litres, "soil_batch_id": batch["id"]},
                                      substrate, litres)
                c.execute("UPDATE plants SET root_health=max(1,root_health-3) WHERE pot_id=? AND alive=1", (pot_id,))
            gain, air = 0, 3
        c.execute("UPDATE soil_batches SET drainage=min(100,drainage+?),aeration=min(100,aeration+?) WHERE id=?",
                  (gain, air, batch["id"]))
        c.execute("INSERT INTO soil_history(pot_id,soil_batch_id,event_type,volume_l,detail,created_at) "
                  "VALUES(?,?,?,?,?,?)", (pot_id,batch["id"],kind,litres,"盆土养护",now.isoformat()))
        updated = pot_soil(c, pot_id)
        return {"ok": True, "pot_id": pot_id, "drainage": updated["drainage"], "aeration": updated["aeration"]}
