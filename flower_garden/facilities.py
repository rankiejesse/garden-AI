FLOWERHOUSE_TIERS = {
    "small": {"name":"小型花房","setup_fee":80.0,"rent_per_day":4.0,"extra_area_m2":3.0,"extra_load_kg":80.0},
    "medium": {"name":"中型花房","setup_fee":180.0,"rent_per_day":10.0,"extra_area_m2":8.0,"extra_load_kg":200.0},
    "greenhouse": {"name":"小型温室","setup_fee":350.0,"rent_per_day":22.0,"extra_area_m2":16.0,"extra_load_kg":400.0},
}
from datetime import datetime, timedelta, timezone
import json


GRACE_DAYS = 60
REMINDER_DAYS = (30, 50)


def real_clock():
    from .engine import WORLD_REAL_NOW
    return WORLD_REAL_NOW.get() or datetime.now(timezone.utc)


def debt_intervals(lease, debt, last_game, due):
    if lease["rent_intervals"]:
        return json.loads(lease["rent_intervals"])
    return [[due,debt.isoformat(),last_game.isoformat()]] if due > 0 else []


def oldest_after_payment(lease, paid, remaining):
    """Apply payments oldest-first, preserving the age of whatever is unpaid."""
    from .engine import parse_dt
    if remaining <= 0:
        return None,None
    end=parse_dt(lease["game_checkpoint"])
    start=parse_dt(lease["debt_at"] or lease["game_checkpoint"])
    intervals=debt_intervals(lease,start,end,lease["rent_due"]+lease["rent_fraction"])
    while intervals and paid >= intervals[0][0]:
        paid -= intervals.pop(0)[0]
    if not intervals:
        return start.isoformat(),None
    amount, first, last = intervals[0]
    first_time=parse_dt(first)
    oldest=first_time+(parse_dt(last)-first_time)*(paid/amount)
    intervals[0]=[amount-paid,oldest.isoformat(),last]
    return oldest.isoformat(),json.dumps(intervals,separators=(",",":"))


def settle(conn, game_now, real_now=None):
    """Accrue real-time rent up to the game-clock lease cutoff."""
    from .engine import parse_dt, WORLD_NOW, WORLD_REAL_AT

    lease = conn.execute("SELECT * FROM facility_lease WHERE id=1 AND active=1").fetchone()
    if not lease or "real_checkpoint" not in lease.keys():
        return None
    real_now = real_now or real_clock()
    rate = FLOWERHOUSE_TIERS[lease["tier"]]["rent_per_day"]
    last_game = parse_dt(lease["game_checkpoint"] or lease["last_accrued_at"])
    due = lease["rent_due"] + lease["rent_fraction"]
    if lease["real_checkpoint"]:
        last_real = parse_dt(lease["real_checkpoint"])
    else:
        # Older saves used the game clock. Convert the elapsed interval only;
        # accrued debt is preserved without conversion.
        clock = (conn.execute("SELECT speed FROM garden_clock WHERE id=1").fetchone()
                 if conn.execute("SELECT 1 FROM sqlite_master WHERE name='garden_clock'").fetchone() else None)
        speed = 5 if WORLD_NOW.get() is not None else (clock["speed"] if clock else 1)
        last_real = real_now - max(timedelta(), game_now-last_game) / max(1,speed)
    game_elapsed = max(timedelta(), game_now-last_game)
    real_elapsed = max(timedelta(), real_now-last_real)
    debt = parse_dt(lease["debt_at"]) if lease["debt_at"] else (
        last_game - timedelta(days=due/rate) if due > 0 else last_game
    )
    cutoff = debt + timedelta(days=GRACE_DAYS)
    expired = due + real_elapsed.total_seconds()/86400*rate > 0 and game_now >= cutoff
    if expired and game_elapsed:
        real_at=WORLD_REAL_AT.get()
        if real_at:
            real_elapsed=max(timedelta(),min(real_elapsed,real_at(cutoff)-last_real))
        else:
            real_elapsed *= min(1,max(0,(cutoff-last_game)/game_elapsed))
    growth = real_elapsed.total_seconds()/86400*rate
    total = due + growth
    cents = round(total,2)
    intervals = debt_intervals(lease,debt,last_game,due)
    if growth>0:
        end=min(game_now,cutoff) if expired else game_now
        if intervals:
            prior_amount, first, last = intervals[-1]
            prior_span = (parse_dt(last)-parse_dt(first)).total_seconds()
            new_span = (end-last_game).total_seconds()
            merge = parse_dt(last)==last_game and abs(prior_span*growth-new_span*prior_amount) < .01
        else:
            merge = False
        if merge:
            intervals[-1]=[prior_amount+growth,first,end.isoformat()]
        else:
            intervals.append([growth,last_game.isoformat(),end.isoformat()])
    conn.execute("""UPDATE facility_lease SET active=?, rent_due=?, rent_fraction=?,
        real_checkpoint=?, game_checkpoint=?, last_accrued_at=?, debt_at=?, ended_at=?,rent_intervals=? WHERE id=1""",
        (int(not expired),cents,total-cents,real_now.isoformat(),game_now.isoformat(),game_now.isoformat(),
         intervals[0][1] if intervals else None,cutoff.isoformat() if expired else None,
         json.dumps(intervals,separators=(",",":"))))
    return cents-round(due,2)
