"""Persistent badge definitions and progress from existing garden history."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import breeding, discovery, fungi


@dataclass(frozen=True)
class Achievement:
    group: str
    title: str
    condition: str
    tier: str
    goal: int
    world_only: bool = False
    hidden: bool = False


FOUNDER_LIMIT = 20


ACHIEVEMENTS = {
    "cottage": Achievement("经营", "白手起家", "买下永久花园小屋", "silver", 1),
    "coins_1k": Achievement("经营", "小有积蓄", "持有 1,000 花币", "bronze", 1000),
    "coins_10k": Achievement("经营", "花园富豪", "持有 10,000 花币", "gold", 10000),
    "coins_100k": Achievement("经营", "花币大亨", "持有 100,000 花币", "rainbow", 100000),
    "sales_100": Achievement("经营", "花市常客", "累计出售 100 朵花", "silver", 100),
    "sales_1000": Achievement("经营", "鲜花供应商", "累计出售 1,000 朵花", "gold", 1000),
    "comeback": Achievement("经营", "东山再起", "余额低于 3 花币后重新攒到 1,000", "gold", 1),
    "fungus_harvest": Achievement("种植", "初见菇伞", "首次成功采收一批观赏菌菇", "bronze", 1),
    "fungus_specimen": Achievement("纪念与隐藏", "留住菇光", "首次制作观赏菌菇标本", "silver", 1),
    "bloom_first": Achievement("种植", "初见花开", "第一次成功开花", "bronze", 1),
    "bloom_100": Achievement("种植", "绿手指", "累计养开 100 株植物", "gold", 100),
    "simultaneous": Achievement("种植", "百花齐放", "同时拥有 100 朵盛开的花", "gold", 100),
    "revive_first": Achievement("种植", "起死回生", "将健康度低于 10% 的植物救回满健康", "silver", 1),
    "plant_years": Achievement("种植", "岁岁常青", "同一株植物存活 3 个花历年", "rainbow", 1),
    "revive_10": Achievement("种植", "妙手回春", "成功救活 10 株濒死植物", "gold", 10),
    "drip": Achievement("技术", "滴水不漏", "首次建成滴灌系统", "bronze", 1),
    "honey_first": Achievement("技术", "养蜂人", "首次成功收获蜂蜜", "bronze", 1),
    "honey_100": Achievement("技术", "蜜蜂大户", "累计收获 100 份蜂蜜", "gold", 100),
    "hybrid": Achievement("技术", "生命奇迹", "首次采收杂交种子", "silver", 1),
    "first_cultivar": Achievement("技术", "首育园丁", "首次在全服登记册确认一个新品种", "gold", 1, True),
    "clone": Achievement("技术", "克隆大师", "累计成功繁殖 100 株植物", "gold", 100),
    "water_100": Achievement("社交", "好邻居", "为好友浇水 100 次", "silver", 100, True),
    "feed_100": Achievement("社交", "蜂群保姆", "帮好友喂蜂 30 次", "gold", 30, True),
    "gift_100": Achievement("社交", "手有余香", "累计赠送 100 朵花", "gold", 100, True),
    "visits_100": Achievement("社交", "门庭若市", "累计接待 100 次来访", "silver", 100, True),
    "friends_20": Achievement("社交", "阳台外交官", "拥有 5 位好友", "gold", 5, True),
    "received_100": Achievement("社交", "人见人爱", "累计收到 100 朵赠花", "gold", 100, True),
    "steal_first": Achievement("江湖", "初犯", "第一次偷花", "bronze", 1, True),
    "steal_10": Achievement("江湖", "惯犯", "累计偷花 10 朵", "silver", 10, True),
    "steal_100": Achievement("江湖", "臭名昭著", "累计偷花 100 朵", "gold", 100, True),
    "steal_1000": Achievement("江湖", "江洋花盗", "累计偷花 500 朵", "rainbow", 500, True),
    "robbed_100": Achievement("江湖", "冤种园丁", "累计被偷 100 朵花", "gold", 100, True),
    "betrayal": Achievement("江湖", "恩将仇报", "给同一位好友浇水后又偷他的花", "silver", 1, True),
    "revenge": Achievement("江湖", "礼尚往来", "偷走当天偷过自己花的玩家的花", "silver", 1, True),
    "kindness": Achievement("江湖", "以德报怨", "给当天偷过自己花的玩家浇水", "gold", 1, True),
    "founder": Achievement("纪念与隐藏", "开服元老", f"前 {FOUNDER_LIMIT} 位注册的联机玩家", "rainbow", 1, True),
    "login_365": Achievement("纪念与隐藏", "花园常青树", "累计进入这个阳台 365 个现实日", "rainbow", 365),
    "four_seasons": Achievement("纪念与隐藏", "四季守望者", "经历完整的花历四季", "gold", 1),
    "dead_100": Achievement("纪念与隐藏", "植物杀手", "累计养死 100 株植物", "gold", 100, hidden=True),
    "bankrupt": Achievement("纪念与隐藏", "一贫如洗", "花币余额归零", "silver", 1, hidden=True),
    "frugal": Achievement("纪念与隐藏", "一毛不拔", "连续 30 个花历日没有消费", "silver", 30, hidden=True),
    "wishes": Achievement("纪念与隐藏", "蜜蜂许愿家", "累计完成 50 次蜜蜂许愿", "rainbow", 50, hidden=True),
}

TIERS = {"bronze": "铜", "silver": "银", "gold": "金", "rainbow": "彩色"}
SYMBOLS = {"经营": "◆", "种植": "✿", "技术": "✚", "社交": "❧", "江湖": "✦", "纪念与隐藏": "★"}


def badge_key(scope, key):
    return f"{scope}:{key}"


def badge_info(key):
    if key in discovery.BADGES:
        return {**discovery.badge_info(key), "group": "图鉴", "tier": "gold", "scope": "world",
                "condition": f'收满{discovery.BADGES[key][0]}图鉴'}
    if key.startswith("solo:collection:"):
        collection = key.removeprefix("solo:collection:")
        info = badge_info(collection) if collection in discovery.BADGES else None
        return {**info, "id": key, "scope": "solo"} if info else None
    scope, _, name = key.partition(":")
    if scope not in {"world", "solo"} or name not in ACHIEVEMENTS:
        return None
    item = ACHIEVEMENTS[name]
    return {"id": key, "title": item.title, "condition": item.condition, "group": item.group,
            "scope": scope, "tier": item.tier, "symbol": SYMBOLS[item.group]}


def cards(slots, world_book, solo_book, world_progress, solo_progress):
    result = []
    for scope, book, progress in (("world", world_book, world_progress), ("solo", solo_book, solo_progress)):
        for name in discovery.BADGES:
            key = name if scope == "world" else f"solo:collection:{name}"
            result.append({**badge_info(key), "earned": key in slots, "slot": slots.get(key),
                           "unlocked": book[name]["unlocked"], "total": book[name]["total"]})
        for name, item in ACHIEVEMENTS.items():
            if item.world_only and scope == "solo":
                continue
            key = badge_key(scope, name)
            if item.hidden and key not in slots:
                result.append({"scope": scope, "group": item.group, "hidden": True, "slot": None})
                continue
            unlocked = min(item.goal, int(progress.get(name, 0)))
            if name == "founder" and key in slots:
                unlocked = item.goal
            result.append({**badge_info(key), "earned": key in slots, "slot": slots.get(key),
                           "unlocked": unlocked, "total": item.goal})
    return result


def anniversary(date, years):
    try:
        return date.replace(year=date.year + years)
    except ValueError:
        return date.replace(year=date.year + years, day=28)


def garden_progress(db, now):
    account = db.execute("SELECT coins,created_at FROM account").fetchone()
    coins, start = account["coins"], datetime.fromisoformat(account["created_at"])
    peak, trough = db.execute("SELECT max(balance_after),min(balance_after) FROM transactions").fetchone()
    highest = max(coins, peak if peak is not None else coins)
    spending = [start, *(datetime.fromisoformat(row[0]) for row in db.execute(
        "SELECT created_at FROM transactions WHERE amount<0 ORDER BY id"
    )), now]
    frugal = max((end - begin) // timedelta(days=1) for begin, end in zip(spending, spending[1:]))
    sales = db.execute(
        """SELECT count(*) FROM flowers f WHERE f.status='delivered' OR EXISTS (
           SELECT 1 FROM bouquet_flowers bf JOIN bouquets b ON b.id=bf.bouquet_id
           WHERE bf.flower_id=f.id AND b.status='sold')"""
    ).fetchone()[0]
    comeback = db.execute(
        """SELECT EXISTS(SELECT 1 FROM transactions WHERE balance_after<3 AND
           (?>=1000 OR id<(SELECT max(id) FROM transactions WHERE balance_after>=1000)))""", (coins,)
    ).fetchone()[0]
    blooms = db.execute("SELECT count(*) FROM flower_discoveries").fetchone()[0]
    flowering, propagations, deaths = db.execute(
        """SELECT coalesce(sum(CASE WHEN alive=1 AND uprooted=0 AND stage='flowering' THEN flower_count END),0),
           coalesce(sum(propagation_count),0), count(death_reason) FROM plants"""
    ).fetchone()
    old_plants = any(
        datetime.fromisoformat(last_tick) >= anniversary(datetime.fromisoformat(planted), 3)
        for planted, last_tick in db.execute("SELECT planted_at,last_simulated_at FROM plants WHERE alive=1 AND uprooted=0")
    )
    revivals = db.execute("SELECT count(*) FROM plant_recoveries WHERE recovered=1").fetchone()[0]
    honey = db.execute("SELECT coalesce(sum(produced_total),0) FROM bee_honey_stock").fetchone()[0]
    fungus_harvests = fungus_specimens = 0
    if fungi.available(db):
        fungus_harvests = db.execute("SELECT count(*) FROM fungus_harvests").fetchone()[0]
        fungus_specimens = db.execute("SELECT count(*) FROM fungus_specimens").fetchone()[0]
    return {
        "fungus_harvest": fungus_harvests, "fungus_specimen": fungus_specimens,
        "cottage": db.execute("SELECT coalesce(max(cottage),0) FROM warehouse").fetchone()[0],
        "coins_1k": highest, "coins_10k": highest, "coins_100k": highest,
        "sales_100": sales, "sales_1000": sales, "comeback": comeback,
        "bloom_first": blooms, "bloom_100": blooms, "simultaneous": flowering, "plant_years": int(old_plants),
        "revive_first": revivals, "revive_10": revivals,
        "drip": db.execute("SELECT count(*) FROM pot_drips").fetchone()[0],
        "honey_first": honey, "honey_100": honey,
        "hybrid": breeding.successful_breedings(db),
        "clone": propagations, "four_seasons": int(now >= anniversary(start, 1)),
        "dead_100": deaths, "bankrupt": int(coins == 0 or trough == 0),
        "frugal": max(0, frugal),
        "wishes": db.execute("SELECT count(*) FROM bee_wishes").fetchone()[0],
    }


def founder_progress(db, pid):
    # Internal IDs are allocated in registration order and include both account types.
    return db.execute(
        "SELECT EXISTS(SELECT 1 FROM (SELECT id FROM players WHERE account_state='active' ORDER BY id LIMIT ?) WHERE id=?)",
        (FOUNDER_LIMIT, pid),
    ).fetchone()[0]


def social_progress(db, pid):
    actions = {}
    for direction in ("actor", "target"):
        actions[direction] = dict(db.execute(
            f"SELECT kind,count(*) FROM social_log WHERE {direction}=? GROUP BY kind", (pid,)
        ))
    sent, incoming = actions["actor"], actions["target"]

    def chain(first, second, *, reciprocal, same_day):
        pair = "a.actor=b.target AND a.target=b.actor" if reciprocal else "a.actor=b.actor AND a.target=b.target"
        day = "AND a.day=b.day" if same_day else ""
        return db.execute(
            f"""SELECT EXISTS(SELECT 1 FROM social_log b WHERE b.actor=? AND b.kind=?
                AND EXISTS(SELECT 1 FROM social_log a WHERE {pair} AND a.kind=? AND a.id<b.id {day}))""",
            (pid, second, first),
        ).fetchone()[0]

    stolen = sent.get("steal", 0)
    return {
        "water_100": sent.get("water", 0), "feed_100": sent.get("feed", 0), "gift_100": sent.get("gift", 0),
        "visits_100": incoming.get("visit", 0), "received_100": incoming.get("gift", 0),
        "friends_20": db.execute(
            "SELECT count(*) FROM friendships WHERE accepted=1 AND (a=? OR b=?)", (pid, pid)
        ).fetchone()[0],
        "steal_first": stolen, "steal_10": stolen, "steal_100": stolen, "steal_1000": stolen,
        "robbed_100": incoming.get("steal", 0), "founder": founder_progress(db, pid),
        "betrayal": chain("water", "steal", reciprocal=False, same_day=False),
        "revenge": chain("steal", "steal", reciprocal=True, same_day=True),
        "kindness": chain("steal", "water", reciprocal=True, same_day=True),
    }
