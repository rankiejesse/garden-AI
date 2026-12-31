import sqlite3
from contextvars import ContextVar
from contextlib import contextmanager
from .config import DB_PATH, STARTING_COINS
from .catalog import ITEMS

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK(id=1), coins REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inventory (item_id TEXT PRIMARY KEY, quantity REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sketch_albums (id INTEGER PRIMARY KEY CHECK(id BETWEEN 2 AND 3));
CREATE TABLE IF NOT EXISTS watering_can_state (id INTEGER PRIMARY KEY CHECK(id=1), durability INTEGER NOT NULL CHECK(durability BETWEEN 0 AND 100));
CREATE TABLE IF NOT EXISTS pollination_brushes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, durability INTEGER NOT NULL CHECK(durability>0)
);
CREATE TABLE IF NOT EXISTS slow_feed (
 id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES soil_batches(id),
 started TEXT NOT NULL, ends TEXT NOT NULL, released REAL NOT NULL DEFAULT 0,
 nitrogen REAL NOT NULL, phosphorus REAL NOT NULL, potassium REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sticky_traps (
 pot_id INTEGER PRIMARY KEY REFERENCES pots(id), expires TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opened_supplies (item_id TEXT PRIMARY KEY, remaining INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS garden_labels (
 target TEXT NOT NULL, target_id INTEGER NOT NULL, label TEXT NOT NULL, PRIMARY KEY(target,target_id)
);
CREATE TABLE IF NOT EXISTS drip_pulses (
 pot_id INTEGER PRIMARY KEY REFERENCES pots(id), instant TEXT NOT NULL, amount_ml REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pot_equipment (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 pot_id INTEGER NOT NULL REFERENCES pots(id),
 item_id TEXT NOT NULL,
 durability REAL NOT NULL DEFAULT 100,
 installed_at TEXT NOT NULL,
 UNIQUE(pot_id,item_id)
);
CREATE TABLE IF NOT EXISTS plant_equipment (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 plant_id INTEGER NOT NULL REFERENCES plants(id),
 item_id TEXT NOT NULL,
 durability REAL NOT NULL DEFAULT 100,
 installed_at TEXT NOT NULL,
 UNIQUE(plant_id,item_id)
);
CREATE TABLE IF NOT EXISTS seedling_trays (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 cell_count INTEGER NOT NULL DEFAULT 72,
 substrate_l REAL NOT NULL DEFAULT 0,
 dome_installed INTEGER NOT NULL DEFAULT 0,
 labels_remaining INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seedlings (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 tray_id INTEGER NOT NULL REFERENCES seedling_trays(id),
 cell_index INTEGER NOT NULL,
 species_id TEXT NOT NULL,
 sown_at TEXT NOT NULL,
 last_simulated_at TEXT NOT NULL,
 age_hours REAL NOT NULL DEFAULT 0,
 stage TEXT NOT NULL DEFAULT 'germinating',
 health REAL NOT NULL DEFAULT 100,
 moisture REAL NOT NULL DEFAULT 65,
 vigor REAL NOT NULL DEFAULT 60,
 hardening_sessions INTEGER NOT NULL DEFAULT 0,
 hardening_hours REAL NOT NULL DEFAULT 0,
 last_hardening_date TEXT,
 label TEXT,
 status TEXT NOT NULL DEFAULT 'active',
 transplanted_plant_id INTEGER REFERENCES plants(id),
 UNIQUE(tray_id,cell_index)
);
CREATE INDEX IF NOT EXISTS idx_seedlings_tray_status ON seedlings(tray_id,status);
CREATE TABLE IF NOT EXISTS seedling_history (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 tray_id INTEGER NOT NULL,
 cell_index INTEGER NOT NULL,
 species_id TEXT NOT NULL,
 sown_at TEXT NOT NULL,
 completed_at TEXT NOT NULL,
 final_stage TEXT NOT NULL,
 final_health REAL NOT NULL,
 final_vigor REAL NOT NULL,
 outcome TEXT NOT NULL,
 label TEXT
);
CREATE TABLE IF NOT EXISTS pots (
 id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL, capacity_l REAL NOT NULL,
 soil_l REAL NOT NULL DEFAULT 0, durability REAL NOT NULL, footprint_cm2 REAL NOT NULL,
 occupied_by INTEGER, soil_batch_id INTEGER, x_cm REAL NOT NULL DEFAULT 0,
 y_cm REAL NOT NULL DEFAULT 0, height_cm REAL NOT NULL DEFAULT 20,
 weight_kg REAL NOT NULL DEFAULT 0, stored INTEGER NOT NULL DEFAULT 0 CHECK(stored IN (0,1))
);
CREATE TABLE IF NOT EXISTS plants (
 id INTEGER PRIMARY KEY AUTOINCREMENT, species_id TEXT NOT NULL, pot_id INTEGER NOT NULL REFERENCES pots(id),
 planted_at TEXT NOT NULL, last_simulated_at TEXT NOT NULL, age_hours REAL NOT NULL DEFAULT 0,
 seeded_at TEXT, seedling_age_hours REAL NOT NULL DEFAULT 0,
 stage TEXT NOT NULL DEFAULT 'seed', health REAL NOT NULL DEFAULT 100, water REAL NOT NULL DEFAULT 55,
 nutrients REAL NOT NULL DEFAULT 60, stress_hours REAL NOT NULL DEFAULT 0,
 severe_stress_hours REAL NOT NULL DEFAULT 0, alive INTEGER NOT NULL DEFAULT 1,
 flower_count INTEGER NOT NULL DEFAULT 0, death_reason TEXT,
 last_propagated_at TEXT, propagation_count INTEGER NOT NULL DEFAULT 0, is_isolated INTEGER NOT NULL DEFAULT 0,
 root_health REAL NOT NULL DEFAULT 100, height_cm REAL NOT NULL DEFAULT 0,
 canopy_cm REAL NOT NULL DEFAULT 0, branch_count INTEGER NOT NULL DEFAULT 1,
 leaf_count INTEGER NOT NULL DEFAULT 2, root_volume_l REAL NOT NULL DEFAULT 0.1,
 recovery_progress REAL NOT NULL DEFAULT 0, resilience REAL NOT NULL DEFAULT 100, leaf_damage REAL NOT NULL DEFAULT 0,
 season_state TEXT NOT NULL DEFAULT 'active', dormancy_hours REAL NOT NULL DEFAULT 0,
 winter_damage REAL NOT NULL DEFAULT 0, last_season_year INTEGER NOT NULL DEFAULT 0,
 bloom_boost_hours REAL NOT NULL DEFAULT 0, bloom_bonus_hours REAL NOT NULL DEFAULT 0,
 uprooted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plant_issues (
 id INTEGER PRIMARY KEY AUTOINCREMENT, plant_id INTEGER NOT NULL REFERENCES plants(id),
 issue_id TEXT NOT NULL, issue_type TEXT NOT NULL, severity REAL NOT NULL DEFAULT 18,
 status TEXT NOT NULL DEFAULT 'active', onset_day INTEGER NOT NULL,
 last_progress_day INTEGER NOT NULL, treated_at TEXT, resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_plant_issues_active ON plant_issues(plant_id,status);
CREATE TABLE IF NOT EXISTS plant_preventions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, plant_id INTEGER NOT NULL REFERENCES plants(id),
 issue_id TEXT NOT NULL, strength REAL NOT NULL, applied_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plant_preventions_active ON plant_preventions(plant_id,issue_id,expires_at);
CREATE TABLE IF NOT EXISTS plant_debris (
 id INTEGER PRIMARY KEY AUTOINCREMENT, source_plant_id INTEGER NOT NULL REFERENCES plants(id),
 issue_id TEXT NOT NULL, severity REAL NOT NULL, created_at TEXT NOT NULL, cleaned_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_plant_debris_active ON plant_debris(issue_id,cleaned_at);
CREATE TABLE IF NOT EXISTS pollinated_flowers (
 id INTEGER PRIMARY KEY, species_id TEXT NOT NULL,
 mother_id INTEGER NOT NULL REFERENCES plants(id), father_id INTEGER NOT NULL REFERENCES plants(id),
 pollinated_at TEXT NOT NULL, ready_at TEXT NOT NULL, parent_traits TEXT NOT NULL,
 seed_count INTEGER NOT NULL, failed INTEGER NOT NULL DEFAULT 0, harvested_at TEXT
);
CREATE INDEX IF NOT EXISTS pollinated_flowers_mother ON pollinated_flowers(mother_id, ready_at);
CREATE TABLE IF NOT EXISTS hybrid_seeds (
 id INTEGER PRIMARY KEY, pollination_id INTEGER REFERENCES pollinated_flowers(id),
 traits TEXT NOT NULL, plant_id INTEGER UNIQUE REFERENCES plants(id),
 origin TEXT, cultivar_id INTEGER, listing_id INTEGER, transferred INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plant_registry (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id), cultivar_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cultivars (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id), name TEXT NOT NULL,
 color TEXT NOT NULL, form TEXT NOT NULL, scent TEXT NOT NULL,
 resistance INTEGER NOT NULL, parent_a INTEGER, parent_b INTEGER
);
CREATE TABLE IF NOT EXISTS growth_views (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id), data TEXT NOT NULL, viewed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fair_results (
 event TEXT PRIMARY KEY, title TEXT NOT NULL, grade TEXT NOT NULL, score REAL NOT NULL,
 prize INTEGER NOT NULL, entered TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fair_entries (
 flower_id INTEGER PRIMARY KEY REFERENCES flowers(id), event TEXT REFERENCES fair_results(event)
);
CREATE TABLE IF NOT EXISTS fulfilled_orders (
 order_id TEXT PRIMARY KEY, flower_id INTEGER UNIQUE REFERENCES flowers(id),
 reward REAL NOT NULL, fulfilled_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS flowers (
 id INTEGER PRIMARY KEY AUTOINCREMENT, plant_id INTEGER NOT NULL REFERENCES plants(id),
 species_id TEXT NOT NULL, harvested_at TEXT NOT NULL, score REAL NOT NULL,
 freshness REAL NOT NULL DEFAULT 100, status TEXT NOT NULL DEFAULT 'inventory', bouquet_id INTEGER,
 breeding_multiplier REAL
);
CREATE TABLE IF NOT EXISTS received_flower_origins (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id),
 source_garden TEXT NOT NULL, source_flower_id INTEGER NOT NULL, transfer_kind TEXT NOT NULL,
 sender_garden TEXT NOT NULL, received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS received_honey (
 honey_type TEXT PRIMARY KEY, quantity INTEGER NOT NULL CHECK(quantity>=0)
);
CREATE TABLE IF NOT EXISTS dried_flowers (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 flower_id INTEGER NOT NULL UNIQUE REFERENCES flowers(id),
 preserved_at TEXT NOT NULL,
 dedication TEXT NOT NULL,
 image_url TEXT
);
CREATE INDEX IF NOT EXISTS idx_dried_flowers_preserved ON dried_flowers(preserved_at);
CREATE TABLE IF NOT EXISTS bouquets (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, score REAL NOT NULL,
 market_price REAL NOT NULL, actual_price REAL NOT NULL, status TEXT NOT NULL DEFAULT 'inventory',
 recipe_id TEXT NOT NULL DEFAULT 'florist_mix', recipe_name TEXT NOT NULL DEFAULT '花园混合款'
);
CREATE TABLE IF NOT EXISTS bouquet_flowers (
 bouquet_id INTEGER NOT NULL REFERENCES bouquets(id), flower_id INTEGER NOT NULL REFERENCES flowers(id),
 PRIMARY KEY (bouquet_id, flower_id)
);
CREATE TABLE IF NOT EXISTS local_market_sales (item TEXT NOT NULL, quantity INTEGER NOT NULL, sold_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS local_market_window ON local_market_sales(item,sold_at);
CREATE TABLE IF NOT EXISTS transactions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, kind TEXT NOT NULL,
 description TEXT NOT NULL, amount REAL NOT NULL, balance_after REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, plant_id INTEGER,
 event_type TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plant_recoveries (
 plant_id INTEGER PRIMARY KEY REFERENCES plants(id), recovered INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS garden_settings (
 id INTEGER PRIMARY KEY CHECK(id=1), latitude REAL NOT NULL DEFAULT 34.2,
 longitude REAL NOT NULL DEFAULT 108.9, hemisphere TEXT NOT NULL DEFAULT 'north',
 orientation TEXT NOT NULL DEFAULT 'south', shade_factor REAL NOT NULL DEFAULT 0.15,
 ventilation REAL NOT NULL DEFAULT 0.7, rain_exposure REAL NOT NULL DEFAULT 0.65,
 floor_area_m2 REAL NOT NULL DEFAULT 4.0, height_m REAL NOT NULL DEFAULT 2.6,
 load_limit_kg REAL NOT NULL DEFAULT 180.0
);
CREATE TABLE IF NOT EXISTS soil_batches (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, volume_l REAL NOT NULL,
 ph REAL NOT NULL DEFAULT 6.5, organic_matter REAL NOT NULL DEFAULT 35,
 drainage REAL NOT NULL DEFAULT 60, aeration REAL NOT NULL DEFAULT 60,
 nitrogen REAL NOT NULL DEFAULT 60, phosphorus REAL NOT NULL DEFAULT 60,
 potassium REAL NOT NULL DEFAULT 60, iron REAL NOT NULL DEFAULT 0, salinity REAL NOT NULL DEFAULT 5,
 disease_load REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS soil_history (
 id INTEGER PRIMARY KEY AUTOINCREMENT, pot_id INTEGER, soil_batch_id INTEGER,
 plant_id INTEGER, crop_family TEXT, event_type TEXT NOT NULL,
 volume_l REAL NOT NULL DEFAULT 0, detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS facility_lease (
 id INTEGER PRIMARY KEY CHECK(id=1), tier TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
 started_at TEXT NOT NULL, last_accrued_at TEXT NOT NULL, rent_due REAL NOT NULL DEFAULT 0,\n rent_fraction REAL NOT NULL DEFAULT 0
);
"""

from .discovery import SCHEMA as discovery_schema
from .irrigation import SCHEMA as irrigation_schema
from .bees import SCHEMA as bee_schema
from .gallery import SCHEMA as gallery_schema
from .fungi import SCHEMA as fungi_schema
SCHEMA += discovery_schema + irrigation_schema + bee_schema + gallery_schema + fungi_schema

# Multiplayer gateway binds one isolated save per request; the standalone default is unchanged.
_ACTIVE_DB = ContextVar("flower_garden_db", default=None)

@contextmanager
def using_database(path):
    token = _ACTIVE_DB.set(path)
    try:
        yield
    finally:
        _ACTIVE_DB.reset(token)

class GardenConnection(sqlite3.Connection):
    """Commit or roll back, then release the snapshot before its directory is removed."""
    def __exit__(self, error_type, error, traceback):
        try:
            return super().__exit__(error_type, error, traceback)
        finally:
            self.close()


def database_path():
    return _ACTIVE_DB.get() or DB_PATH


def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, factory=GardenConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    from datetime import datetime, timezone
    with connect() as conn:
        from .storage import SCHEMA as storage_schema
        from .aid import SCHEMA as aid_schema
        from .discovery import backfill, backfill_legacy_issues
        from .expansion import SCHEMA as expansion_schema
        from .pro_breeding import REGISTRY_SCHEMA
        conn.executescript(SCHEMA + storage_schema + aid_schema + expansion_schema + REGISTRY_SCHEMA)
        seed_columns={row["name"] for row in conn.execute("PRAGMA table_info(hybrid_seeds)")}
        if "origin" not in seed_columns:
            conn.executescript("""BEGIN IMMEDIATE;
                ALTER TABLE hybrid_seeds RENAME TO hybrid_seeds_before_inspection;
                CREATE TABLE hybrid_seeds (
                    id INTEGER PRIMARY KEY, pollination_id INTEGER REFERENCES pollinated_flowers(id),
                    traits TEXT NOT NULL, plant_id INTEGER UNIQUE REFERENCES plants(id),
                    origin TEXT, cultivar_id INTEGER, listing_id INTEGER, transferred INTEGER NOT NULL DEFAULT 0
                );
                INSERT INTO hybrid_seeds(id,pollination_id,traits,plant_id)
                    SELECT id,pollination_id,traits,plant_id FROM hybrid_seeds_before_inspection;
                DROP TABLE hybrid_seeds_before_inspection;
                COMMIT;""")
        if "nursery_sown" not in seed_columns:
            conn.execute("ALTER TABLE hybrid_seeds ADD COLUMN nursery_sown INTEGER NOT NULL DEFAULT 0")
        if "hybrid_seed_id" not in {row["name"] for row in conn.execute("PRAGMA table_info(seedlings)")}:
            conn.execute("ALTER TABLE seedlings ADD COLUMN hybrid_seed_id INTEGER REFERENCES hybrid_seeds(id)")
        if "breeding_multiplier" not in {row["name"] for row in conn.execute("PRAGMA table_info(flowers)")}:
            conn.execute("ALTER TABLE flowers ADD COLUMN breeding_multiplier REAL")
        if "festival_hours" not in {row["name"] for row in conn.execute("PRAGMA table_info(fungus_bags)")}:
            conn.execute("ALTER TABLE fungus_bags ADD COLUMN festival_hours INTEGER NOT NULL DEFAULT 0")
        if "stored" not in {row["name"] for row in conn.execute("PRAGMA table_info(fungus_boxes)")}:
            conn.execute("ALTER TABLE fungus_boxes ADD COLUMN stored INTEGER NOT NULL DEFAULT 0")
        for table in ("irrigation_tanks","seedling_trays","bee_hive"):
            if "stored" not in {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN stored INTEGER NOT NULL DEFAULT 0")
        if "picked" not in {row["name"] for row in conn.execute("PRAGMA table_info(fungus_bags)")}:
            conn.execute("ALTER TABLE fungus_bags ADD COLUMN picked INTEGER NOT NULL DEFAULT 0")
        for table,column in (("fungus_boxes","cover_installed_at"),("fungus_boxes","cover_mounted_at"),("fungus_bags","fresh_until")):
            if column not in {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        lease_columns = {row["name"] for row in conn.execute("PRAGMA table_info(facility_lease)")}
        for column in ("real_checkpoint", "game_checkpoint", "debt_at", "ended_at", "rent_intervals"):
            if column not in lease_columns:
                conn.execute(f"ALTER TABLE facility_lease ADD COLUMN {column} TEXT")
        if "image_data" not in {row["name"] for row in conn.execute("PRAGMA table_info(garden_sketches)")}:
            conn.execute("ALTER TABLE garden_sketches ADD COLUMN image_data TEXT")
        if "fungus_species" not in {row["name"] for row in conn.execute("PRAGMA table_info(garden_sketches)")}:
            conn.execute("ALTER TABLE garden_sketches ADD COLUMN fungus_species TEXT")
        # Additive migrations preserve existing gardens and their history.
        plant_columns = {row["name"] for row in conn.execute("PRAGMA table_info(plants)").fetchall()}
        plant_additions = {
            "held_hours": "INTEGER NOT NULL DEFAULT 0",
            "bloom_boost_hours": "REAL NOT NULL DEFAULT 0",
            "bloom_bonus_hours": "REAL NOT NULL DEFAULT 0",
            "bloom_started_at": "TEXT",
            "final_bloom_harvested": "INTEGER NOT NULL DEFAULT 0",
            "propagation_unlocked": "INTEGER NOT NULL DEFAULT 0",
            "last_propagated_at": "TEXT",
            "seeded_at": "TEXT",
            "seedling_age_hours": "REAL NOT NULL DEFAULT 0",
            "propagation_count": "INTEGER NOT NULL DEFAULT 0",
            "is_isolated": "INTEGER NOT NULL DEFAULT 0",
            "root_health": "REAL NOT NULL DEFAULT 100",
            "height_cm": "REAL NOT NULL DEFAULT 0",
            "canopy_cm": "REAL NOT NULL DEFAULT 0",
            "branch_count": "INTEGER NOT NULL DEFAULT 1",
            "leaf_count": "INTEGER NOT NULL DEFAULT 2",
            "root_volume_l": "REAL NOT NULL DEFAULT 0.1",
            "recovery_progress": "REAL NOT NULL DEFAULT 0",
            "resilience": "REAL NOT NULL DEFAULT 100",
            "leaf_damage": "REAL NOT NULL DEFAULT 0",
            "season_state": "TEXT NOT NULL DEFAULT 'active'",
            "dormancy_hours": "REAL NOT NULL DEFAULT 0",
            "winter_damage": "REAL NOT NULL DEFAULT 0",
            "last_season_year": "INTEGER NOT NULL DEFAULT 0",
            "uprooted": "INTEGER NOT NULL DEFAULT 0"
        }
        for column, definition in plant_additions.items():
            if column not in plant_columns:
                conn.execute(f"ALTER TABLE plants ADD COLUMN {column} {definition}")
        # Backfill mature root-volume metadata for plants created before multi-plant pots.
        from .catalog import SPECIES
        for species_id, species_data in SPECIES.items():
            conn.execute("UPDATE plants SET root_volume_l=? WHERE species_id=? AND (root_volume_l IS NULL OR root_volume_l<=0.1)",
                         (species_data["root_volume_l"], species_id))
        pot_columns = {row["name"] for row in conn.execute("PRAGMA table_info(pots)").fetchall()}
        for column, definition in {
            "soil_batch_id": "INTEGER", "stored": "INTEGER NOT NULL DEFAULT 0 CHECK(stored IN (0,1))",
            "x_cm": "REAL NOT NULL DEFAULT 0",
            "y_cm": "REAL NOT NULL DEFAULT 0", "height_cm": "REAL NOT NULL DEFAULT 20",
            "weight_kg": "REAL NOT NULL DEFAULT 0"
        }.items():
            if column not in pot_columns:
                conn.execute(f"ALTER TABLE pots ADD COLUMN {column} {definition}")
        soil_columns = {row["name"] for row in conn.execute("PRAGMA table_info(soil_batches)").fetchall()}
        if "iron" not in soil_columns:
            conn.execute("ALTER TABLE soil_batches ADD COLUMN iron REAL NOT NULL DEFAULT 0")
        if "hang_height_cm" not in {row["name"] for row in conn.execute("PRAGMA table_info(pots)")}:
            conn.execute("ALTER TABLE pots ADD COLUMN hang_height_cm REAL NOT NULL DEFAULT 0")
        legacy = conn.execute("SELECT 1 FROM sqlite_master WHERE name='medicine_bottles'").fetchone()
        if legacy:
            # Sealed bottles already exist in inventory; only opened uses need conversion.
            count = conn.execute("SELECT coalesce(sum(uses_left),0) FROM medicine_bottles "
                                 "WHERE item_id='sticky_traps' AND status='open'").fetchone()[0]
            if count:
                conn.execute("INSERT INTO opened_supplies VALUES('sticky_traps',?) ON CONFLICT(item_id) "
                             "DO UPDATE SET remaining=remaining+excluded.remaining", (count,))
            conn.execute("UPDATE medicine_bottles SET status='migrated',uses_left=0 "
                         "WHERE item_id='sticky_traps' AND status IN ('sealed','open')")
        bouquet_columns = {row["name"] for row in conn.execute("PRAGMA table_info(bouquets)").fetchall()}
        if "recipe_id" not in bouquet_columns:
            conn.execute("ALTER TABLE bouquets ADD COLUMN recipe_id TEXT NOT NULL DEFAULT 'florist_mix'")
        if "recipe_name" not in bouquet_columns:
            conn.execute("ALTER TABLE bouquets ADD COLUMN recipe_name TEXT NOT NULL DEFAULT '花园混合款'")
        lease_columns = {row["name"] for row in conn.execute("PRAGMA table_info(facility_lease)").fetchall()}
        if "rent_fraction" not in lease_columns:
            conn.execute("ALTER TABLE facility_lease ADD COLUMN rent_fraction REAL NOT NULL DEFAULT 0")
        conn.execute("""INSERT OR IGNORE INTO garden_settings
            (id,latitude,longitude,orientation,shade_factor,ventilation,rain_exposure,
             floor_area_m2,height_m,load_limit_kg)
            VALUES(1,34.2,108.9,'south',0.15,0.7,0.65,4.0,2.6,180.0)""")
        if conn.execute("SELECT id FROM account WHERE id=1").fetchone() is None:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute("INSERT INTO account VALUES(1, ?, ?)", (STARTING_COINS, now))
            for item_id in ITEMS:
                conn.execute("INSERT OR IGNORE INTO inventory(item_id,quantity) VALUES(?,0)", (item_id,))
            conn.execute("UPDATE inventory SET quantity=4 WHERE item_id='soil_basic'")
            conn.execute("UPDATE inventory SET quantity=1 WHERE item_id='pot_small'")
            conn.execute("UPDATE inventory SET quantity=2 WHERE item_id='seed_marigold'")
            conn.execute("UPDATE inventory SET quantity=1 WHERE item_id='nutrient_balanced'")

        from .bees import migrate as migrate_bees
        from .breeding import migrate_brushes
        migrate_bees(conn)
        migrate_brushes(conn)
        backfill(conn)
        from .pro_breeding import backfill as backfill_cultivars
        backfill_cultivars(conn)
        backfill_legacy_issues(conn)
