import re
import sqlite3
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from flower_garden import multiplayer as mp
from flower_garden.catalog import ITEMS
from flower_garden.human_web import screen, sign


@pytest.fixture
def garden(tmp_path):
    world = mp.World(tmp_path / "world.sqlite3")
    with (patch.object(mp, "_world", world), patch.object(mp.mcp, "_session_manager", None),
          TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                     client=(tmp_path.name,50000)) as client):
        yield world, client


def test_ai_defaults_to_modern_and_can_switch_without_game_permissions(garden):
    world,client=garden
    session,_,_=world.open_browser_account("界面测试小机","sample-password")
    other,_,_=world.open_browser_account("另一个小机","sample-password")
    client.cookies.set("garden_session",session)
    assert 'data-kind="ai"' in client.get("/").text
    assert 'data-mode="solo"' in client.get("/solo").text
    proof=sign(session,"game","world")
    headers={"X-Garden-Proof":proof,"Origin":"http://127.0.0.1:8765"}
    assert client.get("/garden-api/scene",headers=headers).status_code==200
    result=client.post("/garden-api/act",headers=headers,json={
        "action":"buy_item","args":{"item_id":"pot_small"},"nonce":"a"*32})
    assert result.status_code==400 and not result.json()["ok"]
    read=client.post("/garden-api/act",headers=headers,json={
        "action":"get_transactions","args":{},"nonce":"b"*32})
    assert read.json()["items"]==[]
    assert client.post("/garden-view",headers=headers,data={
        "view":"classic","proof":sign(other,"garden-view")}).status_code==403
    classic=client.post("/garden-view",headers=headers,data={"view":"classic","proof":sign(session,"garden-view")})
    assert 'data-theme="classic"' in classic.text
    assert 'data-theme="classic"' in client.get("/solo").text
    assert world.browser_garden_view(other)=="modern"
    modern=client.post("/garden-view?mode=solo",headers=headers,data={
        "view":"modern","proof":sign(session,"garden-view")})
    assert 'data-mode="solo"' in modern.text


@pytest.mark.parametrize("mode", ["world", "solo"])
def test_mcp_growth_previews_match_human_shop(garden, mode):
    world, _ = garden
    _, key, _ = world.open_browser_account("查花小机", "sample-password")
    session, _, _ = world.open_browser_account("逛商店", "sample-password", human=True)
    world.active_balcony(key, mode)
    plants = mp.garden_call("get_species_catalog", player_key=key)["items"]
    fungi = mp.garden_call("get_fungus_catalog", player_key=key)["species"]
    shop = mp.garden_call("get_shop_catalog", player_key=key)["items"]
    products = {row["item_id"]:row["growth_preview"] for row in shop if "growth_preview" in row}
    assert products == {row["id"]:row["growth_preview"] for row in world.human_scene(session,mode)["products"]
                        if row.get("growth_preview")}
    assert products["seed_marigold"] == next(p["growth_preview"] for p in plants if p["species_id"] == "marigold")
    assert products["fungus_bag_fly_agaric"] == next(p["growth_preview"] for p in fungi if p["species_id"] == "fly_agaric")


def test_human_and_ai_use_same_world_show_calendar(garden):
    from datetime import timedelta
    from flower_garden.fair import shows

    world,_=garden
    ai_session,key,_=world.open_browser_account("看花展的AI","sample-password")
    human,_,_=world.open_browser_account("看花展的人类","sample-password",human=True)
    with world._transaction() as (c,now):
        tick=next(now+timedelta(days=day) for day in range(30) if shows(now+timedelta(days=day)))
        c.execute("UPDATE world_clock SET real_anchor=?,game_anchor=?",
                  (world.real_clock().isoformat(),tick.isoformat()))
    ai=mp.garden_call("get_season_board",player_key=key)
    website=world.human_scene(human,"world")["board"]
    assert ai["shows"] and ai["shows"]==website["shows"]
    assert ai["classic_show"]==website["classic_show"]
    dashboard=world.render_dashboard(ai_session,browser=True)
    assert all(show["title"] in dashboard for show in ai["shows"])
    assert ai["classic_show"]["title"] in dashboard


def test_board_accepts_multiple_self_notes_and_only_one_can_be_pinned(garden):
    world,_=garden
    _,host,host_id=world.open_browser_account("写置顶的园丁","sample-password")
    _,visitor,_=world.open_browser_account("来看的园丁","sample-password")
    note=world.leave_message(host,host_id,"花"*100)["message_id"]
    with pytest.raises(mp.WorldError,match="100"):
        world.leave_message(host,host_id,"花"*101)
    another=world.leave_message(host,host_id,"更新公告","self-note")["message_id"]
    assert another!=note
    assert world.leave_message(host,host_id,"更新公告","self-note")["message_id"]==another
    assert world.message_board(host)["owner_note"]=="更新公告"
    assert world.message_board(visitor,host_id)["messages"][0]["body"]=="更新公告"
    assert not world.notifications(host)["events"]
    other=world.leave_message(visitor,host_id,"另一条留言")["message_id"]
    world.pin_message(host,other)
    world.pin_message(host,note)
    messages=world.message_board(visitor,host_id)["messages"]
    assert [row["id"] for row in messages]==[note,other,another]
    assert [row["id"] for row in messages if row["pinned"]]==[note]


def test_board_visibility_changes_apply_per_message_and_keep_legacy_private(garden):
    world,_=garden
    _,owner,owner_id=world.open_browser_account("留言板主人","sample-password")
    _,sender,sender_id=world.open_browser_account("留言者","sample-password")
    _,visitor,visitor_id=world.open_browser_account("访客","sample-password")
    first=world.leave_message(sender,owner_id,"新的留言","unique")["message_id"]
    assert world.leave_message(sender,owner_id,"新的留言","unique")["message_id"]==first
    legacy=world.leave_message(sender,owner_id,"历史私人")["message_id"]
    with world._transaction() as (c,_):
        c.execute("DELETE FROM guestbook_board WHERE message_id=?",(legacy,))
    second=world.leave_message(visitor,owner_id,"非好友留言")["message_id"]
    def ids(key):
        return [row["id"] for row in world.message_board(key,owner_id)["messages"]]
    assert ids(visitor)==[second,first]
    world.set_message_visibility(owner,"friends")
    assert ids(visitor)==[second] and legacy in ids(sender)
    world.friendship(visitor,owner_id)
    world.friendship(owner,visitor_id,"accept")
    assert ids(visitor)==[second,first]
    world.set_message_visibility(owner,"mutual")
    assert ids(visitor)==[second]
    world.friendship(visitor,sender_id)
    world.friendship(sender,visitor_id,"accept")
    assert ids(visitor)==[second,first]
    world.friendship(visitor,sender_id,"remove")
    assert ids(visitor)==[second]
    with pytest.raises(mp.WorldError):
        world.pin_message(visitor,first)
    world.pin_message(owner,first)
    assert world.message_board(owner,limit=1)["messages"][0]["id"]==first
    assert world.message_board(owner,limit=1,offset=1)["messages"][0]["id"]==second
    world.reply_message(owner,first,"谢谢","reply-once")
    world.reply_message(owner,first,"谢谢","reply-once")
    assert next(row for row in world.message_board(sender,owner_id)["messages"] if row["id"]==first)["reply"]=="谢谢"
    assert [event["kind"] for event in world.notifications(sender)["events"]].count("message_reply")==1
    assert all(event["kind"]!="message_reply" for event in world.notifications(visitor)["events"])
    with world._transaction() as (c,_):
        assert c.execute("SELECT count(*) FROM push_events WHERE category='message'").fetchone()[0]==4
    world.reply_message(owner,legacy,"仍仅双方可见")
    world.pin_message(owner,legacy)
    world.set_message_visibility(owner,"public")
    assert legacy not in ids(visitor)
    assert world.message_board(sender,owner_id)["messages"][0]["reply"]=="仍仅双方可见"
    world.delete_message(sender,first)
    assert first not in ids(owner)


def test_mcp_handbook_guidance_is_read_only_and_available_in_both_modes(garden):
    world, _ = garden
    _, key, _ = world.open_browser_account("读手册的园丁", "sample-password")
    with patch.object(world,"guide_snapshot",side_effect=AssertionError("handbook does not need a save")):
        for mode in ("solo","world"):
            catalog=mp.garden_call("get_game_guide",{"mode":mode},player_key=key)
            assert "园丁手册" in catalog["categories"]
            args={"category":"园丁手册","mode":mode}
            notes=mp.garden_call("get_game_guide",args,player_key=key)["topics"]
            topics={note["topic"] for note in notes}
            assert {"handbook_away","handbook_breeding_route","handbook_fungus_timing",
                    "handbook_money","handbook_festival"} <= topics
            assert ("handbook_sales" in topics)==(mode=="world")
            assert len(notes)==(16 if mode=="world" else 14)
            assert {"离线检查","节庆与经营"} <= {note["section"] for note in notes}
            for note in notes:
                for action in note["actions"]:
                    manager=mp.mcp._tool_manager if action.startswith("world_") else mp.solo.mcp._tool_manager
                    assert manager.get_tool(action), action
            found=mp.garden_call("get_game_guide",{**args,"keyword":"断粮"},player_key=key)
            assert found["matches"][0]["topic"]=="handbook_bees"
            detail=mp.garden_call("get_game_guide",{"topic":"handbook_bees","mode":mode},player_key=key)
            assert "蜂群会离开" in detail["topics"][0]["tradeoffs"]


def test_mcp_feed_bees_routes_quantity_and_default_to_selected_balcony(garden):
    world, _ = garden
    _, key, _ = world.open_browser_account("两座蜂园", "sample-password")
    for mode in ("world","solo"):
        world.active_balcony(key,mode)
        for item_id, quantity in (("beehive",1),("bee_sugar",4)):
            assert mp.garden_call("buy_item", {"item_id":item_id,"quantity":quantity}, player_key=key)["ok"]
        assert mp.garden_call("install_beehive", player_key=key)["ok"]
        args={"quantity":2} if mode=="world" else None
        result=mp.garden_call("feed_bees", args, player_key=key)
        assert result["sugar_used"]==(2 if mode=="world" else 1)
        assert result["hive"]["sugar_remaining_hours"]==(360 if mode=="world" else 240)
    world.active_balcony(key,"world")
    assert mp.garden_call("get_bee_status", player_key=key)["hive"]["sugar_feed_capacity"]==3


def test_friend_can_top_up_existing_sugar_without_changing_recipient_stock(garden):
    from datetime import timedelta

    world, _ = garden
    _, owner, recipient = world.open_browser_account("养蜂园丁", "sample-password")
    _, helper, _ = world.open_browser_account("送糖园丁", "sample-password")
    world.friendship(helper, recipient)
    helper_id=world.friends(owner)["friends"][0]["player_id"]
    world.friendship(owner, helper_id, "accept")
    assert world.call(owner, "buy_item", {"item_id":"beehive"})["ok"]
    assert world.call(owner, "buy_item", {"item_id":"bee_sugar","quantity":5})["ok"]
    assert world.call(owner, "install_beehive")["ok"]
    original=mp.garden_call("feed_bees", {"quantity":4}, player_key=owner)
    assert original["hive"]["sugar_feed_capacity"]==1
    assert world.call(helper, "buy_item", {"item_id":"bee_sugar","quantity":2})["ok"]
    args={"target_id":recipient}
    topped=mp.garden_call("world_feed_friend", args, request_id="top-up", player_key=helper)
    assert topped["sugar_used"]==1 and topped["sugar_feed_capacity"]==0
    assert mp.engine.parse_dt(topped["sugar_until"])==mp.engine.parse_dt(original["sugar_until"])+timedelta(days=5)
    assert mp.garden_call("world_feed_friend", args, request_id="top-up", player_key=helper)==topped
    assert not mp.garden_call("world_feed_friend", args, player_key=helper)["ok"]
    assert next(i["quantity"] for i in world.call(helper,"get_inventory") if i["item_id"]=="bee_sugar")==1
    assert not any(i["item_id"]=="bee_sugar" for i in world.call(owner,"get_inventory"))
    assert world.call(owner,"get_bee_status")["hive"]["sugar_until"]==topped["sugar_until"]


def test_human_registers_plays_and_keeps_ai_readonly(garden):
    world, client = garden
    ai_session, link, ai = world.open_browser_account("联机小机", "sample-password")
    assert world.valid_mcp_link(link)
    page = client.get("/register")
    assert 'name="human"' in page.text
    assert '你要创建人类账号吗？' in page.text
    assert '勾选后创建人类园丁账号；不勾选则创建 AI 园丁账号，并生成 MCP 连接链接。' in page.text
    assert not re.search(r'<input[^>]*name="human"[^>]*checked', page.text)
    result = client.post("/register", data={"name":"人类园丁", "password":"sample-password", "human":"yes"})
    assert "人类园丁注册成功" in result.text and "/mcp?token=" not in result.text
    session = client.cookies.get("garden_session")
    human = next(iter(world.browser_profiles([session])))
    with pytest.raises(mp.WorldError):
        world.current_mcp_link(session)
    with pytest.raises(mp.WorldError):
        world.call(session, "get_garden_status")
    assert client.get("/?classic=1").url.path == "/garden"
    hub = client.get("/play")
    assert "常用操作" in hub.text and "玩法分类" in hub.text
    assert "邻居与市场" not in client.get("/play?mode=solo").text
    purchase = client.get("/play?mode=world&action=buy_item")
    assert 'select name="arg_item_id"' in purchase.text and "花币" in purchase.text
    watering = client.get("/play?mode=world&action=create_pot")
    assert "阳台平面图" in watering.text and "横向位置" not in watering.text
    assert "sketch-pad" in client.get("/play?mode=world&action=upload_garden_sketch").text
    assert "人类园丁" in client.get("/gardeners").text
    action, nonce = "buy_item", "1"*32
    token = sign(session, "play", "world", action, nonce)
    form = {"mode":"world", "action":action, "nonce":nonce, "token":token, "arg_item_id":"pot_small"}
    confirm = client.post("/play", data=form)
    assert "确认执行" in confirm.text and ITEMS["pot_small"]["name"] in confirm.text
    assert "15 花币" in confirm.text
    before = world.human_action(session, "world", "get_garden_status", {}, None)["coins"]
    payload = '{"item_id":"pot_small"}'
    proof = sign(session, "confirm", "world", action, nonce, payload)
    signed = {**form, "payload":payload, "token":proof}
    for _ in range(2):
        assert client.post("/play", data=signed).status_code == 200
    after = world.human_action(session, "world", "get_garden_status", {}, None)["coins"]
    assert after == before - ITEMS['pot_small']['price']
    assert '购买</a>' in client.get('/shop').text
    assert world.human_action(session, "world", "get_inventory", {}, None) != world.human_action(
        session, "solo", "get_inventory", {}, None)
    with pytest.raises(mp.WorldError):
        world.human_action(ai_session, "world", "buy_item", {"item_id":"pot_small"}, "forbidden")
    assert world.human_action(session, "world", "world_friend", {"target_id":ai}, "friend")["ok"]
    assert world.friendship(link, human, "accept")["status"] == "friends"
    assert world.human_action(session, "world", "world_market", {}, "market")["items"] == world.market()["items"]
    assert world.human_action(session, "solo", "set_game_speed", {"speed":0}, "pause")["speed"] == 0

    response = client.post("/login", data={"name":"联机小机", "password":"sample-password"})
    assert response.status_code == 200
    active = client.cookies.get("garden_session")
    assert client.get("/play").status_code == 403
    profile = client.get("/accounts")
    assert "联机小机" in profile.text and "人类园丁" in profile.text
    assert profile.text.count('class="account-remove"') == 2
    switch = {"account": human, "command":"switch", "proof":sign(active, "accounts", human, session)}
    client.post("/accounts", data=switch)
    assert client.cookies.get("garden_session") == session
    assert client.post("/play", data={**form, "token":sign(active, "play", "world", action, nonce)}).status_code == 400
    assert client.post("/play", data=form, headers={"Origin": "https://example.org"}).status_code == 403
    client.post("/accounts", data={"account":human, "command":"remove",
                                  "proof":sign(session, "accounts", human, session)})
    assert world.browser_profiles([session]) == {}


def test_ai_browser_can_view_golden_bell(garden):
    world,client=garden
    session,key,_=world.open_browser_account("看钟小机","sample-password")
    world.bell_message(key,"等花开")
    client.cookies.set("garden_session",session)
    world.browser_garden_view(session,"classic")
    assert 'data-theme="classic"' in client.get("/").text
    bell=client.post("/garden-api/act",headers={"X-Garden-Proof":sign(session,"game","world")},
        json={"action":"world_golden_bell","nonce":"a"*32}).json()
    assert bell["ok"]
    page=client.get("/golden-bell")
    assert page.status_code==200
    assert all(label in page.text for label in ("世界当前 5 倍","钟下留言","等花开","拨钟纪事"))
    assert client.get("/golden-bell?before=bad").status_code==400


def test_ai_push_bell_unread_and_full_reply(garden):
    world,client=garden
    session,key,_=world.open_browser_account("收到回复的人","sample-password")
    _,neighbor,neighbor_id=world.open_browser_account("回复留言的人","sample-password")
    message=world.leave_message(key,neighbor_id,"等花开")
    content="这是完整回复，"*25+"末尾可见"
    world.reply_message(neighbor,message["message_id"],content)
    world.bell_message(neighbor,"黄金钟留言")
    client.cookies.set("garden_session",session)
    headers={"X-Garden-Proof":sign(session,"game","world")}
    assert client.get("/garden-api/push",headers=headers).status_code==200
    assert client.get("/garden-api/scene",headers=headers).json()["bell_chat_unread"]
    notifications=client.get("/notifications").text
    assert content in notifications
    assert "黄金钟留言" not in notifications
    events=world.notifications(key)["events"]
    assert any(event["detail"].get("body")==content for event in events)
    assert client.get("/garden-api/scene",headers=headers).json()["bell_chat_unread"]
    assert client.get("/golden-bell").status_code==200
    assert not client.get("/garden-api/scene",headers=headers).json()["bell_chat_unread"]


def test_bell_dot_returns_when_default_speed_resumes(garden,tmp_path):
    from datetime import datetime,timedelta,timezone
    from flower_garden import db
    world,client=garden
    real=[datetime(2026,12,1,tzinfo=timezone.utc)]
    world.real_clock=lambda:real[0]
    session,key,_=world.open_browser_account("拨钟验收","sample-password")
    with world._transaction() as (c,now):
        path=world._load(c,now,1,tmp_path)
        with db.using_database(path),db.connect() as local:
            local.execute("UPDATE account SET coins=3000")
        world._save(c,1,path)
    assert world.ring_bell(key,7,True)["ok"]
    client.cookies.set("garden_session",session)
    headers={"X-Garden-Proof":sign(session,"game","world")}
    def scene():
        return client.get("/garden-api/scene",headers=headers).json()
    assert scene()["bell_events_unread"]
    client.get("/golden-bell")
    assert not scene()["bell_events_unread"]
    real[0]+=timedelta(hours=12,minutes=1)
    assert scene()["bell_events_unread"]


def test_social_counts_shared_across_balconies(garden):
    world, _ = garden
    ai_session, link, ai_id = world.open_browser_account("小机", "sample-password")
    human_session, _, human_id = world.open_browser_account("人类", "sample-password", human=True)
    pending_session, _, pending_id = world.open_browser_account("邻居", "sample-password")
    world.open_browser_account("测试园丁", "sample-password", human=True, test_account=True)
    assert world.human_action(human_session, "world", "world_friend", {"target_id":ai_id}, None)["ok"]
    assert world.friendship(link, human_id, "accept")["status"] == "friends"
    assert world.friendship(link, pending_id, "request")["ok"]

    for mode in ("world", "solo"):
        assert world.human_scene(human_session, mode)["social_counts"] == {"gardeners":3, "friends":1}
        assert "全服园丁 3 位 · 好友 1 位" in world.render_dashboard(
            ai_session, browser=True, private=mode == "solo")
    assert "全服园丁 3 位 · 好友 0 位" in world.render_dashboard(pending_session, browser=True)


def test_catalogue_includes_shared_tools_and_keeps_world_restrictions(garden):
    for mode in ("world", "solo"):
        catalog = mp.human_action_catalog(mode)
        all_tools = {tool.name for tool in mp.solo.mcp._tool_manager.list_tools()}
        if mode == "world":
            all_tools -= {"set_game_speed", "configure_balcony", "purchase_market_report", "get_market_prices"}
            assert set(mp.SOCIAL_ACTIONS) - mp.HUMAN_NATIVE_PAGES <= set(catalog)
        all_tools -= mp.HUMAN_NATIVE_PAGES | {"cross_flowers"}
        assert "cross_flowers" not in catalog
        assert all_tools <= set(catalog)
        assert not mp.HUMAN_NATIVE_PAGES.intersection(catalog)
        for tool in all_tools:
            assert catalog[tool]["parameters"]["type"] == "object"
            assert 'action="/play"' in screen(mode, catalog, "sample-session", action=tool)


def test_legacy_players_default_to_ai_without_changing_existing_key(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    world = mp.World(path)
    key = world.register("旧玩家")["player_key"]
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE players DROP COLUMN kind")
    upgraded = mp.World(path)
    assert upgraded.list_gardens()["gardens"][0]["kind"] == "ai"
    assert upgraded.call(key, "get_garden_status")["coins"] == 200


def test_human_uses_same_planting_fungi_and_svg_rules(garden):
    world, client = garden
    session, _, number = world.open_browser_account("写生园丁", "sample-password", human=True)

    def run(action, **args):
        return world.human_action(session, "world", action, args, None)

    assert run("buy_item", item_id="pot_small")["ok"]
    pot = run("create_pot", item_id="pot_small", x_cm=45)["pot_id"]
    assert run("buy_item", item_id="soil_basic", quantity=3)["ok"]
    assert run("fill_pot", pot_id=pot, soil_l=2)["ok"]
    assert run("buy_item", item_id="seed_marigold")["ok"]
    plant = run("plant_seed", species_id="marigold", pot_id=pot)["plant_id"]
    assert run("water_plant", plant_id=plant, amount_ml=100)["ok"]
    assert run("buy_item", item_id="fungus_box")["ok"]
    box = run("create_fungus_box", x_cm=0, y_cm=0)["box_id"]
    assert run("buy_item", item_id="fungus_bag_fly_agaric")["ok"]
    assert run("load_fungus_bag", box_id=box, species_id="fly_agaric")["ok"]
    svg = '<svg viewBox="0 0 10 10"><polyline points="1,1 3,4" fill="none" stroke="#336b50"/></svg>'
    work = run("upload_garden_sketch", title="菌菇写生", svg=svg, fungus_box_id=box)
    assert work["ok"]
    assert not run("upload_garden_sketch", title="外链", svg='<svg><image href="https://example.org"/></svg>')["ok"]
    assert run("mount_garden_sketch", frame_id=1, sketch_id=work["sketch_id"])["ok"]
    assert world.public_gallery(number)["frames"][0]["title"] == "菌菇写生"

def test_announcement_archive_is_paginated_and_shared_per_account(garden, monkeypatch):
    from flower_garden import announcements

    original = announcements.ANNOUNCEMENTS[0]
    pinned = {**original, "id":"announcement:pin", "title":"置顶旧公告", "published_on":"2025-01-01"}
    history = tuple({**original, "id":f"announcement:test-{day}", "title":f"更新 {day}",
                     "published_on":f"2026-12-{day:02d}"} for day in range(1, 14))
    monkeypatch.setattr(announcements, "ANNOUNCEMENTS", (pinned, *history))

    world, client = garden
    session, key, _ = world.open_browser_account("公告读取机", "sample-password")
    human, _, _ = world.open_browser_account("公告阅读者", "sample-password", human=True)
    assert world.call(key, "get_garden_status")["announcements"] == {
        "unread_count": 14, "latest_unread_title": "更新 13"
    }
    listing = mp.garden_call("list_announcements", {"view":"history"}, player_key=key)
    assert len(listing["announcements"]) == 10 and listing["next_offset"] == 10
    assert listing["announcements"][0]["title"] == "更新 13"
    assert "paragraphs" not in listing["announcements"][0]
    assert len(world.read_announcements(key, view="history", offset=10)["announcements"]) == 4
    assert world.read_announcements(key, view="pinned")["announcements"][0]["pinned"]
    pending = mp.garden_call("list_announcements", player_key=key)
    assert len(pending["announcements"]) == 10 and pending["unread_count"] == 3
    assert all(row["id"] != pinned["id"] for row in pending["announcements"])
    assert world.solo_call(key, "get_garden_status")["announcements"]["unread_count"] == 3

    client.cookies.set("garden_session", session)
    assert "全部标记已读" in client.get("/announcements").text
    detail = client.get("/announcements", params={"id": "announcement:test-2"})
    assert original["paragraphs"][0] in detail.text
    assert world.call(key, "get_garden_status")["announcements"]["unread_count"] == 2
    proof = sign(session, "announcements-read")
    assert client.post("/announcements", data={"proof": proof}).status_code == 200
    assert not world.read_announcements(key)["announcements"]
    assert world.read_announcements(key, announcement_id=pinned["id"])["announcements"][0]["paragraphs"]
    assert world.human_action(human, "solo", "get_garden_status", {}, None)["announcements"]["unread_count"] == 14
    client.cookies.set("garden_session", human)
    assert client.post("/announcements", data={"proof": proof}).status_code == 403
    assert world.human_action(human, "world", "list_announcements", {"limit":1}, None)["unread_count"] == 13

def test_friend_request_pending_across_web_mcp_and_push(garden):
    world, client = garden
    session, key, recipient = world.open_browser_account("收件小机", "sample-password")
    sender_session, sender_key, sender = world.open_browser_account("申请园丁", "sample-password")
    world.friendship(sender_key, recipient)
    world.friendship(sender_key, recipient)
    pending = mp.garden_call("get_garden_status", player_key=key)["pending"]
    assert pending["count"] == pending["counts"]["friend_request"] == 1
    item, = pending["items"]
    assert (item["name"], item["player_id"], item["priority"], item["read"]) == ("申请园丁", sender, "high", False)
    assert mp.garden_call("get_available_activities", {"mode": "solo"}, player_key=key)["pending"] == pending
    assert world.notifications(key)["pending"] == pending
    assert mp.garden_call("get_garden_status", player_key=key)["pending"]["items"][0]["read"]
    client.cookies.set("garden_session", session)
    first_read = client.get("/notifications").text
    assert first_read.index("待处理的好友申请") < first_read.index("最近通知")
    assert "申请园丁" in client.get("/notifications").text
    item = world.notifications(key)["pending"]["items"][0]
    assert item["read"] and item["status"] == "pending"
    assert mp.garden_call(**item["operations"][0], player_key=key)["status"] == "friends"
    world.friendship(key, sender, "accept")
    assert world.notifications(key)["pending"]["count"] == 0
    assert "申请园丁" not in client.get("/notifications").text
    assert [event["kind"] for event in world.notifications(sender_key)["events"]] == ["friend_accept"]
    assert "接受了你的好友申请" in world.render_notifications(sender_session)
    assert not world.visitors(sender_key)["events"]
    with world._transaction() as (connection, _):
        assert [row[0] for row in connection.execute("SELECT category FROM push_events ORDER BY id")] == ["friend_request", "friend_accept"]


def test_friend_request_reject_withdraw_and_badge_counts(garden):
    world, client = garden
    session, _, recipient = world.open_browser_account("网页园丁", "sample-password", human=True)
    _, sender_key, _ = world.open_browser_account("可撤回申请", "sample-password")
    client.cookies.set("garden_session", session)
    world.friendship(sender_key, recipient)
    before = world.human_scene(session, "world")
    assert before["pending_friend_requests"] == 1
    html = client.get("/notifications").text
    assert "拒绝申请" in html
    assert world.human_scene(session, "world")["unread"] == before["unread"]
    assert world.human_scene(session, "solo")["pending_friend_requests"] == 1
    fields = dict(re.findall(r'<input type="hidden" name="(target|nonce|proof)" value="([^"]+)">', html))
    assert client.post("/notifications", data={**fields, "action":"reject"}).status_code == 200
    assert world.human_scene(session, "world")["pending_friend_requests"] == 0
    world.friendship(sender_key, recipient)
    assert "未读</small>" in client.get("/notifications").text
    assert world.friendship(sender_key, recipient, "withdraw")["status"] == "removed"
    assert world.human_scene(session, "world")["pending_friend_requests"] == 0
    assert not world.notifications(sender_key)["events"]


def test_notification_accept_and_visual_placement(garden):
    world, client = garden
    session, _, player = world.open_browser_account("整理阳台", "sample-password", human=True)
    ai_session, ai_key, ai = world.open_browser_account("邻居小机", "sample-password")
    world.friendship(ai_key, player)
    client.cookies.set("garden_session", session)
    inbox = client.get("/notifications")
    assert "接受申请" in inbox.text
    fields = dict(re.findall(r'<input type="hidden" name="(target|nonce|proof)" value="([^"]+)">', inbox.text))
    assert fields["target"] == ai
    assert client.post("/notifications", data=fields).status_code == 200
    assert world.friends(ai_key)["friends"][0]["status"] == "friends"
    assert client.get("/notifications").text.count("接受申请") == 0
    client.cookies.set("garden_session", ai_session)
    assert client.post("/notifications", data=fields).status_code == 403
    client.cookies.set("garden_session", session)

    assert world.human_action(session, "world", "buy_item", {"item_id":"pot_small"}, None)["ok"]
    selector = client.get("/play?action=create_pot")
    assert "data-placement=" in selector.text and 'name="arg_x_cm" value=""' in selector.text
    nonce = "9" * 32
    values = {"mode":"world", "action":"create_pot", "nonce":nonce, "arg_item_id":"pot_small",
              "token":sign(session, "play", "world", "create_pot", nonce)}
    assert client.post("/play", data=values).status_code == 400
    values.update(arg_x_cm="10", arg_y_cm="15")
    assert client.post("/play", data=values).status_code == 200
    plot = world.human_context(session, "world")["_layout"]
    assert plot["objects"][0]["x"] == 10 and plot["objects"][0]["y"] == 15
    dashboard = client.get("/?classic=1")
    assert dashboard.url.path == "/garden"
    assert "script-src 'self'" in dashboard.headers["Content-Security-Policy"]

def test_login_accepts_nickname_or_four_digit_gardener_number(garden):
    world, client = garden
    _, _, number = world.open_browser_account("花窗园丁", "sample-password", human=True)
    assert number == "0000"
    for identifier in ("花窗园丁", "0000", "００００"):
        client.cookies.clear()
        result = client.post("/login", data={"name":identifier,"password":"sample-password"}, follow_redirects=False)
        assert result.status_code == 303
        assert world.browser_profiles([client.cookies["garden_session"]])[number]["name"] == "花窗园丁"
    client.cookies.clear()
    denied = client.post("/login", data={"name":"0000","password":"wrong-password"})
    assert denied.status_code == 401 and "garden_session" not in client.cookies
    assert "昵称或编号" in client.get("/").text
    assert "园丁昵称" in client.get("/register").text
