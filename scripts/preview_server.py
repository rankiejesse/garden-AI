"""Run a disposable Garden instance using only the project-local preview directory."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".garden-preview"
ASSETS = ROOT / "flower_garden" / "human_assets"
LAN_RANGES = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def populate(path, now):
    from flower_garden import db, discovery, engine
    from flower_garden.catalog import SPECIES

    stamp = now.isoformat()
    with db.using_database(path), db.connect() as conn:
        conn.execute("UPDATE account SET coins=5000")
        specimens = [
            ("marigold", "seedling", .15, 57, 0, 20, 30),
            ("marigold", "vegetative", .48, 83, 0, 66, 30),
            ("cosmos", "bud", .85, 58, 0, 112, 30),
            ("mini_rose", "flowering", 1, 64, 4, 158, 30),
            ("tulip", "dormancy", 1.5, 49, 0, 20, 77),
        ]
        plants = []
        for species, stage, fraction, water, bloom, x, y in specimens:
            pot = conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm)
                VALUES('pot_medium',8,8,100,900,?,?)""", (x, y)).lastrowid
            age = SPECIES[species]["days_to_maturity"] * fraction
            if stage == "dormancy":
                age = SPECIES[species]["days_to_maturity"] + 15
            height, canopy = engine.dimension_targets(species, age)
            plant = conn.execute("""INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,
                age_hours,stage,water,flower_count,height_cm,canopy_cm,root_volume_l)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (species, pot, (now-timedelta(days=age)).isoformat(), stamp, age*24, stage, water,
                 bloom, height, canopy, SPECIES[species]["root_volume_l"])).lastrowid
            plants.append(plant)
            conn.execute("UPDATE pots SET occupied_by=? WHERE id=?", (plant, pot))
            if bloom:
                discovery.record_bloom(conn, plant, now)
        conn.execute("INSERT INTO pot_equipment(pot_id,item_id,durability,installed_at) VALUES(?,?,?,?)",
                     (4, "support_stake", 100, stamp))
        for species, stage, x, harvestable in (("fly_agaric","mycelium",66,0),("glow_mycena","ripe",117,7)):
            box = conn.execute("INSERT INTO fungus_boxes(x,y) VALUES(?,90)", (x,)).lastrowid
            conn.execute("INSERT INTO fungus_devices(box_id,item_id) VALUES(?,'fungus_meter')", (box,))
            conn.execute("""INSERT INTO fungus_bags(box_id,species,stage,last_tick,started,ripe_at,
                yield_count,cap_mm,stem_mm,glow) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (box,species,stage,stamp,stamp,stamp if harvestable else None,harvestable,36,48,3))
        conn.execute("""INSERT INTO bee_hive(id,active,installed_at,last_checked_at,sugar_until,x_cm,y_cm,honey_hours)
            VALUES(1,1,?,?,?,169,98,70)""", (stamp,stamp,(now+timedelta(days=4)).isoformat()))
        bouquet = conn.execute("""INSERT INTO bouquets(created_at,score,market_price,actual_price)
            VALUES(?,89,30,28)""", (stamp,)).lastrowid
        for index in range(8):
            flower = conn.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score,status,bouquet_id)
                VALUES(?,'mini_rose',?,?,?,?)""",
                (plants[3],stamp,88+index,"arranged" if index<3 else "inventory",
                 bouquet if index<3 else None)).lastrowid
            if index < 3:
                conn.execute("INSERT INTO bouquet_flowers VALUES(?,?)", (bouquet,flower))


def seed(world, password):
    from contextlib import closing
    from flower_garden import server

    with closing(world._connect()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS preview_seeded(id INTEGER PRIMARY KEY)")
        if conn.execute("SELECT 1 FROM preview_seeded").fetchone():
            return
        existing = {row["name"] for row in conn.execute("SELECT name FROM players")}
    for name,human in (("预览园丁",True),("预览邻居",False)):
        if name not in existing:
            session, _, _ = world.open_browser_account(name,password,human=human)
            world.close_browser_session(session)
    with world._transaction() as (conn, now), TemporaryDirectory(dir=DATA) as folder:
        for pid in (1,2):
            live = world._load(conn,now,pid,folder)
            populate(live,now)
            world._save(conn,pid,live)
        with world._solo_snapshot(conn,1,folder) as solo:
            server.set_game_speed(0)
            populate(solo,datetime.now(timezone.utc))
            world._save(conn,1,solo,private=True)
        conn.executemany("""INSERT INTO player_badges VALUES(?,?,?)
            ON CONFLICT(player_id,badge) DO UPDATE SET slot=excluded.slot""", [
            (pid,"world:"+badge,slot) for pid in (1,2) for slot,badge in enumerate(
                ("coins_1k","cottage","coins_10k","coins_100k"),1)
        ])
        conn.execute("INSERT INTO preview_seeded VALUES(1)")


RELOAD = """
let revision;
async function refreshPreview() {
  try {
    if (!document.hidden && !document.querySelector('dialog[open]')) {
      const response = await fetch('/__preview/revision', {cache:'no-store'});
      if (response.ok) {
        const next = await response.text();
        if (revision && next !== revision) location.reload();
        revision = next;
      }
    }
  } catch {}
  setTimeout(refreshPreview,1200);
}
refreshPreview();
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--lan")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.port == 8765:
        parser.error("Choose a preview port other than 8765.")
    lan = ipaddress.IPv4Interface(args.lan) if args.lan else None
    if lan and not any(lan.network.subnet_of(block) for block in LAN_RANGES):
        parser.error("The preview only accepts an RFC 1918 local subnet.")

    DATA.mkdir(exist_ok=True)
    if DATA.resolve()!=DATA or any((DATA/name).is_symlink() for name in
        ("preview.sqlite3","preview.sqlite3.link-key","solo.sqlite3","local.json")):
        parser.error("The preview data directory must not redirect to another location.")
    for key in tuple(os.environ):
        if key.startswith("FLOWER_GARDEN_"):
            del os.environ[key]
    os.environ.update(FLOWER_GARDEN_DATA=str(DATA), FLOWER_GARDEN_DB=str(DATA/"solo.sqlite3"),
                      FLOWER_GARDEN_WORLD_DB=str(DATA/"preview.sqlite3"),
                      FLOWER_GARDEN_WORLD_PORT=str(args.port), FLOWER_GARDEN_WEB_ASSETS=str(ASSETS))
    os.chdir(DATA)
    sys.path.insert(0,str(ROOT))
    import uvicorn
    from flower_garden import multiplayer
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, PlainTextResponse, Response
    from starlette.routing import Mount, Route

    settings = DATA/"local.json"
    if settings.exists():
        config = json.loads(settings.read_text(encoding="utf-8"))
    else:
        config = {"password":secrets.token_urlsafe(13),"stop_key":secrets.token_urlsafe(25)}
        settings.write_text(json.dumps(config),encoding="utf-8")
    seed(multiplayer.world(),config["password"])

    async def status(request):
        return JSONResponse({"preview":True,"phone":f"http://{lan.ip}:{args.port}" if lan else None})

    async def shutdown(request):
        if request.client.host != "127.0.0.1" or not secrets.compare_digest(
            request.headers.get("X-Preview-Key",""),config["stop_key"]
        ):
            return Response(status_code=403)
        server.should_exit=True
        return Response(status_code=204)

    async def revision(request):
        digest = hashlib.sha256()
        for asset in sorted(ASSETS.iterdir()):
            if asset.is_file() and asset.suffix in {".css",".js",".svg",".webp",".png",".jpg"}:
                digest.update(asset.name.encode())
                digest.update(asset.read_bytes())
        return PlainTextResponse(digest.hexdigest(),headers={"Cache-Control":"no-store"})

    async def preview_js(request):
        return Response(RELOAD,media_type="text/javascript",headers={"Cache-Control":"no-store"})

    async def garden_js(request):
        body = (ASSETS/"garden.js").read_text(encoding="utf-8")
        return Response(body+"\nimport '/__preview/reload.js';\n",
                        media_type="text/javascript",headers={"Cache-Control":"no-store"})

    garden = multiplayer.mcp.streamable_http_app()
    app = Starlette(routes=[
        Route("/__preview/status",status), Route("/__preview/stop",shutdown,methods=["POST"]),
        Route("/__preview/revision",revision), Route("/__preview/reload.js",preview_js),
        Route("/garden-assets/garden.js",garden_js), Mount("/",app=garden),
    ], lifespan=garden.router.lifespan_context)
    hosts = {f"127.0.0.1:{args.port}",f"localhost:{args.port}"}
    if lan:
        hosts.add(f"{lan.ip}:{args.port}")

    async def local_only(scope,receive,send):
        if scope["type"] == "http":
            request = Request(scope)
            remote = ipaddress.ip_address(request.client.host)
            if (request.headers.get("host") not in hosts or
                not (remote.is_loopback or (lan and remote in lan.network))):
                await Response(status_code=403)(scope,receive,send)
                return
        await app(scope,receive,send)

    server = uvicorn.Server(uvicorn.Config(local_only,host="0.0.0.0" if lan else "127.0.0.1",
                                          port=args.port,proxy_headers=False,access_log=False))
    server.run()


if __name__ == "__main__":
    main()
