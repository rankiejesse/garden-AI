from math import sqrt
from .catalog import SPECIES
from .fungi_catalog import FUNGI

WORLD_WINDOW_DAYS = 15
WORLD_PREMIUM = .30
WORLD_DEMAND_FACTOR = .25
WORLD_DEMAND_FACTORS = {"flower": .4, "fungus": WORLD_DEMAND_FACTOR, "honey": WORLD_DEMAND_FACTOR}
WORLD_MINIMUM_DEMAND = 18

def demand(item, active, *, world=False):
    kind, key = item.split(":", 1)
    if kind == "flower":
        spec = SPECIES[key]
        flow = 1.6 * sqrt(14 / spec["days_to_maturity"]) / sqrt(spec["base_seed_price"] / 5)
    elif kind == "fungus":
        spec = FUNGI[key]
        flow = 1.8 * sqrt(sum(spec.yields) / 10) * sqrt(45 / sum(spec.hours)) / sqrt(spec.bag_price / 10)
    else:
        flow = .65 if key == "wildflower" else .35
    raw_capacity = 12 + max(0, active) * flow
    if world:
        return max(WORLD_MINIMUM_DEMAND, round(WORLD_DEMAND_FACTORS[kind] * raw_capacity))
    return max(12, round(raw_capacity))


def multiplier(sold, capacity, *, world=False):
    ratio = max(0, sold) / capacity
    if ratio <= 1:
        return 1 + WORLD_PREMIUM * (1-ratio) if world else 1 + .5 * (1-ratio**2)
    return .55 + .45 / (1+(ratio-1)**2)


def quote(base, sold, capacity, quantity=1, *, world=False):
    return round(sum(round(base * multiplier(sold+i, capacity,world=world), 2) for i in range(quantity)), 2)


def rows(count, active, *, legacy_count=None):
    from .bees import honey_catalog
    result=[]
    for kind,catalog in (("flower",SPECIES),("honey",honey_catalog()),("fungus",FUNGI)):
        for key,spec in catalog.items():
            item=kind+":"+key
            base=spec.price if kind=="fungus" else spec["base_flower_price" if kind=="flower" else "price"]
            name=spec.name if kind=="fungus" else spec["name"]
            sold=count(item)
            world=legacy_count is not None
            capacity=demand(item,active,world=world)
            factor=multiplier(sold,capacity,world=world)
            result.append(dict(item_id=item,name=name,base_price=base,market_price=round(base*factor,2),
                               sold_last_7_days=legacy_count(item) if world else sold,
                               **({"sold_last_15_days":sold} if world else {}),
                               demand_capacity=capacity,change_pct=round((factor-1)*100,2),
                               supply_multiplier=round(factor,4)))
    return result
