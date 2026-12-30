"""Monthly benefits on the same UTC+8 flower calendar as the garden."""
from datetime import timedelta, timezone

CN = timezone(timedelta(hours=8))
START, END = 18, 21
SHOP_FACTOR, PACKAGING_FACTOR, SHOW_FACTOR = .95, .5, .7
CAPTURE_CHANCE, WISH_BONUS, FUNGUS_HOURS = .50, 4, 12


def active(now):
    return START <= now.astimezone(CN).day < END


def price(amount, factor, now):
    return round(amount * (factor if active(now) else 1), 2)


def status(now):
    local = now.astimezone(CN)
    start = local.replace(day=START, hour=0, minute=0, second=0, microsecond=0)
    if local.day >= END:
        start = (start.replace(day=28)+timedelta(days=4)).replace(day=START)
    end = start+timedelta(days=END-START)
    running = active(now)
    return {"active":running,"start_at":start.isoformat(),"end_at":end.isoformat(),
            "remaining_hours":round(max(0,((end if running else start)-local).total_seconds()/3600),2),
            "shop_factor":SHOP_FACTOR,"packaging_factor":PACKAGING_FACTOR,"show_factor":SHOW_FACTOR,
            "capture_chance":CAPTURE_CHANCE,"wish_bonus_points":WISH_BONUS,"fungus_extra_hours":FUNGUS_HOURS}
