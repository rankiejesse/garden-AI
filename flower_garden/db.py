import sqlite3
from .config import DB_PATH, STARTING_COINS
from .catalog import ITEMS

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK(id=1), coins REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inventory (item_id TEXT PRIMARY KEY, quantity REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pots (
 id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL, capacity_l REAL NOT NULL,
 soil_l REAL NOT NULL DEFAULT 0, durability REAL NOT NULL, footprint_cm2 REAL NOT NULL, occupied_by INTEGER
);
CREATE TABLE IF NOT EXISTS plants (
 id INTEGER PRIMARY KEY AUTOINCREMENT, species_id TEXT NOT NULL, pot_id INTEGER NOT NULL REFERENCES pots(id),
 planted_at TEXT NOT NULL, last_simulated_at TEXT NOT NULL, age_hours REAL NOT NULL DEFAULT 0,
 stage TEXT NOT NULL DEFAULT 'seed', health REAL NOT NULL DEFAULT 100, water REAL NOT NULL DEFAULT 55,
 nutrients REAL NOT NULL DEFAULT 60, stress_hours REAL NOT NULL DEFAULT 0,
 severe_stress_hours REAL NOT NULL DEFAULT 0, alive INTEGER NOT NULL DEFAULT 1,
 flower_count INTEGER NOT NULL DEFAULT 0, death_reason TEXT,
 last_propagated_at TEXT, propagation_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS flowers (
 id INTEGER PRIMARY KEY AUTOINCREMENT, plant_id INTEGER NOT NULL REFERENCES plants(id),
 species_id TEXT NOT NULL, harvested_at TEXT NOT NULL, score REAL NOT NULL,
 freshness REAL NOT NULL DEFAULT 100, status TEXT NOT NULL DEFAULT 'inventory', bouquet_id INTEGER
);
CREATE TABLE IF NOT EXISTS bouquets (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, score REAL NOT NULL,
 market_price REAL NOT NULL, actual_price REAL NOT NULL, status TEXT NOT NULL DEFAULT 'inventory'
);
CREATE TABLE IF NOT EXISTS bouquet_flowers (
 bouquet_id INTEGER NOT NULL REFERENCES bouquets(id), flower_id INTEGER NOT NULL REFERENCES flowers(id),
 PRIMARY KEY (bouquet_id, flower_id)
);
CREATE TABLE IF NOT EXISTS transactions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, kind TEXT NOT NULL,
 description TEXT NOT NULL, amount REAL NOT NULL, balance_after REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, plant_id INTEGER,
 event_type TEXT NOT NULL, detail TEXT NOT NULL
);
"""

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    from datetime import datetime, timezone
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Safe additive migrations for databases created by earlier V1 commits.
        plant_columns = {row['name'] for row in conn.execute('PRAGMA table_info(plants)').fetchall()}
        if 'last_propagated_at' not in plant_columns:
            conn.execute('ALTER TABLE plants ADD COLUMN last_propagated_at TEXT')
        if 'propagation_count' not in plant_columns:
            conn.execute('ALTER TABLE plants ADD COLUMN propagation_count INTEGER NOT NULL DEFAULT 0')
        bouquet_columns = {row['name'] for row in conn.execute('PRAGMA table_info(bouquets)').fetchall()}
        if 'recipe_id' not in bouquet_columns:
            conn.execute("ALTER TABLE bouquets ADD COLUMN recipe_id TEXT NOT NULL DEFAULT 'florist_mix'")
        if 'recipe_name' not in bouquet_columns:
            conn.execute("ALTER TABLE bouquets ADD COLUMN recipe_name TEXT NOT NULL DEFAULT '花园混合款'")
        if conn.execute("SELECT id FROM account WHERE id=1").fetchone() is None:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute("INSERT INTO account VALUES(1, ?, ?)", (STARTING_COINS, now))
            for item_id in ITEMS:
                conn.execute("INSERT OR IGNORE INTO inventory(item_id,quantity) VALUES(?,0)", (item_id,))
            conn.execute("UPDATE inventory SET quantity=4 WHERE item_id='soil_basic'")
            conn.execute("UPDATE inventory SET quantity=1 WHERE item_id='pot_small'")
            conn.execute("UPDATE inventory SET quantity=2 WHERE item_id='seed_marigold'")
            conn.execute("UPDATE inventory SET quantity=1 WHERE item_id='nutrient_balanced'")
