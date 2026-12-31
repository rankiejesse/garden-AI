"""Local flower market. Calendar windows use Beijing time, never client input."""
from datetime import datetime, timedelta, timezone
from random import Random

from .catalog import SPECIES

CN = timezone(timedelta(hours=8))
# Each row is a whole-plant probability distribution in percent.
PALETTES = {
    "marigold": {"橙黄":45,"金黄":32,"柠檬黄":15,"乳白":6,"琥珀镶边":2},
    "zinnia": {"桃红":30,"橘红":25,"金黄":20,"白色":14,"紫红":8,"青柠绿":3},
    "cosmos": {"粉红":40,"白色":28,"玫红":20,"淡粉":9,"酒红镶边":3},
    "sunflower_dwarf": {"金黄":63,"柠檬黄":22,"焦糖橙":10,"乳白":4,"黑樱桃":1},
    "daisy": {"白色":52,"淡粉":26,"粉红":15,"绯红":5,"草莓雪":2},
    "calendula": {"亮橙":51,"金黄":30,"杏黄":12,"乳白":5,"铜红":2},
    "snapdragon": {"粉红":28,"鹅黄":24,"白色":21,"绯红":16,"紫红":7,"蜜桃双色":4},
    "celosia": {"正红":55,"玫红":22,"橙黄":14,"紫红":8,"翡翠绿":1},
    "balsam": {"桃红":36,"粉红":28,"紫色":20,"白色":12,"红白斑":4},
    "impatiens": {"珊瑚粉":33,"绯红":26,"白色":21,"淡紫":15,"星纹粉":5},
    "petunia": {"紫色":31,"粉红":25,"白色":19,"蓝紫":14,"夜空斑":9,"墨黑":2},
    "geranium": {"正红":48,"珊瑚粉":24,"白色":16,"玫红":9,"鲑粉镶边":3},
    "begonia": {"粉红":41,"正红":32,"白色":18,"珊瑚粉":7,"胭脂边":2},
    "african_daisy": {"橘红":30,"金黄":27,"粉红":23,"白色":13,"香槟":6,"双色日落":1},
    "chrysanthemum": {"金黄":34,"白色":29,"粉红":17,"紫红":12,"铜橙":6,"绿玉":2},
    "lavender": {"蓝紫":57,"淡紫":27,"深紫":11,"白色":4,"淡粉":1},
    "rose": {"正红":35,"粉红":23,"白色":18,"香槟":12,"紫灰":7,"双色渐变":4,"黑丝绒":1},
    "mini_rose": {"粉红":31,"正红":24,"淡粉":18,"乳白":13,"杏橙":9,"奶油镶边":4,"烟紫":1},
    "hydrangea": {"蓝色":32,"粉红":27,"淡紫":19,"白色":13,"青绿":7,"星空渐变":2},
    "jasmine": {"纯白":75,"乳白":19,"淡黄":5,"粉尖":1},
    "gardenia": {"白色":68,"乳白":23,"鹅黄":7,"青瓷":2},
    "tulip": {"正红":29,"金黄":24,"粉红":20,"白色":14,"深紫":9,"火焰纹":3,"夜皇后":1},
    "hyacinth": {"蓝紫":38,"粉红":24,"白色":19,"淡紫":12,"鹅黄":6,"墨蓝":1},
    "narcissus": {"白色":56,"金黄":29,"奶黄":10,"橘心":4,"粉冠":1},
    "freesia": {"鹅黄":37,"白色":25,"粉红":17,"淡紫":13,"橘黄":6,"蓝雪":2},
    "cyclamen": {"玫红":39,"粉红":24,"白色":19,"深红":12,"紫红":4,"霜边":2},
}


def is_rare_color(species_id, color):
    return PALETTES.get(species_id, {}).get(color, 100) <= 5


def draw_color(species, rng, exclude=()):
    palette = PALETTES[species]
    choices = [k for k in palette if k not in exclude]
    return rng.choices(choices, weights=[palette[k] for k in choices])[0]


def fresh(row, now):
    f = dict(row)
    cut = datetime.fromisoformat(f["harvested_at"])
    if not cut.tzinfo:
        cut = cut.replace(tzinfo=timezone.utc)
    f["score"] = max(0, round(f["score"] - 3*max(0,(now-cut).days), 2))
    return f


def premiums(now):
    day = now.astimezone(CN)
    for month, start, end, rate, kinds in [
        (2,11,14,1.35,("rose","mini_rose")),
        (3,5,8,1.2,("tulip","freesia")),
        (5,17,20,1.25,("rose","hydrangea")),
        (6,10,30,1.3,("sunflower_dwarf","daisy")),
        (9,7,10,1.25,("geranium","lavender")),
        (12,22,25,1.3,("cyclamen","hyacinth")),
    ]:
        if day.month == month and start <= day.day <= end:
            return dict.fromkeys(kinds, rate)
    return {}


RUSH_TEMPLATES = [
    ("街角咖啡馆",72,2,70,10), ("婚礼花门",48,3,78,24),
    ("收藏家急件",24,3,84,48)]


def rush_orders(now):
    local = now.astimezone(CN)
    epoch = datetime(2026, 1, 1, tzinfo=CN)
    slot = (local-epoch).days // 5
    start = epoch + timedelta(days=slot*5)
    rng = Random(f"rush-{slot}")
    title, hours, count, score, bonus = rng.choice(RUSH_TEMPLATES)
    # Open at a random hour within each five-day slot.
    opens = start + timedelta(hours=rng.randint(0,120-hours))
    if not opens <= local < opens+timedelta(hours=hours):
        return []
    species = rng.choice(sorted(PALETTES))
    color = rng.choice(list(PALETTES[species])[:3]) if title=="收藏家急件" else None
    rule = "同色" if title=="婚礼花门" else color or "不限色"
    return [dict(id=f"rush-{slot}",title=title,hours=hours,count=count,min_score=score,
                 bonus=bonus,species_id=species,color=color,same_color=title=="婚礼花门",
                 requirement=f'{SPECIES[species]["name"]} ×{count} · {rule}',
                 opens=opens.isoformat(),deadline=(opens+timedelta(hours=hours)).isoformat())]


THEMES = [
    ("solo","一枝独秀",1,"单朵比品质"),
    ("rainbow","三色花市",3,"三种不同花色"),
    ("pure","一色庭院",3,"同色且至少两种花"),
    ("rare","稀色珍品",1,"自然概率不超过 5% 的花色"),
    ("breed","育种家杯",1,"亲手杂交的子代"),
    ("wild","草花日记",2,"两种不同的一年生花"),
    ("pair","双生花",2,"同品种、不同色"),
    ("mix","四季花篮",4,"四种不同的花"),
]


def shows(now):
    local = now.astimezone(CN)
    epoch = datetime(2026, 1, 1, tzinfo=CN)
    day = (local-epoch).days
    result = []
    # Independent calendars allow overlapping exhibitions.
    for tier, period, window in [("普通",14,3),("主题",10,4),("稀有",30,7)]:
        slot = day//period
        start = epoch+timedelta(days=slot*period)
        if local >= start+timedelta(days=window):
            continue
        if tier=="普通":
            index = 0
        elif tier=="主题":
            index = (1,2,4,5,6,7)[slot%6]
        else:
            index = 3
        theme, title, count, rule = THEMES[index]
        factor = {"普通":1,"主题":2,"稀有":4}[tier]
        result.append(dict(id=f"{tier}-{slot}-{theme}",theme=theme,title=title,
                           tier=tier,count=count,rule=rule,opens=start.isoformat(),
                           deadline=(start+timedelta(days=window)).isoformat(),
                           fee=5*count*factor,prizes=[12*count*factor,8*count*factor,5*count*factor],
                           thresholds=[88,83,76]))
    return result


def qualifies(theme, flowers):
    kinds = {f["species_id"] for f in flowers}
    colors = {f["color"] for f in flowers}
    f = flowers[0]
    return {
        "solo":True, "rainbow":len(colors)==3,
        "pure":len(colors)==1 and len(kinds)>=2,
        "rare":is_rare_color(f["species_id"],f["color"]),
        "breed":bool(f["bred"]),
        "wild":len(kinds)==2 and all(SPECIES[k]["growth_type"]=="annual" for k in kinds),
        "pair":len(kinds)==1 and len(colors)==2, "mix":len(kinds)==4,
    }[theme]
