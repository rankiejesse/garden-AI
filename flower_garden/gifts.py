"""Transfer garden gifts without losing item age, traits, or provenance."""
from . import bees, storage
from .catalog import SPECIES


KINDS = {"flower":"鲜花","dried_flower":"干花","dried_bouquet":"干花束",
         "bouquet":"鲜花束","honey":"蜂蜜","hybrid_seed":"杂交种子"}
SEED_COOLDOWN_DAYS=2


def flower_is_gift(c,flower):
    return bool(c.execute("""SELECT 1 FROM received_flower_origins
        WHERE plant_id=? AND transfer_kind='gift'""",(flower["plant_id"],)).fetchone())


def available_honey(c,honey_type):
    row=c.execute("""SELECT s.quantity-coalesce(g.quantity,0)
        FROM bee_honey_stock s LEFT JOIN received_honey g USING(honey_type)
        WHERE s.honey_type=?""",(honey_type,)).fetchone()
    return max(0,row[0]) if row else 0


def bouquet_stems(c,item_id):
    return c.execute("""SELECT f.* FROM bouquet_flowers b JOIN flowers f ON f.id=b.flower_id
        WHERE b.bouquet_id=? ORDER BY f.id""",(item_id,)).fetchall()


def dried_stems(c,item_id):
    return c.execute("""SELECT d.id AS dried_id,d.preserved_at,d.dedication,d.image_url,f.*
        FROM keepsake_stems k JOIN dried_flowers d ON d.id=k.dried_id JOIN flowers f ON f.id=d.flower_id
        WHERE k.keepsake_id=? ORDER BY d.id""",(item_id,)).fetchall()


def choices(c,now):
    from .fair import fresh
    result=[]
    def add(kind,key,name,quantity=1):
        result.append(dict(kind=kind,item_id=str(key),name=name,quantity=quantity))
    for f in c.execute("SELECT * FROM flowers WHERE status='inventory' ORDER BY id"):
        if fresh(f,now)["score"]>0 and not flower_is_gift(c,f):
            add("flower",f["id"],SPECIES[f["species_id"]]["name"])
    for f in c.execute("""SELECT d.id AS dried_id,f.* FROM dried_flowers d JOIN flowers f ON d.flower_id=f.id
        LEFT JOIN keepsake_stems k ON k.dried_id=d.id WHERE k.dried_id IS NULL AND f.status<>'gifted'"""):
        if not flower_is_gift(c,f):
            add("dried_flower",f["dried_id"],SPECIES[f["species_id"]]["name"])
    for b in c.execute("SELECT * FROM bouquets WHERE status='inventory'"):
        stems=bouquet_stems(c,b["id"])
        if stems and storage.grade(b,now)>0 and not any(flower_is_gift(c,f) for f in stems):
            add("bouquet",b["id"],b["recipe_name"])
    for b in c.execute("SELECT * FROM keepsakes"):
        stems=dried_stems(c,b["id"])
        if stems and not any(flower_is_gift(c,f) for f in stems):
            add("dried_bouquet",b["id"],b["name"])
    for item in bees.honey_inventory(c):
        quantity=available_honey(c,item["honey_type"])
        if quantity:
            add("honey",item["honey_type"],item["name"],quantity)
    return result
