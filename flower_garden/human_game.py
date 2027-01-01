"""Projection for the human game screens. Rules and mutations belong to the garden engine."""
from base64 import b64encode
from datetime import datetime, timedelta
from io import BytesIO

from . import bees, breeding, discovery, expansion, festival, fungi, gallery, growth, pro_breeding, server, storage
from .catalog import ITEMS, SPECIES
from .environment import balcony_settings, base_balcony_settings
from .fair import fresh
from .fungi_catalog import FUNGI
from .growth_art import fungus_art
from . import loads
from .plant_health import ISSUES
from .seasons import season_board_for, genes
from .shop_usage import product_growth, usage
from .lifecycle import shop_lifecycle

MAX_UPLOAD = 2_000_000
MAX_ART = 200_000


def normalize_photo(raw):
    """Decode only the supported still formats and encode fresh pixels without metadata."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError("请选择小于 2 MB 的图片。")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 16_000_000 or getattr(source, "n_frames", 1) != 1:
                raise ValueError("请选择面积较小的静态 JPG、PNG 或 WebP 图片。")
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1080, 1080))
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            image.info.clear()
            for quality in (86, 75, 62, 48, 35):
                out = BytesIO()
                image.save(out, "WEBP", quality=quality, method=3)
                if out.tell() <= MAX_ART:
                    return b64encode(out.getvalue()).decode("ascii")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("图片无法读取，请选择有效的 JPG、PNG 或 WebP。") from None
    raise ValueError("图片压缩后仍超过 200 KB，请裁剪或换一张。")


def layout(conn, *, public=False):
    side = (balcony_settings(conn)["floor_area_m2"] * 10000) ** .5
    result = []
    accessories = {}
    for row in conn.execute("SELECT pot_id,item_id FROM pot_equipment WHERE durability>0 ORDER BY id"):
        accessories.setdefault(row["pot_id"], []).append(row["item_id"])
    for row in conn.execute("""SELECT p.id,p.item_id,p.x_cm,p.y_cm,p.footprint_cm2,p.hang_height_cm,p.soil_l,
                                       b.drainage,b.organic_matter
                                 FROM pots p LEFT JOIN soil_batches b ON b.id=p.soil_batch_id
                                 WHERE p.id>0 AND p.stored=0"""):
        result.append(dict(id=row["id"], type="pot", item_id=row["item_id"], x=row["x_cm"], y=row["y_cm"],
                           width=row["footprint_cm2"] ** .5, height=row["hang_height_cm"],
                           equipment=accessories.get(row["id"], []),
                           substrate=(("gritty" if (row["drainage"] or 0)>=80 else
                                       "peat" if (row["organic_matter"] or 0)>=40 else "loam")
                                      if row["soil_l"]>0 else None)))
    for row in conn.execute("SELECT id,x,y FROM fungus_boxes WHERE stored=0"):
        result.append(dict(id=row["id"], type="fungus", x=row["x"], y=row["y"], width=fungi.WIDTH_CM, height=0))
    hive = bees.hive_position(conn)
    if hive:
        result.append(dict(id=1, type="hive", x=hive[0], y=hive[1], width=bees.HIVE_WIDTH_CM, height=0))
    base_side = (base_balcony_settings(conn)["floor_area_m2"] * 10000) ** .5
    permanent = expansion.status(conn)
    bands = []
    area = (base_side / 100) ** 2
    for entry in permanent["tiers"]:
        if entry["state"] == "owned":
            area += entry["area_m2"]
            bands.append({"tier":entry["tier"],"side":(area * 10000) ** .5})
    display_side=max([side,*[max(item["x"],item["y"])+item["width"] for item in result]])
    return {"side":side, "display_side":display_side, "base_side":base_side, "bands":bands, "objects":result}


def snapshot(conn, now, status, *, mode, speed):
    stock = {item["item_id"]: item["quantity"] for item in status["inventory"]}
    frames = gallery.frames(conn)
    albums = conn.execute("SELECT count(*) FROM sketch_albums").fetchone()[0]
    limits = {"sketch_frame": (10, gallery.MAX_FRAMES-len(frames)),
              "sketch_album": (2, 2-albums), "beehive": (1, int(not status["bees"]["hive"] and not stock.get("beehive")))}
    products = []
    for key, item in ITEMS.items():
        cap, remaining = limits.get(key, (None, None))
        info = usage(key, item)
        species = SPECIES.get(item.get("species_id"))
        fungus = FUNGI.get(item.get("fungus_species"))
        products.append(dict(id=key, name=item["name"], kind=item["kind"],
                             group_kind={"seedling_tray":"seedling_tray","seedling_dome":"seedling_dome","plant_labels":"seedling_label",
                                         "soil_seedling":"nursery_soil"}.get(key,item["kind"]),
                             price=festival.price(item["price"],festival.SHOP_FACTOR,now), base_price=item["price"], unit=item["unit"],
                             purpose=info["purpose"], rules=info["limits"], owned=stock.get(key, 0),
                             limit=cap, remaining=remaining, width=item.get("footprint_cm2", 0) ** .5,
                             seed=item.get("species_id"), treats=item.get("treats", []),
                             weight_kg=loads.weight(key),root_space_l=round(species["root_volume_l"]*.7,2) if species else None,
                             soil_range=server.soil_requirements(item["species_id"]) if species else None,
                             growth_preview=product_growth(item),
                             lifecycle=shop_lifecycle(item["species_id"]) if species else None,
                             culture_needs={field:getattr(fungus,field) for field in ("temperature","humidity","light","air")} if fungus else None))
    plants = []
    pot_items = {pot["id"]:pot["item_id"] for pot in status["pots"]}
    for plant in status["plants"]:
        if plant["uprooted"]:
            continue
        plant_id = plant["id"]
        variant = conn.execute("SELECT name FROM cultivars WHERE plant_id=?", (plant_id,)).fetchone()
        color = discovery.public_color(conn, plant_id)
        view = growth.describe(plant, color)
        problems = [dict(name=ISSUES[row["issue_id"]]["name"], severity=row["severity"],
                         id=row["issue_id"]) for row in conn.execute(
                             "SELECT issue_id,severity FROM plant_issues WHERE plant_id=? AND status='active'", (plant_id,))
                    if row["issue_id"] in ISSUES]
        sterile = plant["sterile"]
        cultivar = pro_breeding.plant_info(conn,plant_id) if sterile and discovery.has_bloom(conn,plant_id) else None
        propagation = server.reproduction.status(conn,plant,now)
        plants.append({**plant, "species":SPECIES[plant["species_id"]]["name"],
                       "name":(cultivar and cultivar["name"]) or
                              (variant[0] if variant and color != "未解锁" else SPECIES[plant["species_id"]]["name"]),
                       "appearance":view, "propagation":propagation, "color":color, "problems":problems,
                       "sterile":sterile, "can_name_hybrid":bool(cultivar and cultivar["can_name"]),
                       "legacy_cultivar_name":variant[0] if cultivar and cultivar["name"] and variant and
                           variant[0] not in {"未命名杂交品种",cultivar["name"]} else None,
                       "breeding":breeding.provenance(conn,plant_id),
                       "portrait":b64encode(growth.illustration(
                           plant,color,pot_item=pot_items.get(plant["pot_id"],"pot_medium")).encode()).decode("ascii"),
                       "icon":b64encode(growth.illustration(plant, color, include_pot=False).encode()).decode("ascii")})
    flowers = []
    for row in conn.execute("SELECT * FROM flowers WHERE status='inventory' ORDER BY id"):
        item = fresh(row,now)
        cut = datetime.fromisoformat(row["harvested_at"])
        expires = cut + timedelta(days=int(-(-row["score"] // 3)))
        flowers.append({**item,"name":SPECIES[item["species_id"]]["name"],"expires":expires.isoformat(),
                        "breeding_multiplier":breeding.flower_multiplier(conn,item), "color":genes(conn,item["plant_id"])[0]})
    cultures = status["fungus_boxes"]
    for box in cultures:
        box["icon"] = fungus_art(box, now)
        current = fungi.last_bag(conn, box["box_id"])
        if current and current["stage"] in fungi.GROWTH:
            species = FUNGI[current["species"]]
            target = species.hours[fungi.GROWTH.index(current["stage"])]
            box["stage_progress"] = min(100, round(current["progress"]/target*100))
            box["batches_left"] = max(0, len(species.yields)-current["batch"])
    dates = season_board_for(conn, now)
    board = {key:dates[key] for key in ("orders","rush_orders","shows","results","classic_show",
                                      "weekly_entered_flower_ids","fulfilled","entered")}
    art = [dict(row) for row in conn.execute(
        "SELECT id,title,note,album,created_at FROM garden_sketches ORDER BY id DESC")]
    cultivars = [{"id":key,"name":item["name"]} for key,item in SPECIES.items()]
    environment = base_balcony_settings(conn)
    permanent = status["balcony_expansion"]
    permanent_shop = [{**item,"base_price":item["price"],"price":festival.price(item["price"],festival.SHOP_FACTOR,now)}
                      for item in expansion.shop_entries(permanent["tiers"],cottage_owned=status["warehouse"]["cottage"])]
    bouquet_materials = {}
    for row in conn.execute("""SELECT bf.bouquet_id,f.species_id,count(*) AS quantity
                                FROM bouquet_flowers bf JOIN bouquets b ON b.id=bf.bouquet_id
                                JOIN flowers f ON f.id=bf.flower_id
                                WHERE b.status IN ('inventory','listed')
                                GROUP BY bf.bouquet_id,f.species_id"""):
        bouquet_materials.setdefault(row["bouquet_id"], []).append(
            {"species":SPECIES[row["species_id"]]["name"], "quantity":row["quantity"]})
    dry_materials = {}
    for row in conn.execute("""SELECT s.keepsake_id,f.species_id,f.plant_id FROM keepsake_stems s
                                JOIN dried_flowers d ON d.id=s.dried_id
                                JOIN flowers f ON f.id=d.flower_id ORDER BY s.dried_id"""):
        dry_materials.setdefault(row["keepsake_id"], []).append(
            {"species_id":row["species_id"], "color":genes(conn,row["plant_id"])[0]})
    return {"mode":mode, "speed":speed, "time":now.isoformat(), "season":dates["name"], "layout":layout(conn),
            "seasonal_seed":{key:dates[key] for key in ("name","species_id","seed_item")},
            "environment":environment, "coins":status["coins"], "permanent_shop":permanent_shop,
            "balcony_expansion":server.expansion_overview(conn), "pots":status["pots"], "stored_pots":status["stored_pots"], "plants":plants, "stock":stock,
            "products":products, "warehouse":status["warehouse"], "flowers":flowers,
            "breeding":breeding.status(conn,now), "festival":status["festival"],"gardener_aid":status["gardener_aid"],
            "bouquets":[{**dict(row), "materials":bouquet_materials.get(row["id"], [])} for row in conn.execute(
                "SELECT id,recipe_id,recipe_name,score,status,actual_price FROM bouquets WHERE status IN ('inventory','listed')")],
            "recipes":server.get_bouquet_catalog(), "fungi":status["fungus_boxes"],
            "stored_fungus_boxes":status["stored_fungus_boxes"], "balcony_load":status["balcony_load"],
            "fungus_species":[{"id": key, "name":item.name, "color":item.color} for key,item in FUNGI.items()],
            "fungus_harvests":[{**dict(row),"species_name":FUNGI[row["species"]].name,
                               "expires":(datetime.fromisoformat(row["taken"])+timedelta(hours=fungi.STOCK_HOURS)).isoformat()}
                              for row in conn.execute("SELECT * FROM fungus_harvests WHERE quantity>0")],
            "specimens":[dict(row) for row in conn.execute("SELECT * FROM fungus_specimens ORDER BY id DESC")],
            "trays":status["seedling_trays"], "seedlings":status["seedlings"], "species":cultivars,
            "bees":status["bees"], "irrigation":status["irrigation"], "facility":status["facility"],
            "board":board, "facility_plans":server.FLOWERHOUSE_TIERS, "art":art, "frames":frames, "albums":albums+1,
            "collection":discovery.summary(conn), "storage_plans":storage.RENT,
            "dried":[{**dict(row), "color":genes(conn,row["plant_id"])[0]} for row in conn.execute(
                """SELECT d.id,d.dedication,f.species_id,f.plant_id FROM dried_flowers d
                JOIN flowers f ON f.id=d.flower_id WHERE d.id NOT IN (SELECT dried_id FROM keepsake_stems)
                ORDER BY d.id DESC""")],
            "keepsakes":[{**dict(row), "materials":dry_materials.get(row["id"], [])} for row in conn.execute("""SELECT k.*,
                (SELECT count(*) FROM keepsake_stems s WHERE s.keepsake_id=k.id) AS stems
                FROM keepsakes k ORDER BY k.id DESC""")]}
