"""Fail-closed checks for data entering a production Garden process."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import zlib

PREVIEW_MARKERS = frozenset({"preview_seeded", "preview_clock", "preview_unlimited_coins"})


def reject_preview_schema(conn):
    placeholders = ",".join("?" for _ in PREVIEW_MARKERS)
    if conn.execute(f"SELECT 1 FROM sqlite_master WHERE name IN ({placeholders})",tuple(PREVIEW_MARKERS)).fetchone():
        raise ValueError("此数据库是本地预览存档，不能用于正式服务。")


def check_database(path, *, inspect_saves=False):
    supplied_path = Path(path)
    path = supplied_path.resolve()
    if any(part.casefold() == ".garden-preview" for part in (*supplied_path.parts, *path.parts)) or path.name == "preview.sqlite3":
        raise ValueError("正式服务不能使用本地预览存档路径。")
    if not path.exists():
        return
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as conn:
        reject_preview_schema(conn)
        if not inspect_saves:
            return
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("players", "solo_balconies"):
            if table in tables:
                for (save,) in conn.execute(f"SELECT save FROM {table} WHERE save IS NOT NULL"):
                    with closing(sqlite3.connect(":memory:")) as nested:
                        nested.deserialize(zlib.decompress(save))
                        reject_preview_schema(nested)


def check_production(world_db, solo_db=None):
    if os.getenv("FLOWER_GARDEN_RUN_PROFILE", "production") != "production":
        raise ValueError("正式启动命令只允许 production 配置。")
    check_database(world_db, inspect_saves=True)
    if solo_db is not None:
        check_database(solo_db, inspect_saves=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Check production Garden data before deployment.")
    parser.add_argument("world_db")
    parser.add_argument("--solo-db")
    args = parser.parse_args()
    try:
        check_production(args.world_db, args.solo_db)
    except (ValueError, OSError, sqlite3.Error, zlib.error) as error:
        parser.exit(1, f"正式服预检失败：{error}\n")
    print("正式服存档预检通过。")
