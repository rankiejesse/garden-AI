from math import sqrt
from .catalog import SPECIES
from .fungi_catalog import FUNGI


def demand(item, active):
    kind, key = item.split(":", 1)
    if kind == "flower":
        spec = SPECIES[key]
        flow = 1.6 * sqrt(14 / spec["days_to_maturity"]) / sqrt(spec["base_seed_price"] / 5)
    elif kind == "fungus":
        spec = FUNGI[key]
        flow = 1.8 * sqrt(sum(spec.yields) / 10) * sqrt(45 / sum(spec.hours)) / sqrt(spec.bag_price / 10)
    else:
        flow = .65 if key == "wildflower" else .35
    return max(12, round(12 + max(0, active) * flow))


def multiplier(sold, capacity):
    ratio = max(0, sold) / capacity
    if ratio <= 1:
        return 1 + .5 * (1-ratio**2)
    return .55 + .45 / (1+(ratio-1)**2)


def quote(base, sold, capacity, quantity=1):
    return round(sum(round(base * multiplier(sold+i, capacity), 2) for i in range(quantity)), 2)


def rows(count, active):
    from .bees import honey_catalog
    result=[]
    for kind,catalog in (("flower",SPECIES),("honey",honey_catalog()),("fungus",FUNGI)):
        for key,spec in catalog.items():
            item=kind+":"+key
            base=spec.price if kind=="fungus" else spec["base_flower_price" if kind=="flower" else "price"]
            name=spec.name if kind=="fungus" else spec["name"]
            sold=count(item)
            capacity=demand(item,active)
            factor=multiplier(sold,capacity)
            result.append(dict(item_id=item,name=name,base_price=base,market_price=round(base*factor,2),
                               sold_last_7_days=sold,demand_capacity=capacity,change_pct=round((factor-1)*100,2),
                               supply_multiplier=round(factor,4)))
    return result
