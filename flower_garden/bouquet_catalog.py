"""Bouquet recipes and styles. Recipe composition is a gameplay rule, not a florist standard."""

BOUQUETS = {
    "single_statement": {
        "name":"一枝成诗", "description":"单枝主花搭配简洁包装，突出花朵本身。",
        "min_flowers":1, "max_flowers":3, "allowed_species":None, "required_species":[],
        "packaging_cost":2, "market_multiplier":1.00
    },
    "spring_meadow": {
        "name":"春日花野", "description":"轻盈、多色、自然散落感的春日混合花束。",
        "min_flowers":4, "max_flowers":12, "allowed_species":["daisy","cosmos","calendula","zinnia","snapdragon","freesia"],
        "required_species":[]
    },
    "sunny_day": {
        "name":"晴日来信", "description":"明亮暖色系，以向日葵和金盏花为视觉中心。",
        "min_flowers":3, "max_flowers":9, "allowed_species":["sunflower_dwarf","marigold","calendula","zinnia","celosia"],
        "required_species":["sunflower_dwarf"]
    },
    "pink_cloud": {
        "name":"粉色云朵", "description":"柔和粉色系，适合雏菊、月季与矮牵牛。",
        "min_flowers":3, "max_flowers":10, "allowed_species":["mini_rose","rose","petunia","daisy","begonia","african_daisy"],
        "required_species":[]
    },
    "rose_classic": {
        "name":"经典玫瑰", "description":"以月季或迷你月季为主体的经典花束。",
        "min_flowers":3, "max_flowers":15, "allowed_species":["rose","mini_rose","lavender","daisy"],
        "required_species":["rose"]
    },
    "lavender_dream": {
        "name":"薰衣草之梦", "description":"紫色、蓝紫色调，强调香草花园气息。",
        "min_flowers":3, "max_flowers":12, "allowed_species":["lavender","hyacinth","freesia","petunia"],
        "required_species":["lavender"]
    },
    "white_moonlight": {
        "name":"月光白", "description":"白色与浅色花材组合，清爽克制。",
        "min_flowers":3, "max_flowers":12, "allowed_species":["jasmine","gardenia","narcissus","daisy","hydrangea","freesia"],
        "required_species":[]
    },
    "summer_breeze": {
        "name":"夏日微风", "description":"耐热草花混搭，适合明亮轻快的夏季主题。",
        "min_flowers":4, "max_flowers":14, "allowed_species":["zinnia","cosmos","sunflower_dwarf","celosia","marigold","petunia"],
        "required_species":[]
    },
    "autumn_gold": {
        "name":"秋日鎏金", "description":"金黄、橙色与铜色花材，强调秋季层次。",
        "min_flowers":3, "max_flowers":12, "allowed_species":["marigold","calendula","chrysanthemum","celosia","sunflower_dwarf"],
        "required_species":[]
    },
    "winter_fragrance": {
        "name":"冬日香气", "description":"以风信子、水仙、小苍兰等球根花材为主。",
        "min_flowers":2, "max_flowers":9, "allowed_species":["hyacinth","narcissus","freesia","cyclamen","tulip"],
        "required_species":[]
    },
    "hydrangea_cloud": {
        "name":"绣球云团", "description":"以绣球为主体的大体量花束。",
        "min_flowers":1, "max_flowers":5, "allowed_species":["hydrangea","rose","jasmine","daisy"],
        "required_species":["hydrangea"]
    },
    "florist_mix": {
        "name":"花园混合款", "description":"不限制品种的自由搭配，按花材平均品质定价。",
        "min_flowers":2, "max_flowers":30, "allowed_species":None, "required_species":[],
        "packaging_cost":4, "market_multiplier":1.20
    }
}


# Style constraints are part of the public catalog as well as validation.
BOUQUETS["rose_classic"].update(required_species=[], required_any=["rose","mini_rose"])
BOUQUETS["pink_cloud"]["colors"] = ["粉红","淡粉","粉色","珊瑚粉"]
BOUQUETS["white_moonlight"]["colors"] = ["白色","乳白","纯白","雪白"]
BOUQUETS["florist_mix"]["description"] = "自由搭配，逐枝计价。"
for recipe in BOUQUETS.values():
    recipe.setdefault("market_multiplier", 1.25)
    recipe.setdefault("packaging_cost", 4)
    recipe.setdefault("required_any", [])
    recipe.setdefault("colors", [])


def bouquet_quote(rows, recipe, prices, colors, *, stem_prices=None):
    species = {r["species_id"] for r in rows}
    allowed = recipe["allowed_species"]
    if allowed is not None and not species.issubset(allowed):
        return {"ok":False,"error":"所选花材不符合该款式的花材范围"}
    if not species.issuperset(recipe["required_species"]) or (
            recipe["required_any"] and not species.intersection(recipe["required_any"])):
        return {"ok":False,"error":"缺少该款式要求的主花材"}
    if recipe["colors"] and not set(colors).issubset(recipe["colors"]):
        return {"ok":False,"error":"该款式仅接受："+"、".join(recipe["colors"])}
    diversity = min(len(species)-1, 3) * .03
    quoted = stem_prices if stem_prices is not None else [prices[row["species_id"]] for row in rows]
    value = sum(price*row["score"]/100 for price,row in zip(quoted,rows))
    total = round(sum(quoted),2)
    actual = round(value * recipe["market_multiplier"] * (1+diversity), 2)
    cost = recipe["packaging_cost"]
    return dict(ok=True, score=round(sum(r["score"] for r in rows)/len(rows),2),
                market_price=total, actual_price=actual, packaging_cost=cost,
                market_multiplier=recipe["market_multiplier"], diversity_bonus=diversity,
                after_packaging=round(actual-cost,2))
