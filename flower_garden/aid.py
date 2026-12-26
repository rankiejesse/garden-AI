"""Once-per-game-date emergency gardener aid, stored per save."""
from datetime import date, timedelta, timezone
import random

CN = timezone(timedelta(hours=8))
DAYS = (5, 15, 25)
THRESHOLD = 3.0
CHANCE = 0.40
AMOUNT = 1.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS gardener_aid_clock (
    id INTEGER PRIMARY KEY CHECK(id=1),
    last_checked_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gardener_aid_draws (
    draw_date TEXT PRIMARY KEY,
    balance_before REAL NOT NULL,
    won INTEGER NOT NULL CHECK(won IN (0,1)),
    amount REAL NOT NULL CHECK(amount IN (0,1))
);
"""


def local_date(now):
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(CN).date()


def _next_date(day):
    candidate = day + timedelta(days=1)
    while candidate.day not in DAYS:
        candidate += timedelta(days=1)
    return candidate


def settle(conn, now):
    """Check missed game dates and today's eligible draw in an atomic transaction.

    Ledger calls this before changing the balance, so missed dates are evaluated
    using the balance that existed during that interval. Old saves start today,
    never receive retroactive awards from before the feature was installed.
    Today's non-eligible check does not use up a draw.
    """
    today = local_date(now)
    # First write acquires the SQLite write lock before balance/record reads.
    conn.execute("INSERT OR IGNORE INTO gardener_aid_clock VALUES(1,?)",
                 (today.isoformat(),))
    saved = conn.execute("SELECT last_checked_date FROM gardener_aid_clock WHERE id=1").fetchone()[0]
    last = date.fromisoformat(saved)
    current = round(float(conn.execute("SELECT coins FROM account WHERE id=1").fetchone()[0]), 2)
    results = []
    # Never roll for an earlier date if a clock has moved backwards.
    if today >= last:
        day = last
        while day <= today:
            key = day.isoformat()
            if day.day in DAYS and current < THRESHOLD:
                existing = conn.execute("SELECT 1 FROM gardener_aid_draws WHERE draw_date=?", (key,)).fetchone()
                if not existing:
                    won = random.random() < CHANCE
                    granted = AMOUNT if won else 0.0
                    conn.execute("INSERT INTO gardener_aid_draws VALUES(?,?,?,?)",
                                 (key, current, int(won), granted))
                    results.append({"date": key, "won": won, "amount": granted})
                    if won:
                        current = round(current + granted, 2)
                        conn.execute("UPDATE account SET coins=? WHERE id=1", (current,))
                        conn.execute("""INSERT INTO transactions(created_at,kind,description,amount,balance_after)
                            VALUES(?,?,?,?,?)""",
                            (now.isoformat(), "aid", f"园丁低保（{key}）", granted, current))
            day = _next_date(day)
        conn.execute("UPDATE gardener_aid_clock SET last_checked_date=? WHERE id=1",
                     (today.isoformat(),))
    record = conn.execute("SELECT * FROM gardener_aid_draws WHERE draw_date=?", (today.isoformat(),)).fetchone()
    return {
        "date": today.isoformat(), "balance": current, "threshold": THRESHOLD,
        "chance": CHANCE, "amount": AMOUNT, "days": list(DAYS),
        "eligible_today": today.day in DAYS and current < THRESHOLD and record is None and today >= last,
        "today_result": None if record is None else {"won": bool(record["won"]), "amount": record["amount"]},
        "draws": results, "received": sum(r["amount"] for r in results),
        "next_date": _next_date(today).isoformat(),
    }
