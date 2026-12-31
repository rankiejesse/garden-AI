"""Create a portable backup of the multiplayer world and its link key."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


def backup_world(database, archive):
    database = database.resolve(strict=True)
    link_key = database.with_name(database.name + ".link-key")
    link_key.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=archive.parent) as folder:
        snapshot = Path(folder) / "world.sqlite3"
        with (closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source,
              closing(sqlite3.connect(snapshot)) as copy):
            source.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("World database backup did not pass SQLite integrity_check")
        temp_archive = Path(folder) / "world.zip"
        temp_archive.touch(mode=0o600)
        with ZipFile(temp_archive, "w", compression=ZIP_DEFLATED) as output:
            output.write(snapshot, "world.sqlite3")
            output.write(link_key, "world.sqlite3.link-key")
        temp_archive.replace(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.archive.exists():
        parser.error("Choose a new archive filename")
    backup_world(args.database, args.archive)
