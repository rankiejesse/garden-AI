"""Browser acceptance against a real local server and isolated garden database."""
import os
import socket
import threading
from datetime import timedelta
from uuid import uuid4
from contextlib import closing
from unittest.mock import patch

import pytest

playwright = pytest.importorskip("playwright.sync_api")
import uvicorn
from PIL import Image

from flower_garden import multiplayer as mp


@pytest.fixture
def live_garden(tmp_path):
    world = mp.World(tmp_path/"browser.sqlite3")
    with closing(socket.socket()) as listener:
        listener.bind(("127.0.0.1",0))
        listener.listen()
        port = listener.getsockname()[1]
        with patch.object(mp,"_world",world), patch.object(mp.mcp,"_session_manager",None):
            app = mp.mcp.streamable_http_app()
            server = uvicorn.Server(uvicorn.Config(app,log_level="error"))
            worker = threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
            worker.start()
            yield f"http://127.0.0.1:{port}",world
            server.should_exit = True
            worker.join(timeout=8)


@pytest.mark.parametrize("path", ["/", "/solo"])
def test_ai_dashboard_refreshes_pending_badges_only_in_foreground(live_garden, path):
    base, world = live_garden
    session, key, recipient = world.open_browser_account("看板小机", "example-password")
    world.browser_garden_view(session,"classic")
    world.read_announcements(key,limit=50)
    sender = world.register("新邻居")
    with playwright.sync_playwright() as run:
        browser = run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session", "value":session, "url":base}])
        page.clock.install()
        page.goto(base+path)
        page.locator('#garden[data-theme=classic] .scene').wait_for()
        page.locator('.tabs').get_by_role('button',name='商店').click()
        page.locator('#garden[data-page=shop]').wait_for()
        world.call(key, "get_garden_status")
        with world._transaction() as (connection, _):
            connection.execute("UPDATE world_market_activity SET seen='2020-01-01T00:00:00'")
        world.friendship(sender["player_key"], recipient)
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "passive=1" in request.url else None)
        page.evaluate("""() => {
          Object.defineProperty(document,'hidden',{configurable:true,value:true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        page.clock.fast_forward(196000)
        assert requests == []
        with page.expect_response(lambda response: "passive=1" in response.url) as sync:
            page.evaluate("""() => {
              Object.defineProperty(document,'hidden',{configurable:true,value:false});
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
        assert sync.value.json()["changes"]["pending_friend_requests"]==1
        page.locator('[data-open-notices] .count-badge:text-is("1")').wait_for()
        assert len(requests) == 1
        assert page.locator("#garden").get_attribute("data-page")=="shop"
        with world._transaction() as (connection, _):
            assert connection.execute("SELECT seen FROM world_market_activity").fetchone()["seen"] == "2020-01-01T00:00:00"
        assert not world.call(key, "get_garden_status")["pending"]["items"][0]["read"]
        browser.close()


@pytest.mark.parametrize("human", [False, True])
def test_themes_keep_entries_across_both_balconies(live_garden, human):
    base,world=live_garden
    session,_,_=world.open_browser_account("主题检查","example-password",human=human)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base)
        page.locator("#garden[data-theme=modern] .scene").wait_for()
        page.get_by_role("button",name="设置").tap()
        page.get_by_role("button",name="简约",exact=True).tap()
        page.locator("#garden[data-theme=classic]").wait_for()
        page.get_by_role("button",name="关闭",exact=True).tap()
        for mode, path in (("world","/"),("solo","/solo")):
            page.goto(base+path)
            root=page.locator("#garden")
            page.locator("#garden[data-theme=classic] .scene").wait_for()
            assert root.get_attribute("data-mode")==mode
            assert bool(page.get_by_role("button",name="摆放物品").count())==human
            navigation=page.locator(".tabs")
            labels=["商店","背包","收藏"]+(["邻居"] if mode=="world" else [])
            for label in labels:
                navigation.get_by_role("button",name=label).tap()
            navigation.get_by_role("button",name="阳台").tap()
        page.get_by_role("button",name="设置").tap()
        page.get_by_role("button",name="花间",exact=True).tap()
        page.locator("#garden[data-theme=modern]").wait_for()
        assert world.browser_garden_view(session)=="modern"
        browser.close()


def test_bouquet_picker_opens_unavailable_recipes_and_filters_stems(live_garden):
    base,world=live_garden
    session,_,_=world.open_browser_account("花束配方验收","example-password",human=True)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        def scene(route):
            response=route.fetch()
            data=response.json()
            data.get("changes",data)["flowers"]=[dict(id=i,species_id="daisy",name="雏菊",score=90,color="淡粉") for i in range(1,4)]+[
                dict(id=4,species_id="daisy",name="白雏菊",score=90,color="白色")]
            route.fulfill(response=response,json=data)
        page.route("**/garden-api/scene?*",scene)
        page.goto(base+"/garden")
        page.get_by_role("button",name="花展与订单",exact=True).click()
        workshop=page.get_by_role("dialog")
        assert workshop.get_by_role("heading",name="花展与订单",exact=True).is_visible()
        assert workshop.get_by_role("button",name="制作花束",exact=True).count()==0
        assert workshop.get_by_role("button",name="杂交育种",exact=True).count()==0
        workshop.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("button",name="制作花束").click()
        rose=page.locator("dialog .card").filter(has_text="经典玫瑰")
        assert rose.get_by_role("button",name="选花材").is_enabled()
        assert rose.locator("button.prospective-action").count()==1
        assert "主花材至少需要一种" not in rose.inner_text()
        rose.get_by_role("button",name="选花材").click()
        assert page.get_by_text("主花材至少需要一种",exact=False).is_visible()
        assert page.get_by_role("checkbox").count()==0
        page.get_by_role("button",name="返回配方").click()
        pink=page.locator("dialog .card").filter(has_text="粉色云朵")
        assert pink.locator("button.primary").count()==1
        pink.get_by_role("button",name="选花材").click()
        assert page.get_by_text("可用花色：粉红、淡粉、粉色、珊瑚粉",exact=True).is_visible()
        assert page.get_by_role("checkbox").count()==3
        assert page.get_by_text("白雏菊",exact=False).count()==0
        browser.close()


@pytest.mark.parametrize("human",[True,False])
def test_web_push_settings_show_device_test_result(live_garden,human):
    base,world=live_garden
    session,_,_=world.open_browser_account("推送测试园丁","example-password",human=human)
    endpoint="https://fcm.googleapis.com/test-device"
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.add_init_script("""(() => {
          Object.defineProperty(Notification,'permission',{value:'granted'});
          Object.defineProperty(navigator,'serviceWorker',{value:{register:async()=>({
            active:true,pushManager:{getSubscription:async()=>({endpoint:'https://fcm.googleapis.com/test-device'})}
          })}});
        })()""")
        commands=[]
        def push_api(route):
            request=route.request
            if request.method=="GET":
                route.fulfill(json={"ok":True,"public_key":"AA","devices":1,"categories":{"message":"私人留言"}})
            else:
                args=request.post_data_json
                commands.append(args["command"])
                assert args["endpoint"]==endpoint
                result=({"registered":True,"categories":["message"],"provider":"fcm.googleapis.com"}
                        if args["command"]=="status" else {"result":"ConnectTimeout","expired":False})
                route.fulfill(json={"ok":True,**result})
        page.route("**/garden-api/push?*",push_api)
        page.goto(base+"/garden")
        page.get_by_role("button",name="设置").click()
        page.get_by_role("button",name="浏览器推送").click()
        page.get_by_text("阳台留言推送已开启",exact=False).wait_for()
        page.get_by_role("button",name="发送测试推送").click()
        page.get_by_text("服务器连接推送服务超时或失败",exact=False).wait_for()
        assert commands==["status","test"]
        browser.close()


def test_collection_tab_does_not_expand_mobile_viewport(live_garden):
    base,world=live_garden
    session,_,_=world.open_browser_account("收藏园丁","example-password",human=True)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":360,"height":740},is_mobile=True,has_touch=True)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        def album_snapshot(route):
            response=route.fetch()
            scene=response.json()
            scene.get("changes",scene)["art"]=[{"id":number,"album":1,"title":"UnbrokenSketchTitle"*8,"note":""}
                          for number in range(1,26)]
            route.fulfill(response=response,json=scene)
        page.route("**/garden-api/scene?*",album_snapshot)
        page.goto(base+"/garden")
        page.get_by_role("button",name="背包",exact=True).tap()
        before=page.evaluate("({width:document.documentElement.clientWidth,scale:visualViewport.scale})")
        page.get_by_role("button",name="收藏",exact=True).tap()
        page.get_by_role("heading",name="收藏",exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth")==before["width"]
        assert page.evaluate("visualViewport.scale")==pytest.approx(before["scale"],rel=.01)
        strip=page.locator(".art-strip").first
        assert strip.evaluate("(el) => el.scrollWidth > el.clientWidth")
        browser.close()


def test_mobile_pollination_harvest_and_sowing(live_garden, tmp_path):
    from flower_garden import db

    base, world = live_garden
    session, _, pid = world.open_browser_account("育种园丁", "example-password", human=True)
    owner = int(pid)+1
    def action(name, **args):
        result = world.human_action(session, "world", name, args, uuid4().hex)
        assert result["ok"], result
        return result

    action("buy_item", item_id="pot_medium")
    pot = action("create_pot", item_id="pot_medium", x_cm=40, y_cm=40)["pot_id"]
    action("buy_item", item_id="soil_basic", quantity=8)
    action("fill_pot", pot_id=pot, soil_l=8)
    action("buy_item", item_id="seed_marigold", quantity=2)
    for _ in range(2):
        action("plant_seed", species_id="marigold", pot_id=pot)
    action("buy_item", item_id="pollination_brush")
    with world._transaction() as (conn, now):
        path = world._load(conn, now, owner, tmp_path)
        with db.using_database(path), db.connect() as local:
            local.execute("UPDATE plants SET stage='flowering', flower_count=1")
        world._save(conn, owner, path)
    with playwright.sync_playwright() as run:
        browser = run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True, has_touch=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session", "value":session,"url":base}])
        page.goto(base+"/garden")
        page.locator('.plot-object.pot [title="可采收鲜花"]').wait_for()
        page.get_by_role("button",name="杂交育种",exact=True).tap()
        page.get_by_text("剩余耐久（按使用顺序） · 15",exact=True).wait_for()
        page.get_by_role("button",name="人工授粉",exact=True).tap()
        page.get_by_role("button",name="选为母本",exact=True).last.tap()
        page.get_by_label("选择父本").select_option(index=1)
        page.locator("dialog button[type=submit]").tap()
        page.get_by_role("button",name="确认授粉",exact=True).tap()
        page.get_by_text("结籽中",exact=False).wait_for()
        page.get_by_text("剩余耐久（按使用顺序） · 14",exact=True).wait_for()
        saved = world.human_scene(session,"world")["breeding"]["pods"][0]
        assert saved["mother_id"] != saved["father_id"]
        clock = world.real_clock
        world.real_clock = lambda: clock()+timedelta(days=2)
        page.reload()
        page.locator('.plot-object.pot .harvest-ready[title*="杂交种子"]').wait_for()
        page.get_by_role("button",name="杂交育种",exact=True).tap()
        page.get_by_role("button",name="采收杂交种子",exact=True).tap()
        page.locator("dialog button[type=submit]").tap()
        page.get_by_role("button",name="打开背包",exact=True).wait_for()
        page.get_by_role("button",name="关闭",exact=True).tap()
        page.locator(".plot-object.pot").tap()
        page.get_by_role("button",name="播种",exact=True).tap()
        seed=page.locator('dialog select option[value^="hybrid:"]').first.get_attribute("value")
        page.get_by_label("选择种子或种苗").select_option(seed)
        page.locator("dialog button[type=submit]").tap()
        page.get_by_role("button",name="查看植株",exact=True).last.tap()
        page.get_by_text("不可再次授粉、结籽或无性繁殖",exact=False).wait_for()
        browser.close()


def test_mobile_funds_statement_shows_sales_and_expenses(live_garden):
    base,world=live_garden
    session,_,_=world.open_browser_account("查账园丁","example-password",human=True)
    def action(name,**args):
        result=world.human_action(session,"world",name,args,uuid4().hex)
        assert result["ok"],result
        return result
    action("buy_item",item_id="pot_small")
    with world._transaction() as (conn,now):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from flower_garden import db, server
        with TemporaryDirectory() as folder:
            path=world._load(conn,now,1,Path(folder))
            with world._using(conn,now,path),db.connect() as local:
                server.ledger(local,"fungus_sale","出售观赏菌菇 · 回归测试",7.5)
            world._save(conn,1,path)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.get_by_role("button",name="流水",exact=True).tap()
        page.get_by_text("出售观赏菌菇 · 回归测试",exact=False).wait_for()
        assert page.get_by_role("button",name="出售收入",exact=True).count()==0
        page.get_by_role("button",name="收入",exact=True).tap()
        page.locator('dialog button[aria-current="page"]').filter(has_text="收入").wait_for()
        page.get_by_text("出售观赏菌菇 · 回归测试",exact=False).wait_for()
        page.get_by_role("button",name="支出",exact=True).tap()
        page.locator('dialog button[aria-current="page"]').filter(has_text="支出").wait_for()
        page.get_by_text("购买 小型塑料盆",exact=False).wait_for()
        assert page.get_by_text("出售观赏菌菇 · 回归测试",exact=False).count()==0
        browser.close()


def test_mobile_player_seed_market_buys_into_hybrid_bag(live_garden,tmp_path):
    from test_professional_breeding import seed

    base,world=live_garden
    seller=world.register("育种卖家")["player_key"]
    session,_,_=world.open_browser_account("买种园丁","example-password",human=True)
    identifier=seed(world,1,tmp_path)
    inspected=world.call(seller,"inspect_hybrid_seed",{"seed_id":identifier})
    entry=inspected["seed"]["cultivar"]["id"]
    assert world.call(seller,"name_registered_cultivar",{"cultivar_id":entry,"name":"金秋小径"})["ok"]
    assert world.seed_market(seller,"list",seed_id=identifier,price=20)["ok"]
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.get_by_role("button",name="商店",exact=True).tap()
        page.get_by_role("button",name="玩家种子市场",exact=True).tap()
        page.get_by_role("heading",name="金秋小径",exact=True).wait_for()
        assert "万寿菊 · 摊主 育种卖家" in page.locator(".seed-stall").inner_text()
        assert page.get_by_label("排序").input_value()=="newest"
        page.get_by_label("花型").select_option(label="单瓣")
        page.locator(".seed-filters:not([inert])").wait_for()
        assert page.get_by_label("花型").input_value()=="单瓣"
        page.get_by_label("稀有度").select_option(label="仅稀有花色")
        page.locator(".seed-filters:not([inert])").wait_for()
        assert page.locator(".seed-stall .rare-seed-label").inner_text()=="稀有花色"
        page.locator(".seed-stall").get_by_role("button",name="购买",exact=True).tap()
        page.locator("dialog button[type=submit]").tap()
        page.get_by_role("button",name="确认购买",exact=True).tap()
        page.get_by_text("没有符合条件的种子。",exact=True).wait_for()
        page.get_by_role("button",name="关闭",exact=True).tap()
        page.get_by_role("button",name="背包",exact=True).tap()
        page.get_by_role("button",name="杂交种子",exact=True).tap()
        page.get_by_role("heading",name="金秋小径",exact=True).wait_for()
        assert page.get_by_text("F1 不可育 · 已检测",exact=True).is_visible()
        assert page.locator(".card").filter(has_text="金秋小径").locator(".rare-seed-label").inner_text()=="稀有花色"
        page.get_by_role("button",name="上架",exact=True).tap()
        assert page.locator("dialog .rare-seed-label").inner_text()=="稀有花色"
        for item,quantity in (("seedling_tray",1),("soil_seedling",1.5)):
            assert world.human_action(session,"world","buy_item",{"item_id":item,"quantity":quantity},uuid4().hex)["ok"]
        tray=world.human_action(session,"world","create_seedling_tray",{},uuid4().hex)["tray_id"]
        assert world.human_action(session,"world","fill_seedling_tray",{"tray_id":tray,"soil_l":1.5},uuid4().hex)["ok"]
        page.reload()
        page.get_by_role("button",name="背包",exact=True).tap()
        page.get_by_role("button",name="杂交种子",exact=True).tap()
        page.get_by_role("button",name="用育苗盘播种",exact=True).tap()
        page.locator(".tray").get_by_role("button",name="1",exact=True).tap()
        assert page.get_by_label("种子").input_value().startswith("hybrid:")
        page.locator("dialog form [type=submit]").tap()
        page.locator(".tray").get_by_role("button",name="🌱 1",exact=False).wait_for()
        assert world.human_scene(session,"world")["seedlings"][0]["sterile"]
        browser.close()


def test_handbook_opens_as_scrollable_notes(live_garden):
    base, world = live_garden
    session, _, _ = world.open_browser_account("翻手册的园丁", "example-password", human=True)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":360,"height":640},is_mobile=True,has_touch=True)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.get_by_role("button",name="园丁手册").click()
        book=page.get_by_role("region",name="园丁手册分类")
        book.get_by_text("植物养护",exact=True).click()
        book.get_by_text("土壤水分超过85%",exact=False).wait_for()
        assert book.evaluate("(node) => node.scrollHeight > node.clientHeight")
        book.get_by_text("换不同科",exact=False).wait_for()
        assert book.locator("details[open]").count()==1
        page.get_by_role("searchbox",name="搜索手册").fill("菌菇污染")
        book.get_by_text("菌包污染、成熟与错过采收",exact=True).wait_for()
        assert not book.get_by_text("植物养护",exact=True).is_visible()
        browser.close()


def test_friend_request_badges_survive_read_until_handled(live_garden):
    base, world = live_garden
    _, _, recipient = world.open_browser_account("阳台主人", "example-password", human=True)
    sender = world.register("等候中的邻居")
    world.friendship(sender["player_key"], recipient)
    with playwright.sync_playwright() as run:
        browser = run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True)
        page.set_default_timeout(9000)
        page.goto(base+"/")
        page.locator("#name").fill("阳台主人")
        page.locator("#password").fill("example-password")
        page.get_by_role("button", name="登录", exact=True).click()
        page.goto(base+"/garden")
        page.get_by_role("button", name="邻居 待处理 1").wait_for()
        page.evaluate("window.remainsOpen = 'same-document'")
        page.locator(".top-notification").click()
        page.get_by_text("等候中的邻居", exact=True).wait_for()
        page.get_by_role("dialog").get_by_role("button",name="返回阳台",exact=False).click()
        assert page.evaluate("window.remainsOpen") == "same-document"
        page.get_by_role("button", name="邻居 待处理 1").wait_for()
        page.locator(".top-notification").click()
        page.get_by_role("button", name="拒绝申请").click()
        page.get_by_text("没有待处理的好友申请。").wait_for()
        page.get_by_role("dialog").get_by_role("button",name="返回阳台",exact=False).click()
        assert page.evaluate("window.remainsOpen") == "same-document"
        page.get_by_role("button", name="邻居", exact=True).wait_for()
        assert "待处理" not in page.get_by_role("link", name="通知").inner_text()
        browser.close()


def test_human_apiary_shows_rate_and_recalculates_after_wish(live_garden,tmp_path):
    from flower_garden import db

    base, world = live_garden
    session, _, pid = world.open_browser_account("观蜂园丁", "example-password", human=True)
    with world._transaction() as (connection, now):
        path = world._load(connection, now, int(pid)+1, tmp_path)
        with db.using_database(path), db.connect() as local:
            local.execute("UPDATE account SET coins=1000")
        world._save(connection, int(pid)+1, path)

    def action(name, **args):
        result=world.human_action(session, "world", name, args, None)
        assert result["ok"], result
        return result

    flowers=[]
    for x in (0, 25):
        action("buy_item", item_id="pot_small")
        pot=action("create_pot", item_id="pot_small", x_cm=x, y_cm=0)["pot_id"]
        action("buy_item", item_id="soil_basic", quantity=2)
        action("fill_pot", pot_id=pot, soil_l=2)
        action("buy_item", item_id="seed_marigold")
        flowers.append(action("plant_seed", species_id="marigold", pot_id=pot)["plant_id"])
    with world._transaction() as (connection, now):
        path=world._load(connection, now, int(pid)+1, tmp_path)
        with db.using_database(path), db.connect() as local:
            local.execute("UPDATE plants SET stage='flowering',flower_count=9,age_hours=240 WHERE id=?", (flowers[0],))
            local.execute("INSERT OR REPLACE INTO bee_stock(id,raised_bees,wild_bees) VALUES(1,8,20)")
        world._save(connection, int(pid)+1, path)
    action("buy_item", item_id="beehive")
    action("install_beehive", x_cm=70, y_cm=0)
    action("buy_item", item_id="bee_sugar", quantity=2)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.get_by_role("button",name="设备",exact=True).click()
        page.get_by_text("产蜜 1.8 倍",exact=False).wait_for()
        page.get_by_text("下一罐约",exact=False).wait_for()
        from flower_garden import bees
        with patch.object(bees,"capture_roll",return_value=True), patch.object(bees,"capture_queen_roll",return_value=False):
            page.get_by_role("button",name="捕捉蜜蜂",exact=True).click()
            page.get_by_role("button",name="捕捉蜜蜂",exact=True).click()
            page.get_by_role("heading",name="成功捕获一只工蜂").wait_for()
        page.get_by_text("野生工蜂 · +1 只",exact=True).wait_for()
        page.get_by_text("下次可捕蜂",exact=False).wait_for()
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("button",name="设备",exact=True).click()
        page.get_by_role("button",name="喂蜜蜂",exact=True).click()
        page.get_by_label("份数").fill("2")
        page.get_by_role("button",name="喂蜜蜂",exact=True).click()
        page.get_by_text("养蜂糖还剩 240 花历小时",exact=False).wait_for()
        page.get_by_role("button",name="许愿",exact=True).click()
        page.get_by_label("未开花植株").select_option(str(flowers[1]))
        page.get_by_role("button",name="查看花色代号").click()
        page.get_by_label("花色代号").select_option("1")
        page.get_by_role("button",name="向蜜蜂许愿",exact=True).click()
        page.get_by_text("产蜜 1.7 倍",exact=False).wait_for()
        assert world.human_scene(session,"world")["bees"]["raised_bees"]==7
        with world._transaction() as (connection, now):
            path=world._load(connection, now, int(pid)+1, tmp_path)
            with db.using_database(path), db.connect() as local:
                local.execute("UPDATE plants SET flower_count=0")
            world._save(connection, int(pid)+1, path)
        page.reload()
        page.get_by_role("button",name="设备",exact=True).click()
        page.get_by_text("当前断蜜",exact=False).wait_for()
        page.get_by_role("button",name="查看手册").click()
        page.get_by_text("蜂群断粮、离开与重建",exact=True).wait_for()
        browser.close()


def test_passive_refresh_updates_without_closing_dialog_or_touching_presence(live_garden):
    base, world = live_garden
    with playwright.sync_playwright() as run:
        browser = run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME") or None)
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True)
        page.set_default_timeout(9000)
        page.clock.install()
        page.goto(base+"/register")
        page.locator("#name").fill("刷新园丁")
        page.locator("#password").fill("example-password")
        page.locator('[name="human"]').check()
        page.get_by_role("button", name="注册并领取编号").click()
        page.get_by_role("link", name="进入阳台").click()
        page.get_by_role("heading", name="我的阳台").wait_for()
        with world._transaction() as (connection, _):
            connection.execute("UPDATE world_market_activity SET seen='2020-01-01T00:00:00'")
        page.get_by_role("button", name="设置").click()
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "passive=1" in request.url else None)
        page.clock.fast_forward(196000)
        assert page.locator("dialog").is_visible()
        assert requests == []
        page.get_by_role("button", name="关闭", exact=True).click()
        def change_snapshot(route):
            response = route.fetch()
            assert response.ok
            snapshot = response.json()
            snapshot.get("changes",snapshot)["coins"] = 4321
            route.fulfill(response=response, json=snapshot)
        page.route("**/garden-api/scene?*passive=1*", change_snapshot)
        page.evaluate("""() => {
            Object.defineProperty(document,'hidden',{configurable:true,value:true});
            document.dispatchEvent(new Event('visibilitychange'));
            window.refreshSentinel=true;
        }""")
        page.clock.fast_forward(196000)
        assert requests == []
        page.evaluate("""() => {
            delete document.hidden;
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        page.get_by_text("花币 4,321", exact=True).wait_for()
        assert len(requests) == 1
        assert page.evaluate("window.refreshSentinel")
        assert "上次同步" in page.locator("[data-sync-status]").inner_text()
        with page.expect_request(lambda request: "passive=1" in request.url):
            page.clock.fast_forward(196000)
        with world._transaction() as (connection, _):
            assert connection.execute("SELECT seen FROM world_market_activity").fetchone()["seen"] == "2020-01-01T00:00:00"
        browser.close()


def test_phone_can_plant_buy_upload_and_mount(live_garden,tmp_path):
    base, world = live_garden
    image = tmp_path/"garden.jpg"
    Image.new("RGB",(1300,750),"seagreen").save(image)
    with playwright.sync_playwright() as run:
        chrome = os.getenv("GARDEN_TEST_CHROME")
        browser = run.chromium.launch(executable_path=chrome or None)
        page = browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(base+"/register")
        page.locator("#name").fill("手机园丁")
        page.locator("#password").fill("example-password")
        page.locator('[name="human"]').check()
        page.get_by_role("button",name="注册并领取编号").click()
        page.get_by_role("link",name="进入阳台").click()
        page.get_by_role("heading",name="我的阳台").wait_for()
        page.get_by_role("button",name="黄金钟",exact=True).click()
        page.get_by_role("heading",name="钟下留言").wait_for()
        page.get_by_role("button",name="写留言").click()
        page.locator("dialog textarea").fill("等花开")
        page.get_by_role("button",name="钟下留言",exact=True).click()
        page.get_by_text("等花开",exact=False).wait_for()
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("button",name="流水",exact=True).click()
        page.get_by_role("heading",name="交易流水").wait_for()
        page.get_by_role("button",name="关闭",exact=True).click()
        counts = page.locator(".social-counts")
        assert counts.inner_text() == "全服园丁 1 位 · 好友 0 位"
        assert counts.evaluate("el => getComputedStyle(el).fontSize") == "12px"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("button",name="商店",exact=True).click()
        page.get_by_role("button",name="种子与种苗",exact=True).click()
        filters=page.locator('[aria-label="生命周期筛选"]')
        filters.get_by_role("button",name="多年生",exact=True).click()
        page.get_by_role("heading",name="月季扦插苗",exact=False).first.wait_for()
        assert not page.get_by_role("heading",name="万寿菊种子",exact=False).is_visible()
        filters.get_by_role("button",name="一年生",exact=True).click()
        card=page.locator(".card").filter(has=page.get_by_role("heading",name="万寿菊种子",exact=False))
        card.get_by_text("寿命 27 花历日",exact=False).wait_for()
        page.locator('[data-scroll-key="shop-filters"]').get_by_role("button",name="全部",exact=True).click()
        for product in ("小型塑料盆","通用营养土","万寿菊种子"):
            item=page.locator(".card").filter(has_text=product).first
            item.get_by_role("button",name="查看并购买").click()
            if product == "万寿菊种子":
                sheet = page.locator("dialog")
                sheet.get_by_text("理想条件下，首次开花约需 10 花历日").wait_for()
                sheet.get_by_text("保持 5 倍时约现实 2 天", exact=False).wait_for()
                sheet.get_by_text("花苞期", exact=False).wait_for()
            if product=="通用营养土":
                page.locator("dialog [name=quantity]").fill("2")
            page.get_by_role("button",name="核对购买").click()
            page.get_by_role("button",name="确认购买").click()
            page.get_by_role("heading",name="已放进背包").wait_for()
            page.get_by_role("button",name="继续购物").click()
        page.get_by_role("button",name="阳台",exact=True).click()
        page.get_by_role("button",name="摆放物品").click()
        page.get_by_role("button",name="小型塑料盆（2L）").click()
        page.locator("dialog .plot").tap(position={"x":80,"y":80})
        page.get_by_role("button",name="放在这里").click()
        page.get_by_role("button",name="花盆 1").wait_for()
        page.get_by_role("button",name="花盆 1").click()
        page.get_by_role("button",name="填土",exact=True).click()
        page.get_by_role("button",name="填土",exact=True).click()
        page.get_by_role("button",name="收起花盆").click()
        page.get_by_role("button",name="收起花盆",exact=True).click()
        page.get_by_role("button",name="花盆 1",exact=True).wait_for(state="hidden")
        page.get_by_role("button",name="背包",exact=True).click()
        page.get_by_role("button",name="重新摆放").click()
        plot = page.locator("dialog .placement-plot")
        plot.scroll_into_view_if_needed()
        rect = plot.bounding_box()
        page.mouse.move(rect["x"]+40,rect["y"]+45)
        page.mouse.down()
        page.mouse.move(rect["x"]+105,rect["y"]+100,steps=6)
        page.mouse.up()
        page.get_by_text("位置可用",exact=True).wait_for()
        page.get_by_role("button",name="放在这里").click()
        page.get_by_role("button",name="阳台",exact=True).click()
        page.get_by_role("button",name="花盆 1",exact=True).click()
        page.get_by_role("button",name="播种",exact=True).click()
        page.locator("dialog [name=seed]").select_option("marigold")
        assert "余 " in page.locator("dialog [name=seed] option:checked").inner_text()
        page.get_by_role("button",name="播种",exact=True).click()
        page.get_by_role("button",name="查看植株").click()
        page.get_by_role("button",name="浇水",exact=True).click()
        page.get_by_role("button",name="给 万寿菊 浇水").click()
        page.get_by_role("heading",name="万寿菊",exact=True).wait_for()
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("button",name="收藏",exact=True).click()
        page.get_by_role("button",name="上传照片").click()
        page.locator("dialog input[type=file]").set_input_files(str(image))
        page.locator("dialog [name=title]").fill("阳台第一天")
        page.get_by_role("button",name="保存到画册").click()
        thumbnail=page.get_by_role("button",name="阳台第一天")
        thumbnail.locator("img[src^='data:image/webp']").wait_for()
        thumbnail.click()
        page.get_by_role("button",name="装裱",exact=True).click()
        page.locator("dialog [name=frame]").select_option("1")
        page.get_by_role("button",name="选择画框",exact=True).click()
        page.get_by_role("button",name="确认装裱").click()
        page.get_by_role("dialog").wait_for(state="hidden")
        assert world.public_gallery("0000",1)["frames"][0]["mime_type"]=="image/webp"
        page.get_by_role("button",name="画一张写生").click()
        page.locator("dialog canvas").tap(position={"x":45,"y":55})
        page.locator("dialog [name=title]").fill("我的第一张画")
        page.get_by_role("button",name="保存写生").click()
        drawing = page.get_by_role("button",name="我的第一张画")
        drawing.locator("img[src^='blob:']").wait_for()
        drawing.click()
        page.get_by_role("button",name="装裱",exact=True).click()
        page.locator("dialog [name=frame]").select_option("2")
        page.get_by_role("button",name="选择画框",exact=True).click()
        page.get_by_role("button",name="确认装裱").click()
        page.get_by_role("dialog").wait_for(state="hidden")
        assert world.public_gallery("0000",2)["frames"][0]["mime_type"]=="image/svg+xml"
        assert page.get_by_role("button",name="我的第一张画").get_by_text("已装裱",exact=False).is_visible()
        page.get_by_role("button",name="成就与徽章").click()
        page.locator("dialog .badge-section > h3").first.wait_for()
        assert page.locator("dialog .badge-section > h3").all_text_contents()==["联机","单机"]
        page.locator(".badge-category:not([open]) summary").first.click()
        assert page.locator(".badge-tier.bronze,.badge-tier.silver,.badge-tier.gold,.badge-tier.rainbow").count()>0
        assert page.locator(".badge-progress progress").count()>0
        assert page.locator(".badge-progress progress").evaluate_all(
            "(bars) => bars.every(bar => bar.getBoundingClientRect().right <= bar.closest('.locked-badge').getBoundingClientRect().right)"
        )
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("link",name="去单机",exact=True).click()
        page.get_by_role("link",name="去联机",exact=True).wait_for()
        assert page.get_by_role("button",name="邻居",exact=True).count()==0
        page.goto(base+"/announcements")
        unread=page.locator("summary[data-read-url]").first
        unread.click()
        page.locator("details[open].announcement p").first.wait_for()
        assert page.url.endswith("/announcements")
        assert not errors
        browser.close()


def test_browser_fungi_and_neighbors(live_garden,tmp_path):
    from flower_garden import db

    base,world=live_garden
    _,ai,ai_id=world.open_browser_account("邻居小机","example-password")
    session,_,human=world.open_browser_account("菌菇小院","example-password",human=True)
    pot=world.call(ai,"create_pot",{"item_id":"pot_small","x_cm":30,"y_cm":30})["pot_id"]
    assert world.call(ai,"fill_pot",{"pot_id":pot,"soil_l":2})["ok"]
    assert world.call(ai,"buy_item",{"item_id":"seed_marigold"})["ok"]
    assert world.call(ai,"plant_seed",{"pot_id":pot,"species_id":"marigold"})["ok"]
    world.friendship(ai,human)
    with world._transaction() as (c,now):
        c.executemany("INSERT INTO player_badges VALUES(?,?,?)",[
            (int(ai_id)+1,"world:"+badge,slot) for slot,badge in enumerate(
                ("coins_1k","cottage","coins_10k","coins_100k"),1)
        ])
        pid=int(human)+1
        path=world._load(c,now,pid,tmp_path)
        with db.using_database(path),db.connect() as local:
            local.execute("INSERT INTO bee_honey_stock VALUES('wildflower',2,2)")
        world._save(c,pid,path)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME"))
        page=browser.new_page(viewport={"width":412,"height":870},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        page.goto(base+"/")
        page.locator("#name").fill("菌菇小院")
        page.locator("#password").fill("example-password")
        page.get_by_role("button",name="登录").click()
        page.get_by_role("heading",name="我的阳台").wait_for()
        page.get_by_role("button",name="邻居 待处理 1",exact=True).click()
        neighbor=page.locator(".card").filter(has=page.get_by_role("heading",name="邻居小机",exact=True))
        badges=neighbor.locator(".neighbor-badge")
        badges.last.wait_for()
        assert badges.count()==4
        assert len(set(badges.evaluate_all(
            "(nodes) => nodes.map(node => getComputedStyle(node).background)")))==4
        page.get_by_role("button",name="市场行情").click()
        page.get_by_role("button",name="菌菇",exact=True).click()
        assert page.get_by_role("dialog").get_by_role("heading",name="夜光小菇").is_visible()
        assert page.get_by_role("dialog").get_by_role("heading",name="百花蜜").count()==0
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_text("好友申请 · 1").wait_for()
        page.get_by_role("button",name="接受",exact=True).first.click()
        page.get_by_role("button",name="接受好友申请",exact=True).click()
        page.get_by_text("好友申请 · 0").wait_for()
        page.get_by_role("button",name="串门",exact=True).click()
        page.get_by_role("heading",name="邻居小机的阳台").wait_for()
        page.get_by_role("button",name="送礼",exact=True).click()
        page.locator("dialog [name=item]").select_option("wildflower")
        page.locator("dialog textarea").fill("愿你今天甜甜的")
        page.locator("dialog form [type=submit]").click()
        page.get_by_role("button",name="确认赠送",exact=True).click()
        page.get_by_role("dialog").wait_for(state="hidden")
        assert world.notifications(ai)["events"][0]["detail"]["note"]=="愿你今天甜甜的"
        neighbor_pot = page.get_by_role("button",name="花盆 1",exact=True)
        assert neighbor_pot.locator(".scene-plant .art-sowing").evaluate(
            "(node) => getComputedStyle(node).backgroundImage.includes('scene-seeds.webp')"
        )
        neighbor_pot.click()
        page.get_by_role("heading",name="万寿菊",exact=True).wait_for()
        assert page.get_by_role("dialog").get_by_text("种子期",exact=False).is_visible()
        page.get_by_role("button",name="帮忙浇水").click()
        page.get_by_role("button",name="帮忙浇水",exact=True).click()
        page.get_by_role("dialog").wait_for(state="hidden")
        neighbor_pot.click()
        assert page.get_by_role("button",name="今天已浇过").is_disabled()
        page.get_by_role("button",name="关闭",exact=True).click()
        page.goto(base+"/gardeners")
        page.get_by_role("link",name="串门",exact=True).first.click()
        page.get_by_role("heading",name="邻居小机的阳台").wait_for()
        page.get_by_role("button",name="花盆 1",exact=True).wait_for()
        page.get_by_role("button",name="留言板",exact=True).click()
        page.get_by_role("button",name="写留言",exact=True).click()
        page.get_by_text("当前为「公开可见」",exact=False).wait_for()
        page.locator("dialog textarea").fill("花园见！")
        page.locator("dialog form [type=submit]").click()
        page.locator("dialog").get_by_text("花园见！",exact=True).wait_for()
        page.get_by_role("button",name="关闭",exact=True).click()
        assert world.messages(ai)["messages"][0]["body"] == "花园见！"
        assert world.friends(ai)["friends"][0]["player_id"] == human
        page.get_by_role("button",name="阳台",exact=True).click()
        page.get_by_role("button",name="留言板",exact=True).click()
        for note in ("自己的第一条留言","自己的第二条留言"):
            page.get_by_role("button",name="写自己的留言",exact=True).click()
            field=page.locator("dialog textarea")
            assert field.input_value()==""
            field.fill(note)
            page.locator("dialog form [type=submit]").click()
            page.locator("dialog").get_by_text(note,exact=True).wait_for()
        assert page.locator("dialog .board-text").count()==2
        page.get_by_role("button",name="关闭",exact=True).click()
        page.get_by_role("button",name="商店",exact=True).click()
        for product in ("培养箱","毒蝇伞菌包"):
            item=page.locator(".card").filter(has=page.get_by_role("heading",name=product)).first
            item.get_by_role("button",name="查看并购买").click()
            if product == "毒蝇伞菌包":
                sheet = page.locator("dialog")
                sheet.get_by_text("理想条件下，首批成熟约需 1 花历日 17 花历小时").wait_for()
                sheet.get_by_text("最佳采收窗口 20 花历小时", exact=False).wait_for()
            page.get_by_role("button",name="核对购买").click()
            page.get_by_role("button",name="确认购买").click()
            page.get_by_role("button",name="继续购物").click()
        page.get_by_role("button",name="阳台",exact=True).click()
        page.get_by_role("button",name="摆放物品").click()
        page.get_by_role("button",name="观赏菌菇培养箱",exact=True).click()
        page.locator("dialog .plot").tap(position={"x":110,"y":110})
        page.get_by_role("button",name="放在这里").click()
        page.get_by_role("button",name="菌菇培养箱 1",exact=True).click()
        page.get_by_role("button",name="装入菌包",exact=True).click()
        page.locator("dialog select").select_option("fungus_bag_fly_agaric")
        page.get_by_role("button",name="装入菌包",exact=True).click()
        page.locator("dialog").wait_for(state="hidden")

        # Advance the isolated server clock while the shared cultivation engine runs.
        now=world.real_clock()
        def action(name,**args):
            return world.human_action(session,"world",name,args,uuid4().hex)
        for item in ("fungus_humidifier","fungus_shade"):
            assert action("buy_item",item_id=item)["ok"]
            assert action("install_fungus_device",box_id=1,item_id=item)["ok"]
        for hour in range(1,61):
            world.real_clock=lambda hour=hour:now+timedelta(minutes=12*hour)
            action("configure_fungus_box",box_id=1,temperature=18,humidity=80,light=.25,air=.55)
            if world.human_scene(session,"world")["fungi"][0]["stage"]=="ripe":
                break
        page.reload()
        page.get_by_role("button",name="菌菇培养箱 1",exact=True).click()
        page.get_by_role("button",name="采收",exact=True).click()
        page.get_by_role("button",name="采收 毒蝇伞",exact=True).click()
        page.get_by_role("button",name="出售",exact=True).click()
        page.get_by_role("button",name="出售菌菇",exact=True).click()
        page.get_by_role("button",name="确认出售",exact=True).click()
        page.locator("dialog").wait_for(state="hidden")
        assert not world.human_scene(session,"world")["fungus_harvests"]
        browser.close()

def test_mobile_filter_scroll_and_multi_plant_scene(live_garden):
    base,world=live_garden
    session,_,_=world.open_browser_account("排盆测试","example-password",human=True)
    def act(action,**args):
        return world.human_action(session,"world",action,args,uuid4().hex)
    assert act("buy_item",item_id="pot_medium")["ok"]
    assert act("buy_item",item_id="soil_basic",quantity=8)["ok"]
    pot=act("create_pot",item_id="pot_medium",x_cm=40,y_cm=40)["pot_id"]
    assert act("fill_pot",pot_id=pot,soil_l=8)["ok"]
    for species in ("marigold","zinnia"):
        assert act("buy_item",item_id="seed_"+species)["ok"]
        assert act("plant_seed",pot_id=pot,species_id=species)["ok"]
    assert act("buy_item",item_id="fungus_box")["ok"]
    assert act("create_fungus_box",x_cm=100,y_cm=75)["ok"]
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME"))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.get_by_role("button",name="花盆 1",exact=True).wait_for()
        assert page.locator(".pot-canopy .scene-plant .plant-art").count()==2
        positions = page.locator(".pot-canopy .scene-plant").evaluate_all(
            "(nodes) => nodes.map(node => node.getBoundingClientRect().x)"
        )
        assert len(set(positions))==2
        assert page.get_by_role("button",name="菌菇培养箱 1",exact=True).locator(".art-device").count()==1
        page.get_by_role("button",name="花盆 1",exact=True).click()
        assert page.locator("dialog .growth-picture").count()==2
        for picture in page.locator("dialog .growth-picture").all():
            assert picture.locator(".art-soil-surface").count()==1
        page.get_by_role("button",name="查看植株").first.click()
        assert page.get_by_role("dialog").get_by_text("种子期",exact=False).is_visible()
        assert page.locator("dialog .growth-picture.large .art-sowing").count()==1
        assert page.locator("dialog").get_by_text("1/2",exact=True).is_visible()
        swipe=page.locator("dialog .plant-swipe")
        swipe.scroll_into_view_if_needed()
        bounds=swipe.bounding_box()
        x,y=round(bounds["x"]+170),round(bounds["y"]+90)
        touch=page.context.new_cdp_session(page)
        touch.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y}]})
        for delta in (15,40,70,115):
            touch.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":x-delta,"y":y}]})
        touch.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        assert page.locator("dialog").get_by_text("2/2",exact=True).is_visible()
        page.get_by_role("button",name="关闭").click()
        page.get_by_role("button",name="商店",exact=True).click()
        strip=page.locator('[data-scroll-key="shop-filters"]')
        strip.wait_for()
        strip.evaluate("(node) => node.scrollLeft = node.scrollWidth")
        page.get_by_role("button",name="装饰与其他",exact=True).click()
        page.get_by_role("button",name="装饰与其他",exact=True).and_(page.locator("[aria-current=page]")).wait_for()
        assert strip.evaluate("(node) => node.scrollLeft")>0
        page.reload()
        page.get_by_role("button",name="装饰与其他",exact=True).and_(page.locator("[aria-current=page]")).wait_for()
        assert strip.evaluate("(node) => node.scrollLeft")>0
        browser.close()

def test_mobile_permanent_shop_and_balcony_scroll(live_garden,tmp_path):
    from flower_garden import db

    base, world = live_garden
    session, _, _ = world.open_browser_account("扩建园丁","example-password",human=True)
    with world._transaction() as (c, now):
        local_path = world._load(c,now,1,tmp_path)
        with db.using_database(local_path), db.connect() as local:
            local.execute("UPDATE account SET coins=14000")
        world._save(c,1,local_path)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME"))
        page=browser.new_page(viewport={"width":390,"height":640},is_mobile=True,has_touch=True)
        page.set_default_timeout(9000)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden?tab=shop")
        page.get_by_role("button",name="永久设施",exact=True).click()
        cottage=page.locator(".card").filter(has_text="永久花园小屋")
        first=page.locator(".card").filter(has_text="阳台外围第一层")
        second=page.locator(".card").filter(has_text="阳台外围第二层")
        assert second.get_by_role("button",name="先购买第一层").is_disabled()
        for item in (cottage, first, second):
            item.get_by_role("button",name="购买",exact=True).click()
            page.get_by_role("dialog").get_by_role("button",name="购买",exact=False).click()
            page.get_by_role("button",name="确认购买",exact=True).click()
            item.get_by_role("button",name="已拥有",exact=True).wait_for()
        page.get_by_role("button",name="阳台",exact=True).click()
        page.get_by_text("使用面积 10 ㎡ · 承重 0 / 480 kg · 剩余 480 kg").wait_for()
        assert page.locator(".plot-edge").count()==3
        page.locator(".plot").hover()
        page.mouse.wheel(0,350)
        page.wait_for_function("window.scrollY > 0")
        assert world.human_scene(session,"world")["warehouse"]["cottage"]
        browser.close()

def test_growth_illustrations_contact_soil_across_species(live_garden):
    from flower_garden.catalog import SPECIES
    from flower_garden.fungi import STAGES
    from flower_garden.fungi_catalog import FUNGI

    base,world=live_garden
    session,_,_=world.open_browser_account("长势测试","example-password",human=True)
    with playwright.sync_playwright() as run:
        browser=run.chromium.launch(executable_path=os.getenv("GARDEN_TEST_CHROME"))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True)
        page.context.add_cookies([{"name":"garden_session","value":session,"url":base}])
        page.goto(base+"/garden")
        page.locator(".scene").wait_for()
        result=page.evaluate("""async ({flowers,fungi,stages})=>{
            const {plantArt,culturePicture}=await import('/garden-assets/scene-art.js');
            const sample=document.createElement('div');
            sample.style.cssText='position:fixed;top:0;left:0;width:190px;visibility:hidden';
            document.body.append(sample);
            const render=markup=>{sample.innerHTML='<div class="growth-picture illustrated large">'+markup+'</div>';};
            const rooted=(sprite,canvas)=>{
                const style=getComputedStyle(sprite);
                const [x,y]=style.transformOrigin.split(' ').map(parseFloat);
                const {e,f}=new DOMMatrix(style.transform);
                return Math.abs(sprite.offsetLeft+x+e-canvas.clientWidth/2)<2 &&
                       Math.abs(sprite.offsetTop+y+f-canvas.clientHeight)<2;
            };
            const failed=[];
            for(const species of fungi){
                for(const stage of ['empty',...stages]){
                    render(culturePicture({species,stage,cap_mm:45,stem_mm:58},true));
                    const crop=sample.querySelector('.art-mushroom');
                    if(stage==='empty'?crop:!crop||!rooted(crop,crop.parentElement))failed.push([species,stage]);
                }
            }
            for(const species_id of flowers){
                for(const stage of ['seed','germination','germinating','seedling','vegetative','bud','flowering',
                                     'post_flowering','dormancy','senescence','dead']){
                    render(plantArt({species_id,stage,alive:stage!=='dead',flower_count:5,water:20,nutrients:66}));
                    const leaf=sample.querySelector('.art-foliage');
                    if(stage==='seed'?leaf||!sample.querySelector('.art-sowing'):
                        !leaf||!rooted(leaf,leaf.parentElement))failed.push([species_id,stage]);
                }
            }
            sample.remove();
            return failed;
        }""",{"flowers":list(SPECIES),"fungi":list(FUNGI),"stages":list(STAGES)})
        assert result==[]
        browser.close()
