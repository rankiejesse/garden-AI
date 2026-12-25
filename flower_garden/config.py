from pathlib import Path
import os

DATA_DIR = Path(os.getenv("FLOWER_GARDEN_DATA", "./data"))
DB_PATH = Path(os.getenv("FLOWER_GARDEN_DB", str(DATA_DIR / "garden.sqlite3")))
STARTING_COINS = 200
