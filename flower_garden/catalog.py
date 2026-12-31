"""Balcony flower catalogue. Parameters are initial game-balance values, not horticultural guarantees."""

def weights(form=.20, color=.15, size=.10, openness=.20, health=.20, damage_free=.15):
    return {"form":form,"color":color,"size":size,"openness":openness,"health":health,"damage_free":damage_free}

def species(name, growth, propagation, days, tmin, tmax, water, light, nutrient, root, seed_price, flower_price, score=None):
    # V1 game pacing: compress real-world maturity while preserving species differences.
    # Annuals ~28%, perennials/shrubs ~32%, geophytes ~32% of reference duration.
    scale = 0.28 if growth == "annual" else 0.32
    game_days = max(7, int(round(days * scale)))
    return {
        "name":name, "growth_type":growth, "propagation":propagation,
        "reference_days_to_maturity":days, "days_to_maturity":game_days,
        "optimal_temp_min":tmin, "optimal_temp_max":tmax,
        "water_need":water, "light_need":light, "nutrient_need":nutrient,
        "root_volume_l":root, "base_seed_price":seed_price, "base_flower_price":flower_price,
        "height_growth_cm_day": (
            0.34 if growth == "annual" else
            0.20 if growth in ("perennial_shrub","perennial_subshrub") else
            0.13 if growth in ("bulb_perennial","corm_perennial","tuber_perennial") else 0.17
        ) * min(1.35, 0.85 + root * 0.025),
        "canopy_growth_cm_day": (
            0.30 if growth == "annual" else
            0.23 if growth in ("perennial_shrub","perennial_subshrub") else
            0.12 if growth in ("bulb_perennial","corm_perennial","tuber_perennial") else 0.18
        ) * min(1.35, 0.85 + root * 0.025),
        "flowering_days": 7 if growth == "annual" else (5 if growth in ("bulb_perennial","corm_perennial","tuber_perennial") else 6),
        "rebloom_interval_days": 14 if growth in ("perennial","perennial_subshrub","perennial_shrub") else 0,
        "dormancy_days": 25 if growth in ("bulb_perennial","corm_perennial","tuber_perennial") else 0,
        "germination_days": max(2, min(10, int(round(game_days * 0.10)))),
        "score_weights":score or weights()
    }

SPECIES = {
    # Easy annuals and bedding flowers
    "marigold": species("万寿菊","annual","seed",35,18,28,.55,.70,.45,1.5,10,8),
    "zinnia": species("矮生百日草","annual","seed",42,20,30,.50,.85,.50,2.0,13,10,weights(.25,.15,.10,.20,.20,.10)),
    "cosmos": species("波斯菊","annual","seed",55,16,27,.35,.85,.25,3.0,10,9),
    "sunflower_dwarf": species("矮生向日葵","annual","seed",60,18,30,.55,.95,.55,8.0,16,15,weights(.20,.15,.20,.15,.15,.15)),
    "daisy": species("雏菊","perennial","seed",75,10,22,.55,.65,.35,3.0,20,10),
    "calendula": species("金盏花","annual","seed",45,10,22,.45,.75,.35,2.0,12,9),
    "snapdragon": species("金鱼草","annual","seed",75,12,23,.55,.75,.50,4.0,16,14,weights(.25,.15,.10,.20,.20,.10)),
    "celosia": species("鸡冠花","annual","seed",65,20,30,.45,.85,.45,3.0,14,12),
    "balsam": species("凤仙花","annual","seed",50,18,28,.75,.55,.45,2.5,10,8),
    "impatiens": species("非洲凤仙","annual","seed",65,18,25,.80,.35,.55,3.0,18,13),
    # Long-flowering and patio favourites
    "petunia": species("矮牵牛","annual","seed",45,16,25,.70,.75,.65,2.5,16,12),
    "geranium": species("天竺葵","perennial","cutting",80,15,25,.40,.80,.45,4.0,35,18),
    "begonia": species("四季海棠","perennial","seed",80,18,25,.65,.40,.55,3.0,30,16),
    "african_daisy": species("非洲菊","perennial","seed",100,15,25,.55,.75,.60,5.0,38,22,weights(.25,.15,.15,.15,.20,.10)),
    "chrysanthemum": species("小菊","perennial","cutting",100,15,23,.55,.75,.65,5.0,35,20),
    # Shrubs and fragrant flowers
    "lavender": species("薰衣草","perennial_subshrub","seed",90,15,26,.30,.90,.25,5.0,32,16),
    "rose": species("月季","perennial_shrub","cutting",120,18,25,.55,.90,.65,12.0,56,35,weights(.25,.15,.10,.15,.20,.15)),
    "mini_rose": species("迷你月季","perennial_shrub","cutting",100,18,25,.55,.85,.60,6.0,48,28,weights(.25,.15,.10,.15,.20,.15)),
    "hydrangea": species("绣球","perennial_shrub","cutting",150,15,25,.85,.40,.55,15.0,63,38,weights(.20,.20,.15,.15,.20,.10)),
    "jasmine": species("茉莉","perennial_shrub","cutting",120,20,30,.65,.85,.55,8.0,53,30),
    "gardenia": species("栀子花","perennial_shrub","cutting",150,18,26,.75,.55,.60,10.0,60,36,weights(.20,.15,.10,.20,.20,.15)),
    # Bulbs and corms
    "tulip": species("郁金香","bulb_perennial","bulb",100,8,18,.45,.75,.35,5.0,36,24,weights(.25,.15,.15,.20,.15,.10)),
    "hyacinth": species("风信子","bulb_perennial","bulb",90,8,18,.45,.60,.35,3.0,31,20),
    "narcissus": species("水仙","bulb_perennial","bulb",100,8,18,.50,.65,.30,4.0,29,18),
    "freesia": species("小苍兰","corm_perennial","corm",110,12,22,.50,.75,.45,5.0,34,22),
    "cyclamen": species("仙客来","tuber_perennial","tuber",120,10,20,.50,.40,.40,4.0,38,25,weights(.20,.20,.10,.20,.20,.10)),
}

ITEMS = {}
for species_id, data in SPECIES.items():
    method = data["propagation"]
    label = {"seed":"种子","bulb":"种球","corm":"球茎","tuber":"块茎","cutting":"扦插苗"}[method]
    kind = "seed" if method == "seed" else ("cutting" if method == "cutting" else "bulb")
    item_id = f"seed_{species_id}"
    ITEMS[item_id] = {
        "name":f"{data['name']}{label}", "kind":kind, "species_id":species_id,
        "price":data["base_seed_price"], "unit":"包" if method=="seed" else ("株" if method=="cutting" else "个")
    }

ITEMS.update({
    "sketch_album": {"name":"写生画册","kind":"album","price":200,"unit":"本"},
    "sketch_frame": {"name":"写生画框","kind":"frame","price":50,"unit":"个"},
    "pot_small": {"name":"小型塑料盆（2L）","kind":"pot","capacity_l":2.0,"footprint_cm2":225,"price":15,"durability":100,"unit":"个"},
    "pot_medium": {"name":"中型陶盆（8L）","kind":"pot","capacity_l":8.0,"footprint_cm2":900,"price":45,"durability":100,"unit":"个"},
    "pot_large": {"name":"大型树脂盆（15L）","kind":"pot","capacity_l":15.0,"footprint_cm2":1600,"price":75,"durability":100,"unit":"个"},
    "soil_basic": {"name":"通用营养土","kind":"soil","price":3,"unit_price":"per_litre","unit":"L"},
    "soil_seedling": {"name":"无菌育苗基质","kind":"soil","price":4,"unit_price":"per_litre","unit":"L"},
    "soil_acid": {"name":"酸性植物基质","kind":"soil","price":5,"unit_price":"per_litre","unit":"L"},
    "soil_cactus": {"name":"高排水颗粒基质","kind":"soil","price":5,"unit_price":"per_litre","unit":"L"},
    "nutrient_balanced": {"name":"均衡营养液（100ml）","kind":"nutrient","price":12,"ml":100,"unit":"瓶"},
    "nutrient_bloom": {"name":"促花营养液（100ml）","kind":"nutrient","price":15,"ml":100,"unit":"瓶"},
    "shears": {"name":"园艺剪","kind":"tool","price":30,"durability":100,"unit":"把"},

    "fungicide_sulfur": {"name":"硫制剂杀菌剂","kind":"treatment","price":14,"unit":"瓶","treats":["powdery_mildew"],"effectiveness":65},
    "fungicide_bio": {"name":"生物杀菌剂","kind":"treatment","price":18,"unit":"瓶","treats":["gray_mold"],"effectiveness":58},
    "fungicide_copper": {"name":"广谱杀菌剂","kind":"treatment","price":16,"unit":"瓶","treats":["leaf_spot"],"effectiveness":62},
    "biofungicide_trichoderma": {"name":"木霉菌生防制剂","kind":"treatment","price":20,"unit":"瓶","treats":["root_rot","damping_off"],"effectiveness":60},
    "insecticidal_soap": {"name":"园艺杀虫皂","kind":"treatment","price":13,"unit":"瓶","treats":["aphids","whiteflies","thrips","fungus_gnats"],"effectiveness":62},
    "miticide_soap": {"name":"叶螨防治剂","kind":"treatment","price":17,"unit":"瓶","treats":["spider_mites"],"effectiveness":65},
    "sticky_traps": {"name":"黄色粘虫板（10片）","kind":"trap","price":8,"unit":"包"},
    "perlite": {"name":"珍珠岩改良颗粒","kind":"amendment","price":6,"unit":"L"},
    "preventive_horticultural_oil": {"name":"园艺矿物油（预防护理）","kind":"prevention","price":16,"unit":"瓶","prevents":["aphids","spider_mites","whiteflies","thrips"],"duration_days":7,"prevention_strength":0.45},
    "preventive_soil_bio": {"name":"土壤生防菌剂（预防护理）","kind":"prevention","price":19,"unit":"包","prevents":["root_rot","damping_off","fungus_gnats"],"duration_days":10,"prevention_strength":0.5},
    "pollination_brush": {"name":"授粉笔","kind":"tool","price":15,"unit":"支","durability":15},
    "seed_trait_analyzer": {"name":"种子性状检测仪","kind":"tool","price":150,"unit":"台"},
    "seed_trait_reagent": {"name":"检测试剂","kind":"tool","price":1,"unit":"份"},
    "watering_can": {"name":"长嘴浇水壶","kind":"tool","price":22,"durability":100,"unit":"把",
                     "description":"单盆或全阳台自动补水，默认补到 75%，可自定 0～100%。达到目标的植株跳过。每实际浇灌一盆扣 1 点耐久，归零损坏。逐株手动浇水免费。"},
    "spray_bottle": {"name":"手压喷雾壶","kind":"tool","price":18,"durability":100,"unit":"把"},
    "soil_meter": {"name":"土壤pH/NPK检测仪","kind":"tool","price":58,"durability":100,"unit":"台"},
    "seedling_tray": {"name":"育苗盘（72穴）","kind":"tool","price":16,"durability":100,"unit":"个"},
    "seedling_dome": {"name":"育苗保湿透明罩","kind":"tool","price":12,"durability":100,"unit":"个"},
    "plant_labels": {"name":"植物标签牌（20枚）","kind":"tool","price":6,"unit":"包"},
    "fertilizer_slow": {"name":"缓释颗粒肥（500g）","kind":"solid_fertilizer","price":22,"grams":500,"npk":[3.0,2.0,2.5],"salinity":0.35,"unit":"袋"},
    "fertilizer_bloom": {"name":"磷钾促花颗粒肥（300g）","kind":"solid_fertilizer","price":19,"grams":300,"npk":[0.8,3.5,3.8],"salinity":0.3,"unit":"袋"},
    "fertilizer_iron": {"name":"螯合铁微量元素肥（100g）","kind":"solid_fertilizer","price":15,"grams":100,"npk":[0.0,0.0,0.0],"iron":3.0,"salinity":0.15,"unit":"瓶"},
    "pot_hanging": {"name":"吊盆（5L）","kind":"pot","capacity_l":5.0,"footprint_cm2":400,"price":38,"durability":100,"unit":"个"},
    "trellis_small": {"name":"小型攀爬支架","kind":"plant_support","height_cm":60,"price":18,"durability":100,"unit":"个"},
    "trellis_large": {"name":"大型攀爬架","kind":"plant_support","height_cm":120,"price":32,"durability":100,"unit":"个"},
    "plant_stakes": {"name":"支撑杆套装（5根）","kind":"plant_support","height_cm":80,"price":12,"durability":100,"unit":"套"},
    "shade_cloth": {"name":"遮阳网（盆用）","kind":"pot_cover","price":20,"durability":100,"unit":"张","light_factor":0.78},
    "frost_cover": {"name":"防寒罩（盆用）","kind":"pot_cover","price":24,"durability":100,"unit":"个","temperature_bonus_c":3.0},
    "insect_net": {"name":"防虫网罩（盆用）","kind":"pot_cover","price":26,"durability":100,"unit":"个","pest_protection":0.45},
})

from .irrigation import TANK_ITEMS, DRIP_ITEM
ITEMS.update(TANK_ITEMS)
ITEMS["drip_kit"] = DRIP_ITEM

from .bees import HIVE_ITEM, SUGAR_ITEM, QUEEN_ITEM
ITEMS.update({"beehive": HIVE_ITEM, "bee_sugar": SUGAR_ITEM, "bee_queen": QUEEN_ITEM})

from .fungi_catalog import SHOP as FUNGI_SHOP
ITEMS.update(FUNGI_SHOP)
