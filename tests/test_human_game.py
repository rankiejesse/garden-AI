from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4

from PIL import Image
from starlette.testclient import TestClient
from unittest.mock import patch

from flower_garden import db, multiplayer as mp
from flower_garden.catalog import SPECIES
from flower_garden.human_game import normalize_photo
from flower_garden.human_web import sign


def photo_bytes():
    data = BytesIO()
    image = Image.new("RGB", (1200, 700), "seagreen")
    exif = Image.Exif()
    exif[0x010E] = "private test caption"
    image.save(data, "JPEG", exif=exif)
    return data.getvalue()


def test_photo_validates_and_removes_metadata():
    clean = b64decode(normalize_photo(photo_bytes()))
    assert len(clean) <= 200000
    with Image.open(BytesIO(clean)) as result:
        assert result.format == "WEBP"
        assert result.size == (1080, 630)
        assert not result.getexif()


def test_human_garden_live_data_actions_and_artwork(tmp_path):
    clock = [datetime(2026,4,1,tzinfo=timezone.utc)]
    world = mp.World(tmp_path/"garden.sqlite3", lambda:clock[0])
    session, _, person = world.open_browser_account("阳台玩家", "example-password", human=True)
    ai_session, ai_key, _ = world.open_browser_account("AI 邻居", "example-password")
    with (patch.object(mp,"_world",world), patch.object(mp.mcp,"_session_manager",None),
          TestClient(mp.mcp.streamable_http_app(),base_url="http://127.0.0.1:8765",
                     client=(tmp_path.name,50000)) as client):
        client.cookies.set("garden_session",session)
        url = "/garden-api/"
        def headers(mode="world", current=session):
            return {"X-Garden-Proof":sign(current,"game",mode)}
        def action(name, args, request=None):
            return client.post(url+"act", headers=headers(), json={"action":name,"args":args,"nonce":request or uuid4().hex})
        page = client.get("/")
        assert page.url.path == "/garden" and "/garden-assets/" in page.text and "/garden.js" in page.text
        assert client.get("/garden-assets/scene.js").status_code == 200
        initial = client.get(url+"scene",headers=headers())
        assert initial.status_code == 200, initial.text
        assert initial.json()["profile"]["id"] == person
        assert initial.json()["layout"]["objects"] == []
        key = uuid4().hex
        first = action("buy_item",{"item_id":"pot_small"},key)
        assert first.json()["ok"], first.text
        assert action("buy_item",{"item_id":"pot_small"},key).json() == first.json()
        assert action("buy_item",{"item_id":"pot_large","quantity":50}).json()["error"] == "花币不足"
        assert action("buy_item",{"item_id":"soil_basic","quantity":2}).json()["ok"]
        assert action("buy_item",{"item_id":"seed_marigold"}).json()["ok"]
        pot = action("create_pot",{"item_id":"pot_small","x_cm":20,"y_cm":20}).json()["pot_id"]
        assert action("fill_pot",{"pot_id":pot,"soil_l":2}).json()["ok"]
        assert action("plant_seed",{"pot_id":pot,"species_id":"marigold"}).json()["ok"]
        after = client.get(url+"scene",headers=headers()).json()
        assert after["layout"]["objects"][0]["x"] == 20 and after["plants"][0]["species"] == "万寿菊"
        solo = client.get(url+"scene?mode=solo",headers=headers("solo")).json()
        assert solo["layout"]["objects"] == []
        assert client.get(url+"scene?mode=solo",headers=headers()).status_code == 403

        photo = {"title":"我的照片","note":"初开","image":b64encode(photo_bytes()).decode(),"nonce":uuid4().hex}
        uploaded = client.post(url+"photo",headers=headers(),json=photo)
        assert uploaded.json()["ok"], uploaded.text
        assert client.post(url+"photo",headers=headers(),json=photo).json() == uploaded.json()
        art_id = uploaded.json()["sketch_id"]
        assert action("mount_garden_sketch",{"frame_id":1,"sketch_id":art_id}).json()["ok"]
        frame = world.public_gallery(person,1)["frames"][0]
        assert frame["title"] == "我的照片" and frame["mime_type"] == "image/webp"
        assert b64decode(frame["image_base64"]).startswith(b"RIFF")
        assert "data:image/webp" in client.get(f"/gallery/{person}").text
        assert client.post(url+"photo",headers=headers(),json={**photo,"image":"PHN2Zy8+","nonce":uuid4().hex}).status_code == 400

        world.friendship(ai_key,person)
        received = client.get(url+"neighbors",headers=headers()).json()["relations"]
        assert received[0]["status"] == "received"
        assert action("world_friend",{"target_id":received[0]["player_id"],"action":"reject"}).json()["status"] == "removed"
        world.friendship(ai_key,person)
        assert action("world_friend",{"target_id":received[0]["player_id"],"action":"accept"}).json()["status"] == "friends"
        assert action("world_visit",{"target_id":received[0]["player_id"]}).json()["layout"]["objects"] == []
        client.cookies.set("garden_session",ai_session)
        assert client.get(url+"scene",headers=headers()).status_code == 403
        ai_scene=client.get(url+"scene",headers=headers(current=ai_session))
        assert ai_scene.status_code==200
        assert ai_scene.json()["profile"]["id"]!=person


def test_human_fungus_production_cycle(tmp_path):
    clock = [datetime(2026,4,1,tzinfo=timezone.utc)]
    world = mp.World(tmp_path/"fungi.sqlite3",lambda:clock[0])
    session, _, _ = world.open_browser_account("菌菇玩家","example-password",human=True)
    def action(name, **args):
        return world.human_action(session,"world",name,args,uuid4().hex)

    for item in ("fungus_box","fungus_bag_fly_agaric","fungus_humidifier","fungus_shade"):
        assert action("buy_item",item_id=item)["ok"]
    box = action("create_fungus_box",x_cm=0,y_cm=0)["box_id"]
    assert action("load_fungus_bag",box_id=box,species_id="fly_agaric")["ok"]
    for item in ("fungus_humidifier","fungus_shade"):
        assert action("install_fungus_device",box_id=box,item_id=item)["ok"]
    assert "readings" not in world.human_scene(session,"world")["fungi"][0]
    for _ in range(60):
        clock[0] += timedelta(minutes=12)
        action("configure_fungus_box",box_id=box,temperature=18,humidity=80,light=.25,air=.55)
        scene = world.human_scene(session,"world")
        if scene["fungi"][0]["stage"] == "ripe":
            break
    assert scene["fungi"][0]["stage"] == "ripe"
    harvest = action("harvest_fungi",box_id=box)
    assert harvest["ok"] and harvest["quantity"]>0
    assert action("sell_fungi",harvest_id=harvest["harvest_id"],quantity=1)["ok"]

def test_human_nursery_propagation_bouquet_and_order(tmp_path):
    clock = [datetime(2026,4,1,tzinfo=timezone.utc)]
    world = mp.World(tmp_path/"career.sqlite3",lambda:clock[0])
    session, _, _ = world.open_browser_account("育苗园丁","example-password",human=True)

    def action(name, **args):
        return world.human_action(session,"world",name,args,uuid4().hex)

    for item, count in (("seedling_tray",1),("soil_seedling",1.5),("pot_medium",1),
                        ("soil_basic",8),("seed_marigold",1)):
        assert action("buy_item",item_id=item,quantity=count)["ok"]
    tray = action("create_seedling_tray")["tray_id"]
    assert action("fill_seedling_tray",tray_id=tray,soil_l=1.5)["ok"]
    seedling = action("sow_seedling",tray_id=tray,species_id="marigold",cell_index=1)["seedling_id"]
    pot = action("create_pot",item_id="pot_medium")["pot_id"]
    assert action("fill_pot",pot_id=pot,soil_l=8)["ok"]
    # Prepare a matured seedling and several ripe flowers in the isolated fixture.
    with world._transaction() as (c, now):
        path = world._load(c,now,1,tmp_path)
        with world._using(c,now,path), db.connect() as local:
            local.execute("""UPDATE seedlings SET stage='transplant_ready',health=95,
                          moisture=65,age_hours=?,hardening_sessions=7,hardening_hours=14 WHERE id=?""",
                          (24*(SPECIES["marigold"]["germination_days"]+14),seedling))
            mother = local.execute("""INSERT INTO plants (species_id,pot_id,planted_at,last_simulated_at,
                                  stage,health,water,nutrients) VALUES('geranium',?,?,?,'flowering',100,65,65)""",
                                  (pot,now.isoformat(),now.isoformat())).lastrowid
            local.executemany("INSERT INTO flowers(plant_id,species_id,harvested_at,score) VALUES(?,'geranium',?,95)",
                              [(mother,now.isoformat()) for _ in range(3)])
        world._save(c,1,path)
    transplanted = action("transplant_seedling",seedling_id=seedling,destination_pot_id=pot)
    assert transplanted["ok"], transplanted
    assert action("propagate_plant",mother_plant_id=mother,destination_pot_id=pot)["ok"]
    scene = world.human_scene(session,"world")
    ids = [flower["id"] for flower in scene["flowers"]]
    assert action("make_bouquet",flower_ids=ids[:1],recipe_id="single_statement")["ok"]
    assert action("deliver_order",order_id=scene["board"]["orders"][0]["id"],flower_id=ids[1])["ok"]


def test_human_actions_deduplicate_concurrent_buys(tmp_path):
    world = mp.World(tmp_path/"concurrent.sqlite3")
    session, _, _ = world.open_browser_account("并发园丁","example-password",human=True)
    request = uuid4().hex
    before = world.human_scene(session,"world")["stock"].get("pot_small",0)

    def buy(_):
        return world.human_action(session,"world","buy_item",{"item_id":"pot_small"},request)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(buy,range(4)))
    assert all(result == results[0] and result["ok"] for result in results)
    assert world.human_scene(session,"world")["stock"]["pot_small"] == before + 1


def test_reserved_test_account_does_not_consume_a_public_id_or_badge(tmp_path):
    world = mp.World(tmp_path/"reserved.sqlite3")
    session, _, test_id = world.open_browser_account("专用验收", "example-password", human=True, test_account=True)
    assert test_id == "9999"
    assert world.login_browser("专用验收", "example-password")
    assert not next(card for card in world.manage_badges(session) if card.get("id")=="world:founder")["earned"]
    old = world.register("前一位真实园丁")
    regular = world.register("后一位真实园丁")
    assert (old["player_id"],regular["player_id"]) == ("0000","0001")
    assert [p["player_id"] for p in world.list_gardens()["gardens"]] == ["0000","0001"]
    assert world.list_gardens(query="9999")["total"] == 0
    retired_session, _, retired_id = world.open_browser_account("上线验收a1b2c3","example-password",human=True)
    world.retire_release_test_account(int(retired_id)+1, "上线验收a1b2c3")
    assert world.browser_profiles([retired_session]) == {}
    with world._transaction() as (conn, _):
        assert not mp.achievements.founder_progress(conn, int(retired_id)+1)
    assert world.list_gardens()["total"] == 2
    assert world.register("新来的真实园丁")["player_id"] == "0003"
    with world._transaction() as (conn, _):
        assert not mp.achievements.founder_progress(conn, 10000)
        assert mp.achievements.founder_progress(conn, 2)


def test_fungus_art_changes_through_culture_stages():
    from flower_garden.growth_art import fungus_art
    now = datetime(2026,4,1,tzinfo=timezone.utc)
    stages = ("empty", "mycelium", "primordia", "fruiting", "ripe", "spores", "decay", "contaminated", "spent")
    pictures = [fungus_art({"species":"fly_agaric","stage":stage,
                           "cap_mm":15 if stage=="fruiting" else 45,"stem_mm":55},now)
                for stage in stages]
    assert len(set(pictures)) == len(stages)
