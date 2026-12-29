from contextlib import closing
import json
from types import SimpleNamespace
from unittest.mock import patch
import sys
import pytest

from flower_garden import multiplayer as mp, push


def test_neighbor_discovery_and_self_order(tmp_path):
    world=mp.World(tmp_path/"world.sqlite3")
    session,_,self_id=world.open_browser_account("我自己","sample-password",human=True)
    token=mp.HumanSession(session)
    friend=world.register("朋友")
    peer=world.register("新邻居")
    world.friendship(token,friend["player_id"])
    world.friendship(friend["player_key"],self_id,"accept")
    world.friendship(token,peer["player_id"])
    world.call(friend["player_key"],"get_garden_status")
    world.call(peer["player_key"],"get_garden_status")
    presence={item["player_id"]:item for item in world.friends(token)["friends"]}
    assert presence[friend["player_id"]]["active_minutes_ago"]==0
    assert "last_active_at" not in presence[peer["player_id"]]
    assert world.random_neighbor(token)["neighbor"]["player_id"]==peer["player_id"]
    assert world.random_neighbor(token,peer["player_id"])["neighbor"]["player_id"]==friend["player_id"]
    assert world.list_gardens(session=session)["gardens"][0]["player_id"]==self_id
    assert all(p["player_id"]!=self_id for p in world.list_gardens(session=session,relationship="friends")["gardens"])


def test_push_categories_dedupe_and_expired_subscription(tmp_path):
    world=mp.World(tmp_path/"world.sqlite3")
    a=world.register("发送园丁")
    b=world.register("接受园丁")
    world.friendship(a["player_key"],b["player_id"])
    world.friendship(b["player_key"],a["player_id"],"accept")
    sent=[]
    class PushError(Exception):
        response=SimpleNamespace(status_code=410)

    def send(**kwargs):
        endpoint=kwargs["subscription_info"]["endpoint"]
        if endpoint=="expired":
            raise PushError
        payload = json.loads(kwargs["data"])
        sent.append((endpoint,payload["title"],payload["url"]))

    with closing(world._connect()) as c,c:
        categories=json.dumps(["friend_request","gift"])
        for endpoint in ("first","second","expired"):
            c.execute("INSERT INTO push_devices VALUES(?,2,?,?,0)",
                      (endpoint,json.dumps({"endpoint":endpoint}),categories))
        c.execute("INSERT INTO push_devices VALUES(?,2,?,?,0)",
                  ("gift-only",json.dumps({"endpoint":"gift-only"}),json.dumps(["gift"])))
        push.emit(c,2,"steal","不应入队")
        push.emit(c,2,"steal_fungus","不应入队")
        push.emit(c,2,"gift","收到礼物")
        assert not c.execute("SELECT 1 FROM push_events WHERE category LIKE 'steal%'").fetchone()
    with patch.dict(sys.modules,{"pywebpush":SimpleNamespace(webpush=send,WebPushException=PushError)}):
        push.run_pass(world,"unused")
        push.run_pass(world,"unused")
    expected = [("gift-only", "赠花与礼物", "/garden?mode=world")]
    for device in ("first", "second"):
        expected.extend([(device, "好友申请", "/notifications"), (device, "赠花与礼物", "/garden?mode=world")])
    assert sorted(sent) == sorted(expected)
    with closing(world._connect()) as c:
        assert not c.execute("SELECT 1 FROM push_devices WHERE endpoint='expired'").fetchone()


def test_message_push_timeout_does_not_block_other_devices(tmp_path):
    world=mp.World(tmp_path/"push.sqlite3")
    sender=world.register("留言者")
    session,_,recipient=world.open_browser_account("接收者","sample-password",human=True)
    with closing(world._connect()) as c,c:
        for index,host in enumerate(("fcm.googleapis.com","web.push.apple.com")):
            endpoint=f"https://{host}/test-{index}"
            c.execute("INSERT INTO push_devices VALUES(?,2,?,?,0)",
                      (endpoint,json.dumps({"endpoint":endpoint}),json.dumps(["message"])))
    world.leave_message(sender["player_key"],recipient,"测试留言")
    sent=[]
    class PushError(Exception):
        pass
    def send(**kwargs):
        if "fcm" in kwargs["subscription_info"]["endpoint"]:
            raise TimeoutError()
        sent.append(json.loads(kwargs["data"]))
    with patch.dict(sys.modules,{"pywebpush":SimpleNamespace(webpush=send,WebPushException=PushError)}):
        push.run_pass(world,"unused")
        push.run_pass(world,"unused")
    assert len(sent)==1 and sent[0]["title"]=="私人留言" and sent[0]["url"]=="/notifications"
    for host,index,result in (("fcm.googleapis.com",0,"TimeoutError"),("web.push.apple.com",1,"accepted")):
        status=push.configure(world,session,{"command":"status","endpoint":f"https://{host}/test-{index}"})
        assert status["registered"] and status["result"]==result and status["last_attempt"]


def test_explicit_push_is_device_only_rate_limited_and_reports_result(tmp_path):
    world=mp.World(tmp_path/"push.sqlite3")
    session,_,_=world.open_browser_account("测试订阅园丁","sample-password",human=True)
    other,_,_=world.open_browser_account("另一个园丁","sample-password",human=True)
    first="https://fcm.googleapis.com/test"
    second="https://web.push.apple.com/test"
    with closing(world._connect()) as c,c:
        c.execute("INSERT INTO push_configuration VALUES(1,'test key')")
        for endpoint in (first,second):
            c.execute("INSERT INTO push_devices VALUES(?,1,?,'[]',0)",(endpoint,json.dumps({"endpoint":endpoint})))
    sent=[]
    class PushError(Exception):
        response=SimpleNamespace(status_code=410)
    def send(**kwargs):
        endpoint=kwargs["subscription_info"]["endpoint"]
        sent.append((endpoint,json.loads(kwargs["data"])))
        if endpoint==second:
            raise PushError()
    with patch.dict(sys.modules,{"pywebpush":SimpleNamespace(webpush=send,WebPushException=PushError)}):
        with pytest.raises(mp.WorldError,match="绑定"):
            push.configure(world,other,{"command":"test","endpoint":first})
        assert push.configure(world,session,{"command":"test","endpoint":first})["result"]=="accepted"
        with pytest.raises(mp.WorldError,match="30秒"):
            push.configure(world,session,{"command":"test","endpoint":first})
        response=push.configure(world,session,{"command":"test","endpoint":second})
        assert response["expired"] and response["result"]=="HTTP 410"
    assert [endpoint for endpoint,_ in sent]==[first,second]
    assert all(payload["title"]=="阳台花事 · 测试推送" for _,payload in sent)
    assert push.configure(world,session,{"command":"status","endpoint":first})["result"]=="accepted"
    assert not push.configure(world,session,{"command":"status","endpoint":second})["registered"]


def test_worker_transport_preserves_the_signed_request(monkeypatch):
    from flower_garden import push_relay
    monkeypatch.setenv("GARDEN_PUSH_MODE","worker")
    monkeypatch.setenv("GARDEN_PUSH_RELAY_URL","https://relay.example.test")
    monkeypatch.setenv("GARDEN_PUSH_RELAY_TOKEN","x"*32)
    endpoint="https://fcm.googleapis.com/fcm/send/test"
    ciphertext=b"\x01\x02encrypted"
    stage="upstream"
    def post(url,**options):
        assert url=="https://relay.example.test/push"
        assert options["data"]==ciphertext and options["allow_redirects"] is False
        assert options["headers"]["authorization"]=="signed for FCM"
        assert options["headers"]["ttl"]=="3600"
        assert options["headers"]["X-Garden-Push-Endpoint"]==endpoint
        return SimpleNamespace(status_code=410,headers={"X-Garden-Relay-Stage":stage})
    class PushError(Exception):
        def __init__(self,response):
            self.response=response
    def webpush(**kwargs):
        response=kwargs["requests_session"].post(
            endpoint,data=ciphertext,headers={"authorization":"signed for FCM","ttl":"3600"},timeout=8)
        raise PushError(response)
    fake={"requests":SimpleNamespace(post=post,exceptions=SimpleNamespace(RequestException=OSError)),
          "pywebpush":SimpleNamespace(webpush=webpush,WebPushException=PushError)}
    with patch.dict(sys.modules,fake):
        assert push.send_to_provider({"endpoint":endpoint},{},"unused")==("HTTP 410",410)
        stage="route"
        assert push.send_to_provider({"endpoint":endpoint},{},"unused")==("relay-route:HTTP 410",None)
    assert push_relay.mode()=="worker"
