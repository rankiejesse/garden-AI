"""Reusable sketch frames and the public view of mounted artwork."""
from .catalog import SPECIES


FREE_FRAMES = 2
MAX_FRAMES = 12
SCHEMA = """
CREATE TABLE IF NOT EXISTS garden_sketches (
 id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
 svg TEXT NOT NULL, note TEXT NOT NULL, plant_id INTEGER REFERENCES plants(id),
 created_at TEXT NOT NULL, album INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sketch_frames (
 id INTEGER PRIMARY KEY CHECK(id BETWEEN 1 AND 12),
 sketch_id INTEGER REFERENCES garden_sketches(id) ON DELETE SET NULL
);
INSERT OR IGNORE INTO sketch_frames(id) VALUES (1),(2);
"""


def frames(conn, *, public=False, frame_id=None, include_svg=False):
    conditions = []
    args = []
    if public:
        conditions.append("s.id IS NOT NULL")
    if frame_id is not None:
        conditions.append("f.id=?")
        args.append(frame_id)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    raw = ",s.svg" if include_svg else ""
    rows = conn.execute(
        "SELECT f.id AS frame_id,s.id AS sketch_id,s.title,s.note,s.created_at,s.plant_id,"
        "p.species_id,CASE WHEN d.plant_id IS NOT NULL THEN v.name END AS plant_name" + raw +
        " FROM sketch_frames f LEFT JOIN garden_sketches s ON s.id=f.sketch_id"
        " LEFT JOIN plants p ON p.id=s.plant_id LEFT JOIN cultivars v ON v.plant_id=p.id"
        " LEFT JOIN flower_discoveries d ON d.plant_id=p.id" + where + " ORDER BY f.id",
        args,
    )
    result = []
    for source in rows:
        row = dict(source)
        species_id = row.pop("species_id")
        name = row.pop("plant_name")
        if species_id in SPECIES:
            row["plant"] = {"plant_id": row["plant_id"], "species": SPECIES[species_id]["name"]}
            if name:
                row["plant"]["name"] = name
        if include_svg and row.get("svg"):
            row["mime_type"] = "image/svg+xml"
        result.append(row)
    return result
