"""Treatment bottles with independent expiry and remaining applications."""
from datetime import timedelta, datetime

from .catalog import ITEMS

USES = 3
SHELF_DAYS = 90
OPEN_DAYS = 14


def sync(c, now):
    c.execute("""CREATE TABLE IF NOT EXISTS medicine_bottles (
        id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, expires TEXT NOT NULL,
        opened TEXT, uses_left INTEGER NOT NULL, status TEXT NOT NULL)""")
    for item_id, item in ITEMS.items():
        if item.get("kind") != "treatment":
            continue
        row=c.execute("SELECT quantity FROM inventory WHERE item_id=?",(item_id,)).fetchone()
        stock=int(row[0]) if row else 0
        tracked=c.execute("SELECT COUNT(*) FROM medicine_bottles WHERE item_id=? AND status='sealed'",(item_id,)).fetchone()[0]
        # Legacy bottles receive their shelf life on first inspection.
        for _ in range(max(0,stock-tracked)):
            c.execute("INSERT INTO medicine_bottles(item_id,expires,uses_left,status) VALUES(?,?,?,'sealed')",
                      (item_id,(now+timedelta(days=SHELF_DAYS)).isoformat(),USES))
    for b in c.execute("SELECT * FROM medicine_bottles WHERE status IN ('sealed','open') AND expires<=?",
                       (now.isoformat(),)).fetchall():
        if b["status"]=="sealed":
            c.execute("UPDATE inventory SET quantity=MAX(0,quantity-1) WHERE item_id=?",(b["item_id"],))
        c.execute("UPDATE medicine_bottles SET status='expired',uses_left=0 WHERE id=?",(b["id"],))


def consume(c, item_id, now):
    sync(c,now)
    b=c.execute("""SELECT * FROM medicine_bottles WHERE item_id=? AND status IN ('sealed','open')
        AND uses_left>0 ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END,expires,id LIMIT 1""",
        (item_id,)).fetchone()
    if not b:
        return None
    expiry=datetime.fromisoformat(b["expires"])
    if b["status"]=="sealed":
        expiry=min(expiry,now+timedelta(days=OPEN_DAYS))
        c.execute("UPDATE inventory SET quantity=quantity-1 WHERE item_id=?",(item_id,))
    remaining=b["uses_left"]-1
    c.execute("""UPDATE medicine_bottles SET opened=COALESCE(opened,?),expires=?,uses_left=?,status=?
        WHERE id=?""",(now.isoformat(),expiry.isoformat(),remaining,"open" if remaining else "empty",b["id"]))
    return dict(bottle_id=b["id"],uses_left=remaining,expires=expiry.isoformat())
