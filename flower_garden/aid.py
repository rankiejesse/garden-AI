"""Once-per-game-date emergency gardener aid, stored per save."""
from datetime import date, timedelta, timezone
from contextlib import contextmanager
from contextvars import ContextVar
import random

CN = timezone(timedelta(hours=8))
DAYS = (5, 10, 15, 20, 25, 30)
THRESHOLD = 10.0
CHANCE = 0.50
AMOUNT = 1.0

ACCOUNT_SCHEMA = """CREATE TABLE IF NOT EXISTS account_aid_draws (
 player_id INTEGER NOT NULL REFERENCES players(id), draw_date TEXT NOT NULL,
 PRIMARY KEY(player_id,draw_date)
);
CREATE TABLE IF NOT EXISTS world_aid_policy (
 id INTEGER PRIMARY KEY CHECK(id=1), real_at TEXT NOT NULL, game_at TEXT NOT NULL
);"""
_ACCOUNT = ContextVar("gardener_aid_account",default=None)


@contextmanager
def using_account(conn,player_id):
    token=_ACCOUNT.set((conn,player_id) if player_id else None)
    try:
        yield
    finally:
        _ACCOUNT.reset(token)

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
CREATE TABLE IF NOT EXISTS gardener_aid_policy (
    id INTEGER PRIMARY KEY CHECK(id=1),
    effective_date TEXT NOT NULL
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


def mark_upgrade(conn, when):
    conn.execute("""INSERT OR IGNORE INTO gardener_aid_policy
        SELECT 1,? FROM gardener_aid_clock WHERE id=1""",(local_date(when).isoformat(),))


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
    conn.execute("INSERT OR IGNORE INTO gardener_aid_policy VALUES(1,?)",(max(today.isoformat(),saved),))
    effective = conn.execute("SELECT effective_date FROM gardener_aid_policy WHERE id=1").fetchone()[0]
    last = date.fromisoformat(max(saved,effective))
    current = round(float(conn.execute("SELECT coins FROM account WHERE id=1").fetchone()[0]), 2)
    results = []
    account=_ACCOUNT.get()
    # Never roll for an earlier date if a clock has moved backwards.
    if today >= last:
        day = last
        while day <= today:
            key = day.isoformat()
            if day.day in DAYS and current < THRESHOLD:
                existing = conn.execute("SELECT 1 FROM gardener_aid_draws WHERE draw_date=?", (key,)).fetchone()
                account_available=not account or account[0].execute(
                    "INSERT OR IGNORE INTO account_aid_draws VALUES(?,?)",(account[1],key)).rowcount
                if not existing and account_available:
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
    account_used=bool(account and account[0].execute("SELECT 1 FROM account_aid_draws WHERE player_id=? AND draw_date=?",
                                                    (account[1],today.isoformat())).fetchone())
    return {
        "date": today.isoformat(), "balance": current, "threshold": THRESHOLD,
        "chance": CHANCE, "amount": AMOUNT, "days": list(DAYS),
        "eligible_today": today.day in DAYS and current < THRESHOLD and record is None and not account_used and today >= last,
        "today_result": None if record is None else {"won": bool(record["won"]), "amount": record["amount"]},
        "draws": results, "received": sum(r["amount"] for r in results),
        "next_date": _next_date(today).isoformat(),
    }
