from datetime import datetime, timezone
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from flower_garden import db, multiplayer as mp
from flower_garden.human_web import sign


@pytest.mark.parametrize("month,species,cultivar", [
    (3,"daisy","春信"), (6,"zinnia","晴昼"), (9,"marigold","桂月"), (12,"calendula","初雪"),
])
def test_seasonal_uses_ordinary_stock_without_revealing_traits(tmp_path, month, species, cultivar):
    real = datetime(2027, 1, 1, tzinfo=timezone.utc)
    game = datetime(2026, month, 10, tzinfo=timezone.utc)
    world = mp.World(tmp_path/"world.sqlite3",lambda:real)
    with world._transaction() as (conn, _):
        conn.execute("UPDATE world_clock SET game_anchor=?",(game.isoformat(),))
    session,_,pid = world.open_browser_account("季节验收","synthetic-password",human=True,test_account=True)
    assert pid=="9999"

    def action(name, **args):
        return world.human_action(session,"world",name,args,uuid4().hex)

    assert action("buy_item",item_id="pot_medium")["ok"]
    box=action("create_pot",item_id="pot_medium",x_cm=40,y_cm=40)["pot_id"]
    assert action("buy_item",item_id="soil_basic",quantity=8)["ok"]
    assert action("fill_pot",pot_id=box,soil_l=8)["ok"]
    item="seed_"+species
    assert action("buy_item",item_id=item,quantity=2)["ok"]
    before=world.human_scene(session,"world")
    assert before["seasonal_seed"]=={"name":cultivar,"species_id":species,"seed_item":item}
    assert not action("plant_seasonal",pot_id=box,expected_seed_item="seed_previous")["ok"]
    assert world.human_scene(session,"world")["stock"][item]==before["stock"][item]
    planted=action("plant_seasonal",pot_id=box,expected_seed_item=item)
    assert planted["cultivar"]==cultivar
    after=world.human_scene(session,"world")
    assert after["stock"][item]==before["stock"][item]-1
    assert after["coins"]==before["coins"]
    if month==9:
        winter=datetime(2026,12,10,tzinfo=timezone.utc)
        with world._transaction() as (conn, _):
            conn.execute("UPDATE world_clock SET game_anchor=?",(winter.isoformat(),))
        assert world.human_scene(session,"world")["seasonal_seed"]["name"]=="初雪"
        with world._transaction() as (conn, at), TemporaryDirectory() as folder:
            path=world._load(conn,at,10000,folder)
            with db.using_database(path),db.connect() as save:
                assert save.execute("SELECT name FROM cultivars WHERE plant_id=?",(planted["plant_id"],)).fetchone()[0]==cultivar


def test_assets_cache_but_pages_and_delta_remain_private(tmp_path):
    world=mp.World(tmp_path/"world.sqlite3")
    session,_,_=world.open_browser_account("缓存验收","synthetic-password",human=True,test_account=True)
    with patch.object(mp,"_world",world),patch.object(mp.mcp,"_session_manager",None):
        with TestClient(mp.mcp.streamable_http_app(),base_url="http://127.0.0.1:8765") as client:
            client.cookies.set("garden_session",session)
            page=client.get("/garden")
            assert page.headers["cache-control"]=="no-store"
            prefix=re.search(r'(/garden-assets/[0-9a-f]+/)garden\.js',page.text)[1]
            for name in ("garden.js","garden.css","balcony-backdrop.webp"):
                asset=client.get(prefix+name)
                assert asset.status_code==200 and "immutable" in asset.headers["cache-control"]
            assert prefix in client.get(prefix+"garden.css").text
            assert client.get("/garden-assets/bad-version/garden.js").status_code==404
            headers={"X-Garden-Proof":sign(session,"game","world")}
            first=client.get("/garden-api/scene",params={"known":""},headers=headers)
            assert first.headers["cache-control"]=="no-store"
            update=client.get("/garden-api/scene",params={"known":first.json()["revision"]},headers=headers)
            assert "products" not in update.json()["changes"]
            assert "pots" not in update.json()["changes"]
            assert len(update.content)<len(first.content)/4
