"""Authenticated Web Push subscriptions and background delivery."""
import base64
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
import json
from hashlib import sha256
import logging
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from . import push_relay

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

CATEGORIES = {"message":"阳台留言与回复","announcement":"官方公告","friend_request":"好友申请",
              "friend_accept":"好友通过","gift":"赠花与礼物","care":"植物养护","bloom":"花卉开花","fungi":"菌菇成熟"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS push_configuration(id INTEGER PRIMARY KEY CHECK(id=1), private_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_devices(endpoint TEXT PRIMARY KEY, player_id INTEGER NOT NULL,
 subscription TEXT NOT NULL, categories TEXT NOT NULL, since_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS push_events(id INTEGER PRIMARY KEY AUTOINCREMENT, player_id INTEGER,
 category TEXT NOT NULL, mode TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_announcements(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS push_observations(player_id INTEGER, mode TEXT, category TEXT, subjects TEXT NOT NULL,
 last_sent TEXT, PRIMARY KEY(player_id,mode,category));
CREATE TABLE IF NOT EXISTS push_care_state(player_id INTEGER, mode TEXT, plant_id INTEGER, issue TEXT,
 level INTEGER NOT NULL, first_seen TEXT NOT NULL, last_sent TEXT, sent_level INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(player_id,mode,plant_id,issue));
CREATE TABLE IF NOT EXISTS push_cycles(player_id INTEGER, mode TEXT, category TEXT, cycle TEXT,
 PRIMARY KEY(player_id,mode,category,cycle));
CREATE TABLE IF NOT EXISTS push_delivered(endpoint TEXT,event_id INTEGER,PRIMARY KEY(endpoint,event_id));
CREATE TABLE IF NOT EXISTS push_device_health(endpoint TEXT PRIMARY KEY, last_attempt TEXT NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_test_attempts(endpoint TEXT PRIMARY KEY, requested_at TEXT NOT NULL);
"""
PROVIDERS={"fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com"}


def utc():
    return datetime.now(timezone.utc)


def validate_subscription(subscription):
    endpoint=subscription["endpoint"]
    url=urlsplit(endpoint)
    host=url.hostname or ""
    if (url.scheme!="https" or url.username or url.password or url.port not in (443,None) or
        url.fragment or len(endpoint)>4096 or not url.path.startswith("/") or
        not (host in PROVIDERS or host.endswith(".notify.windows.com") or host.endswith(".push.apple.com"))):
        raise ValueError("不支持此浏览器的推送服务")
    keys=subscription["keys"]
    for key,size in (("p256dh",65),("auth",16)):
        raw=keys[key]
        if not isinstance(raw,str) or len(raw)>120:
            raise ValueError("推送订阅格式无效")
        value=base64.b64decode(raw+"="*(-len(raw)%4),altchars=b"-_",validate=True)
        if len(value)!=size:
            raise ValueError("推送订阅格式无效")
        if key=="p256dh":
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),value)
    return {"endpoint":endpoint,"keys":{"p256dh":keys["p256dh"],"auth":keys["auth"]}}


def emit(c,pid,category,body,mode="world"):
    if category in CATEGORIES:
        c.execute("INSERT INTO push_events(player_id,category,mode,body,created) VALUES(?,?,?,?,?)",
                  (pid,category,mode,body,utc().isoformat()))


def configure(world,token,data=None):
    from .multiplayer import require
    if data and data.get("command") in {"test","status","disable"}:
        require(isinstance(data.get("endpoint"),str) and len(data["endpoint"])<=4096,"订阅地址无效")
    if data and data.get("command")=="test":
        return test_device(world,token,data.get("endpoint"))
    with closing(world._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        pid=world.browser_actor(c,token)["id"]
        row=c.execute("SELECT private_key FROM push_configuration WHERE id=1").fetchone()
        private=row[0] if row else None
        if data is None:
            public=None
            if private:
                key=serialization.load_pem_private_key(private.encode(),password=None)
                raw=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
                public=base64.urlsafe_b64encode(raw).decode().rstrip("=")
            return {"ok":True,"public_key":public,"categories":CATEGORIES,"transport":push_relay.mode(),
                    "devices":c.execute("SELECT count(*) FROM push_devices WHERE player_id=?",(pid,)).fetchone()[0]}
        if data.get("command")=="disable_all":
            c.execute("DELETE FROM push_devices WHERE player_id=?",(pid,))
            return {"ok":True}
        if data.get("command")=="disable":
            c.execute("DELETE FROM push_devices WHERE endpoint=? AND player_id=?",(data.get("endpoint"),pid))
            return {"ok":True}
        if data.get("command")=="status":
            device=c.execute("""SELECT d.categories,h.last_attempt,h.result FROM push_devices d
                LEFT JOIN push_device_health h ON h.endpoint=d.endpoint WHERE d.endpoint=? AND d.player_id=?""",
                (data.get("endpoint"),pid)).fetchone()
            return {"ok":True,"registered":bool(device),
                    "provider":urlsplit(data["endpoint"]).hostname if device else None,
                    "categories":json.loads(device["categories"]) if device else [],
                    "last_attempt":device["last_attempt"] if device else None,
                    "result":device["result"] if device else None}
        require(data.get("command")=="enable" and private,"推送服务尚未启用")
        categories=data.get("categories")
        if not isinstance(categories,list) or any(not isinstance(k,str) or k not in CATEGORIES for k in categories):
            raise ValueError("推送分类无效")
        sub=validate_subscription(data["subscription"])
        c.execute("""DELETE FROM push_device_health WHERE endpoint=? AND NOT EXISTS
            (SELECT 1 FROM push_devices WHERE endpoint=? AND player_id=?)""",(sub["endpoint"],sub["endpoint"],pid))
        cursor=c.execute("SELECT coalesce(max(id),0) FROM push_events").fetchone()[0]
        c.execute("""INSERT INTO push_devices VALUES(?,?,?,?,?) ON CONFLICT(endpoint) DO UPDATE SET
            since_id=CASE WHEN player_id=excluded.player_id THEN since_id ELSE excluded.since_id END,
            player_id=excluded.player_id,subscription=excluded.subscription,categories=excluded.categories""",
            (sub["endpoint"],pid,json.dumps(sub),json.dumps(categories),cursor))
        return {"ok":True}


def observe_cycles(c,pid,mode,category,cycles):
    # Adopt any already announced active cycle from pre-upgrade observations.
    old=c.execute("SELECT subjects FROM push_observations WHERE player_id=? AND mode=? AND category=?",
                  (pid,mode,category)).fetchone()
    previous=set(json.loads(old[0])) if old else set()
    c.execute("DELETE FROM push_observations WHERE player_id=? AND mode=? AND category=?",(pid,mode,category))
    count=0
    for legacy,cycle in cycles:
        inserted=c.execute("INSERT OR IGNORE INTO push_cycles VALUES(?,?,?,?)",(pid,mode,category,cycle)).rowcount
        if legacy not in previous:
            count+=inserted
    if count:
        emit(c,pid,category,f"有 {count} 项{CATEGORIES[category]}提醒",mode)


CARE_MESSAGES = {
    "dry":"你的{count}株植物需要浇水","wet":"你的{count}株植物土壤过湿",
    "nutrients":"你的{count}株植物营养偏低","disease":"你的{count}株植物有病虫害",
}


def observe_care(c,pid,mode,conditions):
    now=utc()
    stamp=now.isoformat()
    legacy=c.execute("""SELECT subjects,last_sent FROM push_observations
        WHERE player_id=? AND mode=? AND category='care'""",(pid,mode)).fetchone()
    if legacy:
        for plant in json.loads(legacy["subjects"]):
            if (int(plant),"dry") in conditions and legacy["last_sent"]:
                c.execute("INSERT OR IGNORE INTO push_care_state VALUES(?,?,?,?,?,?,?,1)",
                          (pid,mode,int(plant),"dry",1,stamp,legacy["last_sent"]))
        c.execute("DELETE FROM push_observations WHERE player_id=? AND mode=? AND category='care'",(pid,mode))
    rows=c.execute("SELECT * FROM push_care_state WHERE player_id=? AND mode=?",(pid,mode)).fetchall()
    previous={(row["plant_id"],row["issue"]):row for row in rows}
    for plant,issue in previous.keys()-conditions.keys():
        c.execute("DELETE FROM push_care_state WHERE player_id=? AND mode=? AND plant_id=? AND issue=?",(pid,mode,plant,issue))
    due={}
    unsent={}
    for (plant,issue),level in conditions.items():
        row=previous.get((plant,issue))
        if row is None:
            c.execute("INSERT INTO push_care_state VALUES(?,?,?,?,?,?,NULL,0)",(pid,mode,plant,issue,level,stamp))
            unsent.setdefault(issue,[]).append((plant,level))
            continue
        c.execute("UPDATE push_care_state SET level=? WHERE player_id=? AND mode=? AND plant_id=? AND issue=?",
                  (level,pid,mode,plant,issue))
        sent=row["last_sent"]
        if not sent:
            unsent.setdefault(issue,[]).append((plant,level))
        if ((not sent and now-datetime.fromisoformat(row["first_seen"])>=timedelta(minutes=3))
                or (sent and (level>row["sent_level"] or now-datetime.fromisoformat(sent)>=timedelta(hours=24)))):
            due.setdefault(issue,[]).append((plant,level))
    for issue,plants in due.items():
        plants=dict(plants+unsent.get(issue,[]))
        template=CARE_MESSAGES.get(issue,CARE_MESSAGES["disease"])
        emit(c,pid,"care",template.format(count=len(plants)),mode)
        c.executemany("UPDATE push_care_state SET last_sent=?,sent_level=? WHERE player_id=? AND mode=? AND plant_id=? AND issue=?",
                      ((stamp,level,pid,mode,plant,issue) for plant,level in plants.items()))


def scan_garden(world,pid,categories):
    from . import db, engine
    from .plant_health import OVERWET_THRESHOLD
    with world._transaction() as (c,now),TemporaryDirectory() as folder:
        for mode in ("world","solo"):
            if mode=="solo" and not c.execute("SELECT 1 FROM solo_balconies WHERE player_id=?",(pid,)).fetchone():
                continue
            source=world._solo_snapshot(c,pid,folder) if mode=="solo" else nullcontext(world._load(c,now,pid,folder))
            with source as path, (world._using(c,now,path) if mode=="world" else nullcontext()), db.connect() as local:
                tick=engine.now_utc()
                engine.advance_garden(local,tick)
                plants=local.execute("SELECT * FROM plants WHERE alive=1 AND uprooted=0").fetchall()
                if "care" in categories:
                    conditions={}
                    for p in plants:
                        plant=p["id"]
                        if p["water"]<25: conditions[plant,"dry"]=1+int(p["water"]<10)
                        if p["water"]>OVERWET_THRESHOLD: conditions[plant,"wet"]=1+int(p["water"]>95)
                        if p["nutrients"]<25: conditions[plant,"nutrients"]=1+int(p["nutrients"]<10)
                    for row in local.execute("""SELECT p.id,i.issue_id,i.severity FROM plant_issues i
                        JOIN plants p ON p.id=i.plant_id WHERE i.status='active' AND p.alive=1 AND p.uprooted=0"""):
                        conditions[row["id"],"disease:"+row["issue_id"]]=1+int(row["severity"]>=50)+int(row["severity"]>=80)
                    observe_care(c,pid,mode,conditions)
                if "bloom" in categories:
                    observe_cycles(c,pid,mode,"bloom",[(str(p["id"]),f'{p["id"]}:{p["bloom_started_at"] or "legacy"}')
                        for p in plants if p["stage"]=="flowering" and p["flower_count"]>0])
                if "fungi" in categories:
                    observe_cycles(c,pid,mode,"fungi",[(f'{b["box_id"]}:{b["batch"]}',f'{b["id"]}:{b["started"]}:{b["batch"]}')
                        for b in local.execute("""SELECT b.* FROM fungus_bags b JOIN fungus_boxes x ON x.id=b.box_id
                                                 WHERE b.stage='ripe' AND x.stored=0""")])


def send_to_provider(subscription, payload, private):
    from pywebpush import WebPushException, webpush

    try:
        transport_mode=push_relay.mode()
        if transport_mode not in {"direct","worker"}:
            raise push_relay.RelayError("relay-config")
        options={"requests_session":push_relay.WorkerTransport()} if transport_mode=="worker" else {}
        webpush(subscription_info=subscription,data=json.dumps(payload),
                vapid_private_key=private,vapid_claims={"sub":"https://garden.bambooshoot.top"},
                headers={"Topic":sha256(str(payload.get("id","")).encode()).hexdigest()[:32]} if "id" in payload else {},
                ttl=3600,timeout=8,**options)
    except (WebPushException,OSError) as error:
        response=getattr(error,"response",None)
        code=response.status_code if response is not None else None
        outcome=str(error) if isinstance(error,push_relay.RelayError) else f"HTTP {code}" if code is not None else type(error).__name__
        logging.getLogger(__name__).warning("Push delivery: mode=%s provider=%s result=%s",
            transport_mode,urlsplit(subscription["endpoint"]).hostname,outcome)
        return outcome,code
    return "accepted",None


def record_delivery(c, endpoint, pid, result, code, attempted_at):
    # The same browser may have switched accounts while the request was in flight.
    if not c.execute("SELECT 1 FROM push_devices WHERE endpoint=? AND player_id=?",(endpoint,pid)).fetchone():
        return
    if code in (404,410):
        c.execute("DELETE FROM push_devices WHERE endpoint=? AND player_id=?",(endpoint,pid))
    c.execute("INSERT OR REPLACE INTO push_device_health VALUES(?,?,?)",(endpoint,attempted_at,result))


def test_device(world, token, endpoint):
    from .multiplayer import require

    attempted=utc()
    with closing(world._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        pid=world.browser_actor(c,token)["id"]
        device=c.execute("SELECT subscription FROM push_devices WHERE endpoint=? AND player_id=?",
                         (endpoint,pid)).fetchone()
        require(device is not None,"此设备尚未绑定当前园丁账号")
        key=c.execute("SELECT private_key FROM push_configuration WHERE id=1").fetchone()
        require(key is not None,"推送服务尚未启用")
        last=c.execute("SELECT requested_at FROM push_test_attempts WHERE endpoint=?",(endpoint,)).fetchone()
        require(not last or attempted>=datetime.fromisoformat(last[0])+timedelta(seconds=30),
                "请间隔30秒再发送测试推送")
        c.execute("INSERT OR REPLACE INTO push_test_attempts VALUES(?,?)",(endpoint,attempted.isoformat()))
    payload={"title":"阳台花事 · 测试推送","body":"收到这条系统通知，说明此设备的推送链路可用。",
             "id":f"test-{attempted.timestamp()}","url":"/garden"}
    with TemporaryDirectory() as folder:
        key_file=Path(folder)/"vapid.pem"
        key_file.write_text(key[0],encoding="ascii")
        key_file.chmod(0o600)
        outcome,code=send_to_provider(json.loads(device[0]),payload,str(key_file))
    with closing(world._connect()) as c,c:
        record_delivery(c,endpoint,pid,outcome,code,attempted.isoformat())
    return {"ok":True,"result":outcome,"last_attempt":attempted.isoformat(),"expired":code in (404,410),
            "transport":push_relay.mode()}


def run_pass(world,private):
    from . import announcements
    with closing(world._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        for notice in announcements.ANNOUNCEMENTS:
            if c.execute("INSERT OR IGNORE INTO push_announcements VALUES(?)",(notice["id"],)).rowcount:
                emit(c,None,"announcement",notice["title"])
        subscriptions=c.execute("""SELECT d.* FROM push_devices d JOIN players p ON p.id=d.player_id
                                   WHERE p.account_state IN ('active','test')""").fetchall()
    cultivation={}
    for row in subscriptions:
        categories=set(json.loads(row["categories"])) & {"care","bloom","fungi"}
        if categories:
            cultivation.setdefault(row["player_id"],set()).update(categories)
    for pid,categories in cultivation.items():
        try:
            scan_garden(world,pid,categories)
        except Exception as error:
            logging.getLogger(__name__).warning("Push garden scan: player=%s error=%s",pid,type(error).__name__)
    for row in subscriptions:
        endpoint=row["endpoint"]
        with closing(world._connect()) as c:
            events=c.execute("""SELECT * FROM push_events e WHERE id>? AND (player_id=? OR player_id IS NULL)
                AND NOT EXISTS (SELECT 1 FROM push_delivered WHERE endpoint=? AND event_id=e.id)
                ORDER BY id LIMIT 100""",(row["since_id"],row["player_id"],endpoint)).fetchall()
        for event in events:
            with closing(world._connect()) as c,c:
                current=c.execute("SELECT player_id,categories FROM push_devices WHERE endpoint=?",(endpoint,)).fetchone()
                if not current or current["player_id"]!=row["player_id"]:
                    break
                if event["category"] not in json.loads(current["categories"]):
                    c.execute("INSERT OR IGNORE INTO push_delivered VALUES(?,?)",(endpoint,event["id"]))
                    continue
            payload={"title":CATEGORIES[event["category"]],"body":event["body"],"id":event["id"],
                     "url":"/notifications" if event["category"] in {"message","friend_request","friend_accept"}
                     else "/garden?mode="+event["mode"]}
            outcome,code=send_to_provider(json.loads(row["subscription"]),payload,private)
            with closing(world._connect()) as c,c:
                record_delivery(c,endpoint,row["player_id"],outcome,code,utc().isoformat())
                if outcome=="accepted":
                    c.execute("INSERT OR IGNORE INTO push_delivered VALUES(?,?)",(endpoint,event["id"]))
            if outcome!="accepted":
                break
    with closing(world._connect()) as c,c:
        c.execute("DELETE FROM push_events WHERE created<?",((utc()-timedelta(days=7)).isoformat(),))
        c.execute("DELETE FROM push_delivered WHERE event_id NOT IN (SELECT id FROM push_events) OR endpoint NOT IN (SELECT endpoint FROM push_devices)")
        c.execute("DELETE FROM push_device_health WHERE endpoint NOT IN (SELECT endpoint FROM push_devices)")
        c.execute("DELETE FROM push_test_attempts WHERE requested_at<?",((utc()-timedelta(days=1)).isoformat(),))


def worker(world):
    from . import announcements
    with closing(world._connect()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT private_key FROM push_configuration WHERE id=1").fetchone()
        if row:
            private=row[0]
        else:
            private=ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()).decode()
            c.execute("INSERT INTO push_configuration VALUES(1,?)",(private,))
            c.executemany("INSERT OR IGNORE INTO push_announcements VALUES(?)",
                          [(notice["id"],) for notice in announcements.ANNOUNCEMENTS])
    with TemporaryDirectory() as folder:
        key=Path(folder)/"vapid.pem"
        key.write_text(private,encoding="ascii")
        key.chmod(0o600)
        while True:
            try:
                run_pass(world,str(key))
            except Exception as error:
                logging.getLogger(__name__).warning("Browser push delivery pass failed: %s",type(error).__name__)
            time.sleep(60)
