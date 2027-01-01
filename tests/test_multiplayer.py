import asyncio
import gc
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from flower_garden import db, multiplayer as mp
from flower_garden.human_web import sign
from flower_garden import achievements, announcements, discovery, guide, release

class Multiplayer(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(TemporaryDirectory())
        self.addCleanup(gc.collect)
        self.real=datetime(2026,12,27,tzinfo=timezone.utc)
        self.path=Path(self.tmp)/'world.db'
        self.w=mp.World(self.path,lambda:self.real)
        self.a=self.w.register('甲');self.b=self.w.register('乙');self.c=self.w.register('丙')
        self.keys={int(p['player_id'])+1:p['player_key'] for p in (self.a,self.b,self.c)}

    def test_cached_tool_contract_and_read_once_release_on_same_link(self):
        _, token, _ = self.w.open_browser_account("更新检查", "sample-password")
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            def rpc(method, params, protocol="2025-03-26"):
                reply = client.post(
                    "/mcp", params={"token":token},
                    headers={"accept":"application/json, text/event-stream","mcp-protocol-version":protocol},
                    json={"jsonrpc":"2.0","id":1,"method":method,"params":params},
                )
                self.assertEqual(reply.status_code, 200)
                self.assertIn("no-store", reply.headers["cache-control"])
                self.assertEqual(reply.headers["x-garden-version"], release.GAME_VERSION)
                return reply.json()["result"]

            for version in ("2025-03-26", "2025-11-25"):
                handshake = rpc("initialize", {"protocolVersion":version,"capabilities":{},
                                                "clientInfo":{"name":"compat-test","version":"1"}}, version)
                self.assertEqual(handshake["protocolVersion"], version)
                self.assertEqual(handshake["serverInfo"]["version"], release.GAME_VERSION)
                self.assertFalse(handshake["capabilities"]["tools"]["listChanged"])
            cached = {entry["name"]:entry for entry in rpc("tools/list", {})["tools"]}
            self.assertEqual(set(cached), {"garden_call", "switch_balcony"})
            self.assertEqual(set(cached["garden_call"]["inputSchema"]["properties"]),
                             {"action", "args", "request_id", "player_key"})
            self.assertEqual(cached["garden_call"]["inputSchema"]["required"], ["action"])
            self.assertEqual(set(cached["switch_balcony"]["inputSchema"]["properties"]), {"balcony","player_key"})
            for entry in ("get_game_guide","get_garden_status","get_available_activities"):
                self.assertIn(entry, cached["garden_call"]["description"])

            def invoke(name, args):
                result = rpc("tools/call", {"name":name,"arguments":args})
                self.assertFalse(result["isError"], result)
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])

            args = {"action":"get_garden_status"}
            self.assertTrue(invoke("garden_call", {"action":"get_game_version"})["unread"])
            # Calling the cached tool name and old argument shape is sufficient.
            first = invoke("garden_call", args)
            self.assertTrue(first["game_update"]["unread"])
            self.assertEqual(first["game_version"], release.GAME_VERSION)
            invoke("switch_balcony", {"balcony":"solo"})
            self.assertNotIn("game_update", invoke("garden_call", args))
            self.assertFalse(invoke("garden_call", {"action":"get_game_version"})["unread"])
            with patch.object(release,"GAME_VERSION","0.2.1-test"):
                self.assertIn("game_update", invoke("garden_call", args))
                self.assertNotIn("game_update", invoke("garden_call", args))
            self.assertEqual(rpc("tools/list", {})["tools"],
                             [cached["switch_balcony"], cached["garden_call"]])

    def befriend(self,a,b):
        self.w.friendship(self.keys[a],b)
        self.w.friendship(self.keys[b],a,'accept')
    def call(self,who,action,**args):return self.w.call(self.keys[who],action,args)
    def raw(self,pid,fn):
        # Test-only fixtures, never accessible to a public tool.
        with self.w._transaction() as (c,now),TemporaryDirectory() as folder:
            path=self.w._load(c,now,pid,folder)
            with self.w._using(c,now,path),db.connect() as local:result=fn(local,now)
            self.w._save(c,pid,path)
            return result
    def plant(self,pid,flowers=2):
        pot=self.call(pid,'create_pot',item_id='pot_small')['pot_id']
        self.assertTrue(self.call(pid,'fill_pot',pot_id=pot,soil_l=2)['ok'])
        plant=self.call(pid,'plant_seed',species_id='marigold',pot_id=pot)['plant_id']
        self.raw(pid,lambda c,n:c.execute("UPDATE plants SET stage='flowering',age_hours=240,flower_count=?,water=45 WHERE id=?",(flowers,plant)))
        return plant

    def browser_scene(self, client, mode="world"):
        session=client.cookies.get("garden_session")
        return client.get("/garden-api/scene",params={"mode":mode},
                          headers={"X-Garden-Proof":sign(session,"game",mode)}).json()

    def test_dashboard_displays_only_authenticated_players_sketches(self):
        svg = '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="2"/></svg>'
        session, token, pid = self.w.open_browser_account("画家", "sample-password")
        self.w.browser_garden_view(session,"classic")
        result = self.w.call(token, "upload_garden_sketch", {"title": "<写生>", "svg": svg})
        self.assertTrue(result["ok"])

        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            self.assertNotIn("&lt;写生&gt;", client.get("/").text)
            self.assertEqual(client.get("/claim").status_code, 404)
            owner = client.post("/login", data={"name": "画家", "password": "sample-password"})
            self.assertEqual(owner.status_code, 200)
            self.assertIn(f'data-profile="{pid}"', owner.text)
            scene=self.browser_scene(client)
            self.assertEqual(scene["flower_date"],"花历1年3月1日 00:00")
            self.assertEqual(owner.headers["cache-control"], "no-store")
            self.assertIn("<写生>",[work["title"] for work in scene["art"]])
            self.assertNotIn(token, owner.text)

            client.post("/logout")
            other_account = client.post("/register", data={"name": "新园丁", "password": "sample-password"})
            self.assertEqual(other_account.status_code, 200)
            self.assertIn("0004", other_account.text)
            other = client.get("/")
            self.assertEqual(other.status_code, 200)
            self.assertFalse(self.browser_scene(client)["art"])

    def test_browser_login_and_bound_mcp_link_rotation(self):
        self.w.registration_key = "legacy-invite"
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            self.assertEqual(client.get("/register").headers["referrer-policy"], "same-origin")
            credentials = {"name": "新园丁", "password": "sample-password"}
            self.assertEqual(client.post("/register", data=credentials, headers={"origin": "null"}).status_code, 403)
            registered = client.post("/register", data=credentials, headers={"origin": "http://127.0.0.1:8765"})
            self.assertEqual(registered.status_code, 200)
            self.assertEqual(registered.headers["referrer-policy"], "no-referrer")
            token = re.search(r"token=(link_[\w-]+)", registered.text)[1]
            self.assertIn('id="copy-link"', registered.text)
            self.assertIn("navigator.clipboard.writeText", client.get("/copy-link.js").text)
            self.assertIn(token, client.get("/link").text)
            client.post("/logout")
            self.assertNotIn(token, client.get("/link").text)
            self.assertEqual(client.post("/login", data={"name": "新园丁", "password": "bad-password"}).status_code, 401)
            login = client.post("/login", data={"name": "新园丁", "password": "sample-password"})
            self.assertIn("0003", login.text)
            self.assertEqual(login.headers["referrer-policy"], "same-origin")
            self.assertIn(token, client.get("/link").text)

            def call(link, arguments):
                return client.post(
                    "/mcp", params={"token": link},
                    headers={"accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "world_call", "arguments": arguments}},
                )

            args = {"action": "get_garden_status"}
            bound = call(token, args)
            self.assertEqual(bound.status_code, 200)
            self.assertFalse(bound.json()["result"]["isError"], bound.text)
            single = client.post(
                "/mcp", params={"token": token},
                headers={"accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                      "params": {"name": "solo_call", "arguments": {"action": "get_game_speed"}}},
            )
            self.assertFalse(single.json()["result"]["isError"], single.text)
            def rpc(method, params):
                return client.post(
                    "/mcp", params={"token": token},
                    headers={"accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 3, "method": method, "params": params},
                ).json()["result"]

            self.assertEqual({t["name"] for t in rpc("tools/list", {})["tools"]},
                             {"garden_call", "switch_balcony"})
            def invoke(name, arguments):
                result = rpc("tools/call", {"name": name, "arguments": arguments})
                self.assertFalse(result["isError"], result)
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])

            self.assertEqual(invoke("switch_balcony", {})["balcony"], "world")
            self.assertEqual(invoke("switch_balcony", {"balcony": "solo"})["balcony"], "solo")
            actions = invoke("garden_call", {"action": "list_actions", "args": {"query": "set_game_speed"}})
            self.assertEqual(actions["actions"][0]["action"], "set_game_speed")
            self.assertEqual(invoke("garden_call", {"action": "set_game_speed", "args": {"speed": 5}})["speed"], 5)
            self.assertFalse(invoke("garden_call", {"action": "world_gardens"})["ok"])
            invoke("switch_balcony", {"balcony": "world"})
            self.assertIn("gardens", invoke("garden_call", {"action": "world_gardens"}))
            self.assertEqual(invoke("garden_call", {"action": "get_game_speed"})["allowed_speeds"], list(range(1,11)))
            self.w.browser_garden_view(client.cookies.get("garden_session"),"classic")
            self.assertIn('data-mode="solo"', client.get("/solo").text)
            speed = client.post("/solo", data={"speed": "10"}, follow_redirects=False)
            self.assertEqual(speed.headers["location"], "/solo")
            self.assertEqual(self.browser_scene(client,"solo")["speed"],10)
            result = client.post("/link", data={"password": "sample-password"})
            replacement = re.search(r"token=(link_[\w-]+)", result.text)[1]
            saved = client.get("/link").text
            self.assertIn(replacement, saved)
            self.assertNotIn(token, saved)
            with sqlite3.connect(self.path) as c:
                sealed = c.execute("SELECT sealed_token FROM web_link_secrets WHERE player_id=4").fetchone()[0]
                self.assertNotIn(replacement.encode(), sealed)
                c.execute("DELETE FROM web_link_secrets WHERE player_id=4")
            self.assertIn("旧版生成的链接无法找回", client.get("/link").text)
            self.assertEqual(call(token, args).status_code, 401)
            self.assertFalse(call(replacement, args).json()["result"]["isError"])

    def test_browser_visitor_book_is_private_and_paginates(self):
        host_session, host, host_id = self.w.open_browser_account("主人", "sample-password")
        self.w.browser_garden_view(host_session,"classic")
        self.w.leave_message(self.keys[1], host_id, "<来串门>")
        self.w.friendship(self.keys[1], host_id)
        for _ in range(20):
            self.w.visit(self.keys[2], host_id)
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            self.assertEqual(client.get("/visitors", follow_redirects=False).status_code, 303)
            self.assertEqual(client.get("/notifications", follow_redirects=False).status_code, 303)
            owner = client.post("/login", data={"name": "主人", "password": "sample-password"})
            self.assertIn('data-theme="classic"', owner.text)
            self.assertIn('data-mode="world"', owner.text)
            inbox = client.get("/notifications").text
            self.assertIn("请求成为好友", inbox)
            self.assertIn("&lt;来串门&gt;", inbox)
            self.assertNotIn("<span>来访</span>", inbox)
            self.assertIn('<details class="announcement">', inbox)
            self.assertIn('<a class="hero-link" href="/announcements">历史公告</a>', inbox)
            self.assertIn('置顶公告</small> '+mp.announcements.ANNOUNCEMENTS[0]["title"], inbox)
            archive = client.get("/announcements")
            self.assertEqual(archive.status_code, 200)
            self.assertIn('鲜花需求系数调到0.4', archive.text)
            self.assertIn('菌菇和蜂蜜保持0.25', archive.text)
            self.assertIn("近期更新与问题反馈", client.get("/announcements", params={"id":next(a["id"] for a in announcements.ANNOUNCEMENTS if a["title"]=="近期更新与问题反馈")}).text)
            self.assertNotIn("待处理的好友申请", archive.text)
            result = client.post("/mcp", headers={"accept":"application/json, text/event-stream"},
                                 json={"jsonrpc":"2.0","id":4,"method":"tools/call","params":{
                                     "name":"garden_call","arguments":{"action":"list_announcements"}}}).json()["result"]
            data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            self.assertEqual(data["announcements"][0]["contact_player_id"], "0008")
            self.w.read_announcements(host)
            self.assertIn("请求成为好友", client.get("/notifications").text)
            self.w.friendship(self.keys[1], host_id, "remove")
            self.w.friendship(self.keys[1], host_id)
            self.assertIn("请求成为好友", client.get("/notifications").text)
            self.assertEqual(self.browser_scene(client)["pending_friend_requests"],1)
            self.assertIn('data-mode="solo"', client.get("/solo").text)
            latest = client.get("/visitors")
            self.assertEqual(latest.headers["cache-control"], "no-store")
            next_page = re.search(r'href="(/visitors\?before=\d+)"', latest.text)[1]
            older = client.get(next_page)
            self.assertIn("&lt;来串门&gt;", older.text)
            message_id = self.w.messages(host)["messages"][0]["id"]
            self.w.delete_message(host, message_id)
            self.assertIn("留言已删除", client.get(next_page).text)
            self.assertNotIn("&lt;来串门&gt;", client.get(next_page).text)
            client.post("/register", data={"name": "旁人", "password": "sample-password"})
            self.assertNotIn("留言已删除", client.get(next_page).text)
            self.assertNotIn("请求成为好友", client.get("/notifications").text)

    def test_sketch_albums_extend_capacity_and_keep_first_album_first(self):
        svg = '<svg><circle cx="5" cy="5" r="2"/></svg>'
        first = self.call(1, "upload_garden_sketch", title="第一张", svg=svg)
        self.assertEqual(first["album"], 1)
        def fill(c, now):
            c.execute("UPDATE account SET coins=500")
            c.executemany("INSERT INTO garden_sketches(title,svg,note,created_at) VALUES(?,?,?,?)",
                          [(f"画{i}",svg,"",now.isoformat()) for i in range(99)])
        self.raw(1, fill)
        self.assertFalse(self.call(1, "upload_garden_sketch", title="满本", svg=svg)["ok"])
        self.assertEqual(self.call(1, "buy_item", item_id="sketch_album", quantity=2)["capacity"], 300)
        self.assertFalse(self.call(1, "buy_item", item_id="sketch_album", quantity=.5)["ok"])
        self.assertFalse(self.call(1, "buy_item", item_id="sketch_album")["ok"])
        next_sketch = self.call(1, "upload_garden_sketch", title="下一册", svg=svg)
        self.assertEqual(next_sketch["album"], 2)
        self.assertTrue(self.call(1, "delete_garden_sketch", sketch_id=first["sketch_id"], confirm=True)["ok"])
        self.assertEqual(self.call(1, "upload_garden_sketch", title="填回首册", svg=svg)["album"], 1)
        albums = self.call(1, "list_garden_sketches")["albums"]
        self.assertEqual([album["used"] for album in albums], [100, 1, 0])
        self.assertEqual(self.w.solo_call(self.keys[1], "list_garden_sketches")["albums"],
                         [{"album": 1, "capacity": 100, "used": 0}])
        page = self.w.render_dashboard(self.keys[1])
        self.assertIn("第 100 张 / 共 100 张", page)
        self.assertIn("第 2 本", page)

    def test_frames_preserve_sketches_and_publish_only_mounted_world_art(self):
        svg = '<svg><circle cx="5" cy="5" r="2"/></svg>'
        self.raw(1, lambda c, now: c.execute("DROP TABLE sketch_frames"))
        self.assertEqual([r["frame_id"] for r in self.call(1, "list_sketch_frames")["frames"]], [1, 2])
        self.assertEqual(self.call(1, "list_sketch_frames")["buy_remaining"], 10)
        first = self.call(1, "upload_garden_sketch", title="走廊公开画", note="题记", svg=svg)["sketch_id"]
        private = self.call(1, "upload_garden_sketch", title="私藏画", svg=svg)["sketch_id"]
        self.assertTrue(self.call(1, "mount_garden_sketch", frame_id=1, sketch_id=first)["ok"])
        frames = self.w.visit(self.keys[2], "0000")["gallery"]
        self.assertEqual([r["title"] for r in frames], ["走廊公开画"])
        self.assertNotIn("svg", frames[0])
        self.assertIn("<circle", self.w.public_gallery("0000", 1)["frames"][0]["svg"])
        with self.assertRaises(mp.WorldError):
            self.w.public_gallery("0000", 2)
        self.assertTrue(self.call(1, "mount_garden_sketch", frame_id=1, sketch_id=private)["ok"])
        self.assertTrue(self.call(1, "unmount_garden_sketch", frame_id=1)["ok"])
        self.assertEqual(len(self.call(1, "list_garden_sketches")["sketches"]), 2)
        self.assertTrue(self.call(1, "mount_garden_sketch", frame_id=2, sketch_id=first)["ok"])
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            self.assertIn('href="/gallery/0000"', client.get("/gardeners").text)
            page = client.get("/gallery/0000").text
            self.assertIn("走廊公开画", page)
            self.assertIn("点击放大", page)
            self.assertIn("data:image/svg+xml;base64,", page)
            self.assertNotIn("私藏画", page)
            self.assertEqual(client.get("/gallery/9999").status_code, 404)
            mcp_result = client.post("/mcp", headers={"accept":"application/json, text/event-stream"},
                                     json={"jsonrpc":"2.0","id":8,"method":"tools/call","params":{
                                         "name":"garden_call","arguments":{"player_key":self.keys[2],
                                             "action":"world_gallery","args":{"target_id":"0000","frame_id":2}}}}).json()["result"]
            payload = mcp_result.get("structuredContent") or json.loads(mcp_result["content"][0]["text"])
            self.assertIn("<circle", payload["frames"][0]["svg"])
        self.assertTrue(self.call(1, "delete_garden_sketch", sketch_id=first, confirm=True)["ok"])
        self.assertIsNone(self.call(1, "list_sketch_frames")["frames"][1]["sketch_id"])
        self.raw(1, lambda c, now: c.execute("UPDATE account SET coins=600"))
        self.assertEqual(self.call(1, "buy_item", item_id="sketch_frame", quantity=10)["frame_count"], 12)
        self.assertFalse(self.call(1, "buy_item", item_id="sketch_frame")["ok"])
        self.assertEqual(self.w.solo_call(self.keys[1], "list_sketch_frames")["buy_remaining"], 10)

    def test_shop_and_discovery_hide_undiscovered_entries(self):
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            shop = client.get("/shop?balcony=solo")
            self.assertEqual(shop.status_code, 200)
            self.assertIn('href="/solo">返回阳台', shop.text)
            self.assertIn("万寿菊种子", shop.text)
            self.assertIn("<strong>10</strong><small>花币 / 包", shop.text)
            self.assertIn("<strong>3</strong><small>花币 / L", shop.text)
            self.assertIn('value="all" checked', shop.text)
            self.assertIn('name="shop-filter" value="bees"', shop.text)
            self.assertNotIn('href="#bees"', shop.text)

        plant_id = self.plant(1)
        self.raw(1, lambda c, now: discovery.record_bloom(c, plant_id, now))
        rendered = self.w.render_dashboard(self.keys[1])
        book = rendered.split('id="discovery"', 1)[1].split("</section>", 1)[0]
        self.assertIn('class="index-entry"><summary>万寿菊', book)
        self.assertIn("未知", book)
        self.assertNotIn("矮生向日葵", book)
        locked = self.w.render_dashboard(self.keys[2]).split('id="discovery"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("万寿菊", locked)

    def test_solo_balcony_has_independent_speed_and_save(self):
        self.assertEqual(self.w.solo_call(self.keys[1], "get_game_speed")["speed"], 1)
        self.assertEqual(self.w.solo_call(self.keys[1], "set_game_speed", {"speed": 0})["speed"], 0)
        before = self.w.solo_call(self.keys[1], "get_game_speed")
        pot = self.w.solo_call(self.keys[1], "create_pot", {"item_id": "pot_small"}, request_id="solo-pot")
        self.assertTrue(pot["ok"], pot)
        self.assertEqual(self.w.solo_call(self.keys[1], "create_pot", {"item_id": "pot_small"},
                                         request_id="solo-pot"), pot)
        restarted = mp.World(self.path, lambda: self.real)
        self.assertEqual(restarted.solo_call(self.keys[1], "get_game_speed")["game_time"], before["game_time"])
        self.assertEqual(restarted.call(self.keys[1], "get_game_speed")["speed"], 5)
        self.assertEqual(restarted.solo_call(self.keys[2], "get_game_speed")["speed"], 1)
        self.assertNotIn(f'花盆 #{pot["pot_id"]}', restarted.render_dashboard(self.keys[1]))
        self.assertIn(f'花盆 #{pot["pot_id"]}', restarted.render_dashboard(self.keys[1], private=True))

    def test_guide_references_registered_actions_and_preserves_save(self):
        self.assertIn("园丁手册", {topic.category for topic in guide.TOPICS})
        for mode in ("world", "solo"):
            available = set()
            offset = 0
            while offset is not None:
                page = mp._available_actions(mode, limit=100, offset=offset)
                available.update(item["action"] for item in page["actions"])
                offset = page["next_offset"]
            for topic in guide.TOPICS:
                if topic.mode in ("", mode):
                    self.assertTrue(set(topic.actions) <= available, (mode, topic.id,set(topic.actions)-available))
                    self.assertIn(topic.example[0], topic.actions)
        self.assertLess(len(guide.game_guide("world")["overview"]), 1000)

        _, key, _ = self.w.open_browser_account("指南园丁", "sample-password")
        with patch.object(mp, "_world", self.w):
            start = mp.garden_call("get_game_guide", player_key=key)
            self.assertIn("蜜蜂与蜂蜜", start["categories"])
            self.assertIn("onboarding", mp.garden_call("get_garden_status", player_key=key))
            with self.w._connect() as conn:
                before = conn.execute("SELECT save FROM players WHERE id=4").fetchone()[0]
                clock_before = conn.execute("SELECT * FROM world_monotonic").fetchall()
            bee = mp.garden_call("get_game_guide", {"topic":"bees"}, player_key=key)
            bee_actions = {action for topic in bee["topics"] for action in topic["actions"]}
            self.assertIn("sell_honey", bee_actions)
            self.assertIn("get_bee_wish_options", bee_actions)
            solo = mp.garden_call("get_game_guide", {"mode":"solo","keyword":"倍速"}, player_key=key)
            self.assertTrue(any(hit["topic"] == "solo_mode" for hit in solo["matches"]))
            result = mp.garden_call("get_available_activities", player_key=key)
            self.assertIn("可以等待植物自然生长", result["status"])
            self.assertEqual(self.w.active_balcony(key), "world")
            with self.w._connect() as conn:
                self.assertEqual(before, conn.execute("SELECT save FROM players WHERE id=4").fetchone()[0])
                self.assertEqual(clock_before, conn.execute("SELECT * FROM world_monotonic").fetchall())
                self.assertIsNone(conn.execute("SELECT 1 FROM solo_balconies WHERE player_id=4").fetchone())

            badges = mp.garden_call("list_badges", player_key=key)
            self.assertTrue(any(b.get("id") == "world:founder" and b["earned"] for b in badges["badges"]))
            self.assertFalse(mp.garden_call("equip_badges", {"badge_ids":["world:steal_1000"]}, player_key=key)["ok"])
            worn = mp.garden_call("equip_badges", {"badge_ids":["world:founder"]}, player_key=key)["worn"]
            self.assertEqual(worn[0]["title"], "开服元老")
            self.assertEqual(self.w.list_gardens()["gardens"][-1]["badges"][0]["title"], "开服元老")
            self.assertEqual(mp.garden_call("equip_badges", {"badge_ids":[]}, player_key=key)["worn"], [])

    def test_collection_badges_are_earned_equipped_and_public(self):
        session, _, name_id = self.w.open_browser_account("满图鉴园丁", "sample-password")
        pid = int(name_id) + 1
        issues = list(discovery.ISSUES)
        for issue in issues[:-1]:
            self.raw(pid, lambda c, now: discovery.discover_issue(c, issue, now))
        self.assertFalse(next(b for b in self.w.manage_badges(session) if b["id"] == "issues")["earned"])
        self.raw(pid, lambda c, now: discovery.discover_issue(c, issues[-1], now))
        awarded = next(b for b in self.w.manage_badges(session) if b["id"] == "issues")
        self.assertTrue(awarded["earned"])
        self.assertIsNone(awarded["slot"])
        self.assertFalse(self.w.list_gardens()["gardens"][-1]["badges"])

        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            self.assertEqual(client.get("/badges", follow_redirects=False).status_code, 303)
            client.post("/login", data={"name": "满图鉴园丁", "password": "sample-password"})
            self.w.browser_garden_view(client.cookies.get("garden_session"),"classic")
            invalid = client.post("/badges", data={"badge": "flowers"})
            self.assertEqual(invalid.status_code, 400)
            self.assertIn("只能佩戴", invalid.text)
            chosen = client.post("/badges", data={"badge": "issues"})
            self.assertIn("佩戴设置已保存", chosen.text)
            self.assertIn("花园医生", client.get("/gardeners").text)
            self.assertIn("花园医生",json.dumps(self.browser_scene(client),ensure_ascii=False))
            self.assertNotIn("花园医生",json.dumps(self.browser_scene(client,"solo"),ensure_ascii=False))
            other_badges = [key for key in discovery.BADGES if key != "issues"][:5]
            with sqlite3.connect(self.path) as c:
                c.executemany("INSERT INTO player_badges(player_id,badge) VALUES(?,?)",
                              [(pid, key) for key in other_badges])
            excess = client.post("/badges", data={"badge": ["issues", *other_badges]})
            self.assertEqual(excess.status_code, 400)
            self.assertIn("最多佩戴 5 枚", excess.text)
            self.assertEqual([b["id"] for b in self.w.list_gardens()["gardens"][-1]["badges"]], ["issues"])
            client.post("/badges", data={"selection": "1"})
            self.assertNotIn("花园医生", client.get("/gardeners").text)

    def test_gardener_roster_filters_accepted_friends_before_pagination(self):
        _, key, viewer_id = self.w.open_browser_account("名录园丁", "sample-password")
        self.w.friendship(key, "0000")
        self.w.friendship(self.keys[1], viewer_id, "accept")
        self.w.friendship(key, "0001")
        with (patch.object(mp, "_world", self.w), patch.object(mp.mcp, "_session_manager", None),
              TestClient(mp.mcp.streamable_http_app(), base_url="http://127.0.0.1:8765",
                         client=(self._testMethodName,50000)) as client):
            guests = client.get("/gardeners?relationship=friends")
            self.assertIn("登录</a>后可按好友关系", guests.text)
            self.assertIn('/gallery/0002', guests.text)
            client.post("/login", data={"name": "名录园丁", "password": "sample-password"})
            friends = client.get("/gardeners?relationship=friends")
            self.assertIn('/gallery/0000', friends.text)
            self.assertNotIn('/gallery/0001', friends.text)
            others = client.get("/gardeners?relationship=nonfriends&q=0001")
            self.assertIn('/gallery/0001', others.text)
            self.assertNotIn('/gallery/0002', others.text)
            self.assertNotIn(f'#{viewer_id} · AI园丁 · 自己', others.text)
            self.assertNotIn(f'/gallery/{viewer_id}', others.text.split('<section class="roster">',1)[1])
        session = self.w.login_browser("名录园丁", "sample-password")
        page = self.w.list_gardens(1, 1, session=session, relationship="nonfriends")
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["gardens"][0]["player_id"], "0002")

    def test_rebalanced_badges_use_existing_progress_and_keep_legacy_awards(self):
        for index in range(4,20):
            self.w.register(f"元老边界{index}")
        _, _, last = self.w.open_browser_account("第二十名人类", "sample-password", human=True)
        late = self.w.register("第二十一名小机")
        self.assertEqual((last, late["player_id"]), ("0019", "0020"))
        with self.w._transaction() as (c, now):
            def badge(pid):
                return c.execute("SELECT slot FROM player_badges WHERE player_id=? AND badge='world:founder'", (pid,)).fetchone()
            self.assertIsNotNone(badge(20))
            self.assertIsNone(badge(21))
            # Simulate an earned and equipped award from the old 100-player threshold.
            c.execute("INSERT INTO player_badges VALUES(21,'world:founder',1)")
            for target in range(2,6):
                c.execute("INSERT INTO friendships VALUES(1,?,?,1)",(target,target))
            for kind, count in (("feed",29),("steal",499)):
                c.executemany(
                    "INSERT INTO social_log(actor,target,kind,ref,day,event_at,detail) VALUES(1,2,?,NULL,?,?,'{}')",
                    [(kind,(now.date()-timedelta(days=index+1)).isoformat(),now.isoformat()) for index in range(count)],
                )
        before = {card.get("id"):card for card in self.w.manage_badges(self.keys[1],mcp_player=True)}
        for key, goal in (("feed_100",30),("friends_20",5),("steal_1000",500)):
            card = before["world:"+key]
            self.assertFalse(card["earned"])
            self.assertEqual((card["unlocked"],card["total"]),(goal-1,goal))
            self.assertNotIn("solo:"+key, before)
        with self.w._transaction() as (c, now):
            c.execute("INSERT INTO friendships VALUES(1,6,6,1)")
            c.executemany(
                "INSERT INTO social_log(actor,target,kind,ref,day,event_at,detail) VALUES(1,2,?,NULL,?,?,'{}')",
                [(kind,now.date().isoformat(),now.isoformat()) for kind in ("feed","steal")],
            )
        def wishes(local, now):
            pot = local.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2)
                                   VALUES('pot_small',2,2,100,225)""").lastrowid
            local.executemany(
                "INSERT INTO plants(id,species_id,pot_id,planted_at,last_simulated_at) VALUES(?,'marigold',?,?,?)",
                [(pid,pot,now.isoformat(),now.isoformat()) for pid in range(1,51)],
            )
            local.executemany("INSERT INTO bee_wishes VALUES(?,1,'粉红',?,'wild')",
                              [(pid,now.isoformat()) for pid in range(1,50)])
        self.raw(1,wishes)
        self.assertFalse(any(card.get("id")=="world:wishes"
                             for card in self.w.manage_badges(self.keys[1],mcp_player=True)))
        self.raw(1,lambda local,now: local.execute(
            "INSERT INTO bee_wishes VALUES(50,1,'粉红',?,'wild')",(now.isoformat(),)))
        after = {card.get("id"):card for card in self.w.manage_badges(self.keys[1],mcp_player=True)}
        for key, goal in (("feed_100",30),("friends_20",5),("steal_1000",500),("wishes",50)):
            card = after["world:"+key]
            self.assertTrue(card["earned"])
            self.assertEqual((card["unlocked"],card["total"]),(goal,goal))
        self.assertNotIn("solo:wishes",after)  # Hidden and still unearned on the single-player side.
        old = next(card for card in self.w.manage_badges(late["player_key"],mcp_player=True)
                   if card.get("id")=="world:founder")
        self.assertEqual((old["earned"],old["slot"],old["unlocked"]),(True,1,1))

    def test_new_achievements_are_scoped_and_hidden_until_earned(self):
        self.assertEqual(len(achievements.ACHIEVEMENTS), 42)
        session, key, number = self.w.open_browser_account("徽章园丁", "sample-password")
        pid = int(number) + 1
        before = self.w.manage_badges(session)
        self.assertTrue(any(b.get("id") == "world:founder" and b["earned"] for b in before))
        self.assertTrue(any(b.get("hidden") for b in before))
        self.assertTrue(all(b.get("title") != "一贫如洗" for b in before))
        self.assertFalse(any(b.get("id") == "solo:founder" for b in before))
        self.raw(pid, lambda c, _: c.execute("UPDATE account SET coins=10000"))
        self.raw(pid, lambda c, _: c.execute("UPDATE account SET coins=0"))
        after = {b["id"]: b for b in self.w.manage_badges(session) if "id" in b}
        self.assertTrue(after["world:coins_10k"]["earned"])
        self.assertFalse(after["solo:coins_10k"]["earned"])
        self.assertTrue(after["world:bankrupt"]["earned"])
        self.assertNotIn("solo:bankrupt", after)
        self.w.solo_call(key, "get_game_speed")
        self.w.solo_call(key, "get_game_speed")
        self.assertEqual(next(b for b in self.w.manage_badges(session) if b.get("id") == "solo:login_365")["unlocked"], 1)
        self.real += timedelta(days=1)
        self.w.solo_call(key, "get_game_speed")
        self.assertEqual(next(b for b in self.w.manage_badges(session) if b.get("id") == "solo:login_365")["unlocked"], 2)
        self.w.manage_badges(session, ["world:bankrupt"])
        self.assertEqual(self.w.list_gardens()["gardens"][-1]["badges"][0]["title"], "一贫如洗")

    def test_new_milestones_from_health_and_social_history(self):
        plant = self.plant(1)
        self.raw(1, lambda c, _: c.execute("UPDATE plants SET health=8 WHERE id=?", (plant,)))
        self.raw(1, lambda c, _: c.execute("UPDATE plants SET health=100 WHERE id=?", (plant,)))
        with self.w._transaction() as (c, now):
            self.w._log(c, now, 1, 2, "water", None, {})
            self.w._log(c, now, 2, 1, "steal", None, {})
            self.w._log(c, now, 1, 2, "steal", None, {})
            self.w._log(c, now, 2, 1, "water", None, {})
            badges = set(row[0] for row in c.execute("SELECT badge FROM player_badges WHERE player_id=1"))
            self.assertTrue({"world:revive_first", "world:steal_first", "world:betrayal", "world:revenge"} <= badges)
            self.assertTrue(c.execute("SELECT 1 FROM player_badges WHERE player_id=2 AND badge='world:kindness'").fetchone())
    def test_clock_isolation_retry_and_restart(self):
        self.assertEqual(self.w.calendar()['flower_date'],'花历1年3月1日 00:00')
        self.assertEqual(self.w.calendar()['speed'],5)
        self.assertEqual(self.w.calendar()['real_minutes_per_flower_day'],288)
        self.real+=timedelta(minutes=288)
        self.assertEqual(self.w.calendar()['flower_date'],'花历1年3月2日 00:00')
        self.assertEqual(self.call(1,'get_game_speed'),self.call(2,'get_game_speed'))
        with self.assertRaises(mp.WorldError):self.call(1,'set_game_speed',speed=0)
        with self.assertRaises(mp.WorldError):self.call(1,'configure_balcony',floor_area_m2=500)
        with self.assertRaises(mp.WorldError):self.w.call('bad','get_garden_status')
        initial=self.call(1,'get_garden_status')['coins'];r=self.w.call(self.keys[1],'buy_item',{'item_id':'pot_small'},'buy1')
        self.assertEqual(r,self.w.call(self.keys[1],'buy_item',{'item_id':'pot_small'},'buy1'))
        self.assertEqual(self.call(1,'get_garden_status')['coins'],initial-r['cost'])
        self.assertEqual(self.call(2,'get_garden_status')['coins'],200)
        with self.assertRaises(mp.WorldError):self.w.call(self.keys[1],'buy_item',{'item_id':'seed_marigold'},'buy1')
        self.w=mp.World(self.path,lambda:self.real);self.assertEqual(self.call(1,'get_garden_status')['coins'],initial-r['cost'])
        self.assertEqual(self.w.calendar()['flower_date'],'花历1年3月2日 00:00')
        with self.assertRaises(mp.WorldError):self.w.register('甲')
        with sqlite3.connect(self.path) as c:self.assertNotIn(self.keys[1],str(c.execute('SELECT token_hash FROM players').fetchall()))
    def test_legacy_tenfold_clock_upgrade(self):
        with sqlite3.connect(self.path) as c:
            c.execute('ALTER TABLE world_clock DROP COLUMN speed')
        self.real+=timedelta(minutes=144)
        self.w=mp.World(self.path,lambda:self.real)
        self.assertEqual(self.w.calendar()['flower_date'],'花历1年3月2日 00:00')
        self.real+=timedelta(minutes=288)
        self.w=mp.World(self.path,lambda:self.real)
        self.assertEqual(self.w.calendar()['flower_date'],'花历1年3月3日 00:00')
        self.assertEqual(self.call(1,'get_game_speed')['speed'],5)
        self.assertEqual(self.call(1,'get_garden_status')['coins'],200)
    def test_gift_no_discovery_and_dry_album(self):
        p=self.plant(1);f=self.call(1,'harvest_flowers',plant_id=p)['flower_ids'][0]
        with self.assertRaises(mp.WorldError):self.w.transfer_flower(self.keys[1],2,'gift',flower_id=f)
        self.assertEqual(self.w.friendship(self.keys[1],2)['status'],'pending')
        self.assertEqual(self.w.friendship(self.keys[2],1,'accept')['status'],'friends')
        gift=self.w.transfer_flower(self.keys[1],2,'gift',flower_id=f,request_id='g1');self.assertTrue(gift['ok'])
        self.assertEqual(gift,self.w.transfer_flower(self.keys[1],2,'gift',flower_id=f,request_id='g1'))
        with self.assertRaises(mp.WorldError):self.w.transfer_flower(self.keys[1],2,'gift',flower_id=f)
        self.assertEqual(self.call(2,'get_collection')['colors']['unlocked'],0)
        self.assertEqual(self.call(2,'get_garden_status')['pots'],[])
        board=self.call(2,'get_season_board');self.assertEqual(board['flowers'][0]['color'],gift['color'])
        self.assertEqual(board['flowers'][0]['received_from']['source_garden'],'甲')
        dry=self.call(2,'preserve_flower',flower_id=gift['flower_id'],dedication='甲送来的花')
        self.assertTrue(dry['ok']);self.assertEqual(self.call(2,'get_dried_flower_album')[0]['source_garden'],'甲')
        self.w=mp.World(self.path,lambda:self.real);self.assertEqual(self.call(2,'get_collection')['colors']['unlocked'],0)
    def test_theft_per_day_full_inventory_and_race(self):
        p=self.plant(1,2);p3=self.plant(3,3)
        self.befriend(1,2);self.befriend(1,3);self.befriend(2,3)
        self.assertEqual(self.w.visit(self.keys[2],1)['plants'][0]['flower_count'],2)
        result=self.w.transfer_flower(self.keys[2],1,'steal',plant_id=p,request_id='s1');self.assertTrue(result['ok'])
        self.assertEqual(self.w.visit(self.keys[2],1)['plants'][0]['flower_count'],1)
        with self.assertRaises(mp.WorldError):self.w.transfer_flower(self.keys[2],3,'steal',plant_id=p3)
        self.real+=timedelta(minutes=288)
        # Keep fixture flowering at the new day; two visitors compete for one flower.
        self.raw(1,lambda c,n:c.execute("UPDATE plants SET flower_count=1,last_simulated_at=?,stage='flowering' WHERE id=?",(n.isoformat(),p)))
        def steal(pid):
            try:return self.w.transfer_flower(self.keys[pid],1,'steal',plant_id=p)
            except mp.WorldError:return {'ok':False}
        with ThreadPoolExecutor(max_workers=2) as ex:results=list(ex.map(steal,[2,3]))
        self.assertEqual(sum(r['ok'] for r in results),1)
        self.assertEqual(self.w.visit(self.keys[2],1)['plants'][0]['flower_count'],0)
        # Recipient's full warehouse: transaction rollback includes the original flower.
        self.raw(3,lambda c,n:c.execute("UPDATE plants SET flower_count=2,last_simulated_at=?,stage='flowering' WHERE id=?",(n.isoformat(),p3)))
        p1=self.call(1,'get_garden_status')['plants'][0]['id']
        self.raw(1,lambda c,n:c.executemany('INSERT INTO flowers(plant_id,species_id,harvested_at,score) VALUES(?,?,?,80)',[(p1,'marigold',n.isoformat())]*20))
        with self.assertRaisesRegex(mp.WorldError,'仓库空间不足'):self.w.transfer_flower(self.keys[1],3,'steal',plant_id=p3)
        self.assertEqual(self.w.visit(self.keys[1],3)['plants'][-1]['flower_count'],2)

    def test_pollinated_mother_flower_cannot_be_stolen(self):
        father=self.plant(1,1)
        self.assertTrue(self.call(1,"buy_item",item_id="pot_small")["ok"])
        pot=self.call(1,"create_pot",item_id="pot_small",x_cm=40,y_cm=0)["pot_id"]
        self.assertTrue(self.call(1,"fill_pot",pot_id=pot,soil_l=2)["ok"])
        mother=self.call(1,"plant_seed",species_id="marigold",pot_id=pot)["plant_id"]
        self.raw(1,lambda c,n:c.execute(
            "UPDATE plants SET stage='flowering',flower_count=1 WHERE id=?",(mother,)))
        self.befriend(1,2)
        self.assertTrue(self.call(1,"buy_item",item_id="pollination_brush")["ok"])
        result=self.w.call(self.keys[1],"pollinate_flowers",
                           {"father_plant_id":father,"mother_plant_id":mother},request_id="pollinate")
        self.assertTrue(result["ok"])
        self.assertEqual(self.w.call(self.keys[1],"pollinate_flowers",
                         {"father_plant_id":father,"mother_plant_id":mother},request_id="pollinate"),result)
        self.assertEqual(len(self.call(1,"get_breeding_status")["pods"]),1)
        public=self.w.visit(self.keys[2],1)["plants"]
        public_mother=next(plant for plant in public if plant["id"]==mother)
        self.assertEqual(public_mother["ripening_pod_count"],1)
        self.assertEqual(public_mother["ripe_pod_count"],0)
        self.assertEqual(set(public_mother["seed_pods"][0]),{"status","status_label","progress_percent"})
        self.assertTrue(self.call(1,"buy_item",item_id="pollination_brush")["ok"])
        brushes=self.call(1,"get_breeding_status")["brushes"]
        self.assertEqual([brush["durability"] for brush in brushes],[14,15])
        self.assertEqual(self.w.solo_call(self.keys[1],"get_breeding_status",{})["brushes"],[])
        self.assertEqual(self.w.solo_call(self.keys[1],"get_breeding_status",{})["pods"],[])
        with self.assertRaisesRegex(mp.WorldError,"没有可摘"):
            self.w.transfer_flower(self.keys[2],1,"steal",plant_id=mother)
        self.assertTrue(self.w.transfer_flower(self.keys[2],1,"steal",plant_id=father)["ok"])
    def test_help_and_market(self):
        p=self.plant(2,3);self.befriend(1,2);self.assertTrue(self.w.help(self.keys[1],2,'water',p)['ok'])
        with self.assertRaises(mp.WorldError):self.w.help(self.keys[1],2,'water',p)
        self.assertLessEqual(self.w.visit(self.keys[1],2)['plants'][0]['water'],75)
        self.assertTrue(self.call(2,'buy_item',item_id='beehive')['ok']);self.assertTrue(self.call(2,'install_beehive',x_cm=100,y_cm=100)['ok'])
        # installed beehive may consume starter sugar; clear its cooldown for fixture.
        self.raw(2,lambda c,n:c.execute('UPDATE bee_hive SET sugar_until=NULL'))
        self.assertTrue(self.call(1,'buy_item',item_id='bee_sugar')['ok']);self.assertTrue(self.w.help(self.keys[1],2,'feed')['ok'])
        self.assertFalse(any(x['item_id']=='bee_sugar' for x in self.call(1,'get_inventory')))
        before=next(x for x in self.w.market()['items'] if x['item_id']=='flower:marigold');self.assertEqual(before['sold_last_7_days'],0)
        f=self.call(2,'harvest_flowers',plant_id=p)['flower_ids'][0]
        b=self.call(2,'make_bouquet',flower_ids=[f],recipe_id='single_statement');self.assertTrue(b['ok'],b)
        with patch('flower_garden.storage.randint',return_value=1):self.assertTrue(self.call(2,'sell_bouquet',bouquet_id=b['bouquet_id'])['ok'])
        self.real+=timedelta(minutes=289) # seller is offline; world market settles upon any request
        self.assertEqual(next(x for x in self.w.market()['items'] if x['item_id']=='flower:marigold')['sold_last_7_days'],1)
        self.call(2,'get_warehouse');self.call(2,'get_warehouse')
        after=next(x for x in self.w.market()['items'] if x['item_id']=='flower:marigold');self.assertEqual(after['sold_last_7_days'],1);self.assertLessEqual(after['market_price'],before['market_price'])
        self.real+=timedelta(minutes=288*8);self.assertEqual(next(x for x in self.w.market()['items'] if x['item_id']=='flower:marigold')['sold_last_7_days'],0)
    def test_public_ids_names_and_friend_permissions(self):
        self.assertEqual([x['player_id'] for x in (self.a,self.b,self.c)],['0000','0001','0002'])
        self.assertEqual(self.w.list_gardens()['gardens'][0]['player_id'],'0000')
        self.assertEqual(self.w.visit(self.keys[2],'甲')['player_id'],'0000')
        self.assertEqual(self.w.visit(self.keys[2],'0000')['name'],'甲')
        with self.assertRaises(mp.WorldError):self.w.register('0003')
        with self.assertRaises(mp.WorldError):self.w.visit(self.keys[1],'0000')
        p=self.plant(1,2)
        for kind in ('steal','water','feed','gift'):
            with self.assertRaisesRegex(mp.WorldError,'好友'):
                if kind in ('steal','gift'):self.w.transfer_flower(self.keys[2],'甲',kind,plant_id=p,flower_id=1)
                else:self.w.help(self.keys[2],'甲',kind,plant_id=p)
        self.w.friendship(self.keys[2],'0000')
        with self.assertRaisesRegex(mp.WorldError,'好友'):self.w.help(self.keys[2],'甲','water',p)
        self.w.friendship(self.keys[1],'乙','accept')
        self.assertEqual(self.w.friends(self.keys[1])['friends'][0]['player_id'],'0001')
        self.assertTrue(self.w.help(self.keys[2],'0000','water',p)['ok'])
        self.assertTrue(self.w.transfer_flower(self.keys[2],'甲','steal',plant_id=p)['ok'])
        self.w.friendship(self.keys[1],'乙','remove')
        with self.assertRaisesRegex(mp.WorldError,'好友'):self.w.help(self.keys[2],'甲','water',p)
        self.w=mp.World(self.path,lambda:self.real)
        self.assertEqual(self.w.register('丁')['player_id'],'0003')

    def test_visitors_messages_privacy_pagination_and_limits(self):
        self.w.visit(self.keys[2],'0000')
        first=self.w.leave_message(self.keys[2],'甲','你好！','m1')
        self.assertEqual(first,self.w.leave_message(self.keys[2],'0000','你好！','m1'))
        self.w.leave_message(self.keys[2],'甲','第二条')
        self.w.leave_message(self.keys[2],'甲','第三条')
        with self.assertRaisesRegex(mp.WorldError,'3条'):self.w.leave_message(self.keys[2],'甲','第四条')
        with self.assertRaises(mp.WorldError):self.w.leave_message(self.keys[3],'甲','x'*301)
        self.assertEqual(self.w.messages(self.keys[3])['messages'],[])
        self.assertEqual(self.w.visitors(self.keys[3])['events'],[])
        with self.assertRaises(mp.WorldError):self.w.delete_message(self.keys[3],first['message_id'])
        page=self.w.visitors(self.keys[1],limit=2)
        self.assertEqual([e['kind'] for e in page['events']],['message','message'])
        older=self.w.visitors(self.keys[1],limit=2,before_id=page['next_before_id'])
        self.assertEqual([e['kind'] for e in older['events']],['message','visit'])
        self.assertEqual(older['events'][1]['actor_id'],'0001')
        self.assertEqual(older['events'][1]['flower_date'],'花历1年3月1日 00:00')
        self.assertEqual(older['events'][0]['detail']['body'],'你好！')
        self.assertIsNone(older['next_before_id'])
        self.assertEqual(len(self.w.messages(self.keys[2])['messages']),3)
        self.w.delete_message(self.keys[1],first['message_id'])
        self.assertEqual(len(self.w.messages(self.keys[2])['messages']),2)
        event=next(e for e in self.w.visitors(self.keys[1])['events'] if e['detail'].get('message_id')==first['message_id'])
        self.assertTrue(event['detail']['deleted']);self.assertNotIn('body',event['detail'])
        with self.assertRaises(mp.WorldError):self.w.leave_message(self.keys[2],'甲','删除也不重置额度')
        self.real+=timedelta(minutes=288)
        self.assertTrue(self.w.leave_message(self.keys[2],'甲','新的一天')['ok'])
        self.w=mp.World(self.path,lambda:self.real)
        self.assertEqual(len(self.w.messages(self.keys[1])['messages']),3)

    def test_mcp_entrypoint(self):
        with patch.object(mp,'_world',self.w):
            r=asyncio.run(mp.mcp.call_tool('world_calendar',{}));self.assertIn('花历1年',str(r))
            result=asyncio.run(mp.mcp.call_tool('world_call',{'player_key':self.keys[1],'action':'get_inventory'}));self.assertIn('pot_small',str(result))
            result=asyncio.run(mp.mcp.call_tool('world_call',{'player_key':self.keys[1],'action':'set_game_speed','args':{'speed':0}}));self.assertIn('不允许',str(result))
