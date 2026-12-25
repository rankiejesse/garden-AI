"""Starter catalogue. Values are game-balance parameters, not horticultural guarantees."""

SPECIES = {
    "marigold": {
        "name": "万寿菊", "growth_type": "annual", "propagation": "seed",
        "days_to_maturity": 35, "optimal_temp_min": 18.0, "optimal_temp_max": 28.0,
        "water_need": 0.55, "light_need": 0.70, "nutrient_need": 0.45,
        "root_volume_l": 1.5, "base_seed_price": 12, "base_flower_price": 8,
        "score_weights": {"form": .20, "color": .15, "size": .10, "openness": .20, "health": .20, "damage_free": .15}
    },
    "zinnia": {
        "name": "矮生百日草", "growth_type": "annual", "propagation": "seed",
        "days_to_maturity": 42, "optimal_temp_min": 20.0, "optimal_temp_max": 30.0,
        "water_need": .50, "light_need": .85, "nutrient_need": .50,
        "root_volume_l": 2.0, "base_seed_price": 15, "base_flower_price": 10,
        "score_weights": {"form": .25, "color": .15, "size": .10, "openness": .20, "health": .20, "damage_free": .10}
    },
    "petunia": {
        "name": "矮牵牛", "growth_type": "annual", "propagation": "seed",
        "days_to_maturity": 45, "optimal_temp_min": 16.0, "optimal_temp_max": 25.0,
        "water_need": .70, "light_need": .75, "nutrient_need": .65,
        "root_volume_l": 2.5, "base_seed_price": 18, "base_flower_price": 12,
        "score_weights": {"form": .20, "color": .20, "size": .10, "openness": .20, "health": .20, "damage_free": .10}
    },
    "lavender": {
        "name": "薰衣草", "growth_type": "perennial_subshrub", "propagation": "seed",
        "days_to_maturity": 90, "optimal_temp_min": 15.0, "optimal_temp_max": 26.0,
        "water_need": .30, "light_need": .90, "nutrient_need": .25,
        "root_volume_l": 5.0, "base_seed_price": 25, "base_flower_price": 16,
        "score_weights": {"form": .15, "color": .20, "size": .05, "openness": .20, "health": .25, "damage_free": .15}
    }
}

ITEMS = {
    "seed_marigold": {"name": "万寿菊种子", "kind": "seed", "species_id": "marigold", "price": 12, "unit": "包"},
    "seed_zinnia": {"name": "矮生百日草种子", "kind": "seed", "species_id": "zinnia", "price": 15, "unit": "包"},
    "seed_petunia": {"name": "矮牵牛种子", "kind": "seed", "species_id": "petunia", "price": 18, "unit": "包"},
    "seed_lavender": {"name": "薰衣草种子", "kind": "seed", "species_id": "lavender", "price": 25, "unit": "包"},
    "pot_small": {"name": "小型塑料盆（2L）", "kind": "pot", "capacity_l": 2.0, "footprint_cm2": 225, "price": 15, "durability": 100, "unit": "个"},
    "pot_medium": {"name": "中型陶盆（8L）", "kind": "pot", "capacity_l": 8.0, "footprint_cm2": 900, "price": 45, "durability": 100, "unit": "个"},
    "soil_basic": {"name": "通用营养土", "kind": "soil", "price": 3, "unit_price": "per_litre", "unit": "L"},
    "nutrient_balanced": {"name": "均衡营养液（100ml）", "kind": "nutrient", "price": 12, "ml": 100, "unit": "瓶"},
    "shears": {"name": "园艺剪", "kind": "tool", "price": 30, "durability": 100, "unit": "把"}
}
