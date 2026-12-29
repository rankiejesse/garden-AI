"""Weight and placement limits shared by both balconies."""
from .environment import balcony_settings
from .fungi_catalog import WIDTH_CM


WEIGHTS = {
    "pot_small": .3, "pot_medium": 1.5, "pot_large": 1.2, "pot_hanging": .6,
    "water_tank_3l": .5, "water_tank_8l": .8, "water_tank_20l": 1.5, "water_tank_50l": 3,
    "drip_kit": .2, "fungus_box": 3, "fungus_meter": .1, "fungus_humidifier": 1,
    "fungus_thermostat": 2, "fungus_fan": .5, "fungus_shade": .2, "fungus_fresh_cover": .2,
    "seedling_tray": .5, "seedling_dome": .3, "beehive": 5,
    "trellis_small": .3, "trellis_large": .8, "plant_stakes": .1, "shade_cloth": .15,
    "frost_cover": .25, "insect_net": .2, "sticky_trap": .02, "plant_labels": .01,
    "sketch_frame": .3,
}
SOIL_KG_L = 1.3
BAG_KG = 5


def weight(item_id):
    return BAG_KG if item_id.startswith("fungus_bag_") else WEIGHTS.get(item_id, 0)


def pot_weight(c, pot):
    pid = pot["id"]
    installed = c.execute("""
        SELECT item_id FROM pot_equipment WHERE pot_id=?
        UNION ALL SELECT pe.item_id FROM plant_equipment pe JOIN plants p ON p.id=pe.plant_id WHERE p.pot_id=?
        UNION ALL SELECT 'drip_kit' FROM pot_drips WHERE pot_id=?
        UNION ALL SELECT 'sticky_trap' FROM sticky_traps WHERE pot_id=?
        UNION ALL SELECT 'plant_labels' FROM garden_labels WHERE target='pot' AND target_id=?
        UNION ALL SELECT 'plant_labels' FROM garden_labels l JOIN plants p ON p.id=l.target_id
                  WHERE l.target='plant' AND p.pot_id=? AND p.uprooted=0
    """, (pid, pid, pid, pid, pid, pid))
    return weight(pot["item_id"]) + pot["soil_l"] * SOIL_KG_L + sum(weight(row[0]) for row in installed)


def box_weight(c, box_id):
    has_bag = c.execute("SELECT 1 FROM fungus_bags WHERE box_id=? LIMIT 1", (box_id,)).fetchone()
    return weight("fungus_box") + (BAG_KG if has_bag else 0) + sum(
        weight(row[0]) for row in c.execute("SELECT item_id FROM fungus_devices WHERE box_id=?", (box_id,))
    )


def tank_weight(tank):
    return weight(tank["item_id"]) + tank["water_ml"] / 1000


def tray_weight(c,tray):
    labels=c.execute("""SELECT
        (SELECT count(*) FROM seedlings WHERE tray_id=? AND label IS NOT NULL AND status='active')
        + (SELECT count(*) FROM garden_labels WHERE target='tray' AND target_id=?)""",
        (tray["id"],tray["id"])).fetchone()[0]
    return (weight("seedling_tray") + tray["substrate_l"] * SOIL_KG_L
            + tray["dome_installed"] * weight("seedling_dome") + labels * weight("plant_labels"))


def status(c, settings=None):
    settings = settings or balcony_settings(c)
    limit = settings["load_limit_kg"]
    side = (settings["floor_area_m2"] * 10000) ** .5
    pots, boxes = {}, {}
    overflow_pots, overflow_boxes = set(), set()
    for pot in c.execute("SELECT * FROM pots WHERE id>0 AND stored=0 ORDER BY id"):
        pid = pot["id"]
        pots[pid] = pot_weight(c, pot)
        if not inside(side, pot["x_cm"], pot["y_cm"], pot["footprint_cm2"] ** .5):
            overflow_pots.add(pid)
    for box in c.execute("SELECT * FROM fungus_boxes WHERE stored=0 ORDER BY id"):
        bid = box["id"]
        boxes[bid] = box_weight(c, bid)
        if not inside(side, box["x"], box["y"], WIDTH_CM):
            overflow_boxes.add(bid)
    used = sum(pots.values()) + sum(boxes.values())
    used += sum(tank_weight(tank) for tank in c.execute("SELECT * FROM irrigation_tanks WHERE stored=0"))
    used += sum(tray_weight(c,tray) for tray in c.execute("SELECT * FROM seedling_trays WHERE stored=0"))
    used += c.execute("SELECT count(*) FROM bee_hive WHERE stored=0").fetchone()[0] * weight("beehive")
    used += c.execute("SELECT count(*) FROM sketch_frames WHERE sketch_id IS NOT NULL").fetchone()[0] * weight("sketch_frame")
    hive = c.execute("SELECT x_cm,y_cm FROM bee_hive WHERE stored=0").fetchone()
    hive_overflow = bool(hive and hive["x_cm"] is not None and hive["y_cm"] is not None
                         and not inside(side,hive["x_cm"],hive["y_cm"],40))
    overweight = used > limit + 1e-8
    if overweight:
        overflow_pots.update(pots)
        overflow_boxes.update(boxes)
    return dict(used_kg=used, limit_kg=limit, remaining_kg=max(0, limit-used), overweight=overweight,
                pot_weights=pots, box_weights=boxes, overflow_pots=sorted(overflow_pots),
                overflow_boxes=sorted(overflow_boxes), hive_overflow=hive_overflow)


def inside(side, x, y, width):
    return x >= 0 and y >= 0 and x + width <= side + 1e-8 and y + width <= side + 1e-8


def check(c, added):
    if added <= 0:
        return None
    capacity = settled_status(c)
    if added > capacity["remaining_kg"] + 1e-8:
        return {"ok": False, "error": f"阳台承重不足：剩余 {capacity['remaining_kg']:.2f} kg，需要 {added:.2f} kg"}
    return None


def planting_error(c, container_id, kind="pots"):
    if container_id in settled_status(c)["overflow_" + kind]:
        return {"ok": False, "error": "容器处于超额占用，移回合法区域或扩容后才能开始新一轮种植"}
    return None


def settled_status(c):
    from .engine import now_utc
    from .facilities import settle
    settle(c,now_utc())
    return status(c)


def new_placement_error(c,added):
    error=check(c,added)
    if error:
        return error
    capacity=status(c)
    if capacity["overflow_boxes"] or capacity["overflow_pots"] or capacity["hive_overflow"]:
        return {"ok":False,"error":"阳台仍有超额占用，请先搬迁、收纳或扩容，再摆放新物品"}
    return None
