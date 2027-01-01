"""An opt-in, server-authoritative asynchronous garden world.

Every command uses a fixed world instant and isolated player saves. SQLite stores
compressed player databases in the world database, so a transfer, limits, and
market ledger commit together. No standalone saves are imported or overwritten.
"""
from __future__ import annotations

import base64

from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
import os
import re
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
import unicodedata
import zlib
from typing import Literal

from cryptography.fernet import Fernet
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from .credential_logging import redact
from . import achievements, dashboard, db, discovery, engine, server as solo, storage, bees
from . import account_recovery, announcements, push
from . import fungi, gallery, gifts, market as pricing
from .fungi_catalog import FUNGI
from . import aid, guide, pro_breeding, release
from .growth import illustration as plant_illustration
from .web_accounts import register_pages, SESSION_LIFETIME
from .catalog import SPECIES
from .fair import fresh, premiums, is_rare_color
from .plant_health import active_issue_effects
from .seasons import genes

CN = timezone(timedelta(hours=8))
# Game engine retains a normal Gregorian calendar for seasonal rules; presentation
# uses Flower Year 1, spring 1 March. No player's own clock can change it.
EPOCH = datetime(2026, 3, 1, tzinfo=CN).astimezone(timezone.utc)
SPEED = 5
MAX_PLAYERS = 10000
MAX_MESSAGE_LENGTH = 300
LINK_SECURITY_NOTICE = {
    "title": "安全提醒：请尽快更换 MCP 连接链接",
    "message": "你当前的 MCP 连接凭证曾出现在发布验收的工具日志中。请用昵称或园丁编号及密码登录官网，在「管理 MCP 链接」重新生成链接，并在客户端更新连接。旧链接会在更换后失效。请勿转发任何连接链接。",
    "url": "https://garden.bambooshoot.top/link",
}
RENAME_COOLDOWN = timedelta(days=7)
HIDDEN_POT = -1
WORLD_DB = Path(os.getenv('FLOWER_GARDEN_WORLD_DB', './world-data/world.sqlite3'))
SCHEMA = '''
CREATE TABLE IF NOT EXISTS world_clock(id INTEGER PRIMARY KEY CHECK(id=1), real_anchor TEXT NOT NULL, game_anchor TEXT NOT NULL, speed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS players(id INTEGER PRIMARY KEY, name TEXT NOT NULL, normalized TEXT UNIQUE NOT NULL, token_hash TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL, save BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS gardener_renames(player_id INTEGER PRIMARY KEY REFERENCES players(id), changed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS friendships(a INTEGER NOT NULL REFERENCES players(id), b INTEGER NOT NULL REFERENCES players(id), requester INTEGER NOT NULL REFERENCES players(id), accepted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(a,b), CHECK(a<b));
CREATE TABLE IF NOT EXISTS social_log(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES players(id), target INTEGER NOT NULL REFERENCES players(id), kind TEXT NOT NULL, day TEXT NOT NULL, ref INTEGER, event_at TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS social_log_target_id ON social_log(target,id);
CREATE INDEX IF NOT EXISTS social_log_actor_id ON social_log(actor,id);
CREATE INDEX IF NOT EXISTS social_log_actor_kind ON social_log(actor,kind,id);
CREATE INDEX IF NOT EXISTS social_log_target_kind ON social_log(target,kind,id);
CREATE INDEX IF NOT EXISTS social_log_pair_kind ON social_log(actor,target,kind,id);
CREATE TABLE IF NOT EXISTS guestbook(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES players(id), target INTEGER NOT NULL REFERENCES players(id), body TEXT NOT NULL, day TEXT NOT NULL, event_at TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS guestbook_target_id ON guestbook(target,id);
CREATE INDEX IF NOT EXISTS guestbook_actor_day ON guestbook(actor,day);
CREATE TABLE IF NOT EXISTS guestbook_settings(player_id INTEGER PRIMARY KEY REFERENCES players(id), visibility TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS guestbook_board(message_id INTEGER PRIMARY KEY REFERENCES guestbook(id),
    pinned INTEGER NOT NULL DEFAULT 0, reply TEXT, replied_at TEXT, legacy_private INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS one_theft_per_day ON social_log(actor,day) WHERE kind='steal';
CREATE UNIQUE INDEX IF NOT EXISTS one_fungus_theft_per_day ON social_log(actor,day) WHERE kind='steal_fungus';
CREATE UNIQUE INDEX IF NOT EXISTS one_water_per_target_plant_day ON social_log(actor,target,day,ref) WHERE kind='water';
CREATE TABLE IF NOT EXISTS world_market_activity(player_id INTEGER PRIMARY KEY REFERENCES players(id), seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS golden_bell(id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL REFERENCES players(id),
 name TEXT NOT NULL, started TEXT NOT NULL, expires TEXT NOT NULL, cooldown TEXT NOT NULL,
 game_start TEXT NOT NULL, speed INTEGER NOT NULL, previous INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bell_messages(id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL REFERENCES players(id),
 name TEXT NOT NULL, body TEXT NOT NULL, posted TEXT NOT NULL, game_time TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS bell_message_quota ON bell_messages(player_id,posted);
CREATE TABLE IF NOT EXISTS hybrid_seed_gift_clock (
 player_id INTEGER PRIMARY KEY REFERENCES players(id), sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bell_message_reads (
 player_id INTEGER PRIMARY KEY REFERENCES players(id), newest_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_market_sellers(seller INTEGER PRIMARY KEY REFERENCES players(id), next_due TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS world_monotonic(id INTEGER PRIMARY KEY CHECK(id=1), last_game TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_sales(id INTEGER PRIMARY KEY, seller INTEGER NOT NULL REFERENCES players(id), source TEXT NOT NULL, ref INTEGER NOT NULL, item TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0), sold_at TEXT NOT NULL, UNIQUE(seller,source,ref));
CREATE INDEX IF NOT EXISTS market_sales_window ON market_sales(item,sold_at);
CREATE TABLE IF NOT EXISTS request_results(actor INTEGER REFERENCES players(id), request_id TEXT NOT NULL, signature TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(actor,request_id));
CREATE TABLE IF NOT EXISTS web_accounts(player_id INTEGER PRIMARY KEY REFERENCES players(id), salt BLOB NOT NULL, password_hash BLOB NOT NULL, link_hash TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS web_sessions(token_hash TEXT PRIMARY KEY, player_id INTEGER NOT NULL REFERENCES web_accounts(player_id), expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS web_garden_view (
 player_id INTEGER PRIMARY KEY REFERENCES players(id), view TEXT NOT NULL CHECK(view IN ('modern','classic'))
);
CREATE TABLE IF NOT EXISTS web_link_secrets(player_id INTEGER PRIMARY KEY REFERENCES web_accounts(player_id), sealed_token BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS web_link_security_notices(
    player_id INTEGER PRIMARY KEY REFERENCES web_accounts(player_id), affected_link_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS solo_balconies(player_id INTEGER PRIMARY KEY REFERENCES players(id), save BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS player_badges(
    player_id INTEGER NOT NULL REFERENCES players(id), badge TEXT NOT NULL,
    slot INTEGER CHECK(slot BETWEEN 1 AND 5), PRIMARY KEY(player_id,badge), UNIQUE(player_id,slot)
);
CREATE TABLE IF NOT EXISTS achievement_days(
    player_id INTEGER NOT NULL REFERENCES players(id), scope TEXT NOT NULL, real_day TEXT NOT NULL,
    PRIMARY KEY(player_id,scope,real_day)
);
CREATE TABLE IF NOT EXISTS active_balconies(
    player_id INTEGER PRIMARY KEY REFERENCES players(id), balcony TEXT NOT NULL CHECK(balcony IN ('world','solo'))
);
CREATE TABLE IF NOT EXISTS notification_reads(
    player_id INTEGER NOT NULL REFERENCES players(id), notice TEXT NOT NULL,
    PRIMARY KEY(player_id,notice)
);
CREATE TABLE IF NOT EXISTS mcp_update_reads(
    player_id INTEGER NOT NULL REFERENCES players(id), version TEXT NOT NULL,
    PRIMARY KEY(player_id,version)
);
'''

class WorldError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise WorldError(message)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2)


def public_id(pid):
    # Keep existing database primary keys stable; the public number starts at 0000.
    return f'{pid-1:04d}'


def flower_date(now):
    local = now.astimezone(CN)
    return f'花历{local.year-EPOCH.astimezone(CN).year+1}年{local.month}月{local.day}日 {local:%H:%M}'


def world_result(now, speed=SPEED):
    local = now.astimezone(CN)
    return dict(ok=True, flower_year=local.year-EPOCH.astimezone(CN).year+1,
                flower_date=flower_date(now),
                game_time=now.isoformat(), speed=speed, allowed_speeds=list(range(1,11)),
                real_minutes_per_flower_day=24*60/speed if speed else None, offline_progress=True)


def json_safe(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


class HumanSession:
    """Internal browser capability. MCP arguments cannot construct one."""
    def __init__(self, token):
        self.token = token


class World:
    allow_preview_data = False

    def _check_save(self, path):
        if not self.allow_preview_data:
            from .deployment_guard import check_database
            check_database(path)
    def __init__(self, path=WORLD_DB, real_clock=None, registration_key=None):
        self.path = Path(path)
        self._check_save(self.path)
        self.real_clock = real_clock or (lambda: datetime.now(timezone.utc))
        self.registration_key = registration_key
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as c:
            c.executescript(SCHEMA+push.SCHEMA+pro_breeding.REGISTRY_SCHEMA+pro_breeding.MARKET_SCHEMA+
                            aid.ACCOUNT_SCHEMA+account_recovery.SCHEMA)
            c.execute('BEGIN IMMEDIATE')
            c.execute("""UPDATE guestbook_board SET pinned=0 WHERE pinned=1 AND message_id NOT IN (
                SELECT MAX(b.message_id) FROM guestbook_board b JOIN guestbook g ON g.id=b.message_id
                WHERE b.pinned=1 AND g.deleted=0 GROUP BY g.target)""")
            key_file = self.path.with_name(self.path.name + ".link-key")
            if not key_file.exists():
                with tempfile.NamedTemporaryFile(dir=key_file.parent, delete=False) as temp_key:
                    temp_key.write(Fernet.generate_key())
                os.replace(temp_key.name, key_file)
            self._link_cipher = Fernet(key_file.read_bytes())
            if "kind" not in {row["name"] for row in c.execute("PRAGMA table_info(players)")}:
                c.execute("ALTER TABLE players ADD COLUMN kind TEXT NOT NULL DEFAULT 'ai' CHECK(kind IN ('ai','human'))")
            if "account_state" not in {row["name"] for row in c.execute("PRAGMA table_info(players)")}:
                c.execute("ALTER TABLE players ADD COLUMN account_state TEXT NOT NULL DEFAULT 'active' "
                          "CHECK(account_state IN ('active','test','closed'))")
            # Preserve an existing tenfold prototype's date when upgrading.
            cols={row['name'] for row in c.execute('PRAGMA table_info(world_clock)')}
            if 'speed' not in cols:
                c.execute('ALTER TABLE world_clock ADD COLUMN speed INTEGER NOT NULL DEFAULT 10')
            real=self.real_clock()
            c.execute('INSERT OR IGNORE INTO world_clock(id,real_anchor,game_anchor,speed) VALUES(1,?,?,?)', (real.isoformat(), EPOCH.isoformat(), SPEED))
            row=c.execute('SELECT * FROM world_clock WHERE id=1').fetchone()
            if row['speed'] != SPEED and not c.execute('SELECT 1 FROM golden_bell LIMIT 1').fetchone():
                elapsed=max(0,(real-datetime.fromisoformat(row['real_anchor'])).total_seconds())
                game=datetime.fromisoformat(row['game_anchor'])+timedelta(seconds=elapsed*row['speed'])
                last=c.execute('SELECT last_game FROM world_monotonic WHERE id=1').fetchone()
                if last:game=max(game,datetime.fromisoformat(last[0]))
                c.execute('UPDATE world_clock SET real_anchor=?,game_anchor=?,speed=? WHERE id=1',(real.isoformat(),game.isoformat(),SPEED))
            c.execute("INSERT OR IGNORE INTO world_aid_policy VALUES(1,?,?)",
                      (real.isoformat(),self._read_clock(c,real).isoformat()))

    def _connect(self):
        c=sqlite3.connect(self.path, timeout=30)
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        return c

    def _read_clock(self, c, real=None):
        real=real or self.real_clock()
        row=c.execute('SELECT * FROM world_clock WHERE id=1').fetchone()
        elapsed=max(0,(real-datetime.fromisoformat(row['real_anchor'])).total_seconds())
        bell=c.execute('SELECT expires FROM golden_bell ORDER BY id DESC LIMIT 1').fetchone()
        after=max(0,(real-engine.parse_dt(bell['expires'])).total_seconds()) if bell else 0
        after=min(after,elapsed)
        game=engine.parse_dt(row['game_anchor'])+timedelta(seconds=(elapsed-after)*row['speed']+after*SPEED)
        last=c.execute('SELECT last_game FROM world_monotonic WHERE id=1').fetchone()
        return max(game, datetime.fromisoformat(last[0])) if last else game

    def _now(self,c):
        game = self._read_clock(c)
        c.execute('INSERT INTO world_monotonic VALUES(1,?) ON CONFLICT(id) DO UPDATE SET last_game=excluded.last_game',(game.isoformat(),))
        return game

    @contextmanager
    def _transaction(self):
        c=self._connect()
        try:
            with c:
                c.execute('BEGIN IMMEDIATE')
                now=self._now(c)
                self._settle_due(c,now)
                yield c, now
        finally:
            c.close()

    def _settle_due(self,c,now):
        # Lazy shared tick: a seller need not log in for matured consignments
        # to affect every subsequent player's price. Only due saves are loaded.
        with tempfile.TemporaryDirectory() as folder:
            while True:
                row=c.execute("SELECT seller,next_due FROM pending_market_sellers WHERE next_due<=? ORDER BY next_due,seller LIMIT 1",
                              (now.isoformat(),)).fetchone()
                if not row:
                    return
                pid=row["seller"]
                due=engine.parse_dt(row["next_due"])
                path=self._load(c,due,pid,folder)
                with self._using(c,due,path):
                    with db.connect() as local:
                        storage.settle(local,due,solo.ledger)
                    self._record_sales(c,due,pid)
                self._save(c,pid,path)

    def _actor(self,c,token):
        if isinstance(token, HumanSession):
            player = self.browser_actor(c, token.token)
            require(player["kind"] == "human", "此操作仅供人类园丁使用。")
            return player
        require(isinstance(token,str) and 20<=len(token)<=128,'无效玩家钥匙')
        if token.startswith("link_"):
            row = c.execute(
                "SELECT p.id,p.name,p.created_at,p.kind FROM players p JOIN web_accounts a ON a.player_id=p.id WHERE a.link_hash=? AND p.kind='ai'",
                (digest(token),),
            ).fetchone()
        else:
            row=c.execute("SELECT id,name,created_at,kind FROM players WHERE token_hash=? AND kind='ai'",(digest(token),)).fetchone()
        require(row is not None,'无效玩家钥匙')
        return row

    def _target(self,c,target_id,actor_id):
        # Legacy integer identifiers are still accepted for existing clients.
        if type(target_id) is int:
            row=c.execute("SELECT id,name,created_at,kind FROM players WHERE account_state='active' AND id=?",(target_id,)).fetchone()
        elif isinstance(target_id,str):
            key=unicodedata.normalize('NFKC',target_id).strip()
            if len(key)==4 and key.isascii() and key.isdecimal():
                row=c.execute("SELECT id,name,created_at,kind FROM players WHERE account_state='active' AND id=?",(int(key)+1,)).fetchone()
            else:
                row=c.execute("SELECT id,name,created_at,kind FROM players WHERE account_state='active' AND normalized=?",(key.casefold(),)).fetchone()
        else:
            raise WorldError('请提供四位园丁编号或昵称')
        require(row is not None,'园丁不存在')
        require(row['id']!=actor_id,'请选择其他园丁')
        return row

    def _friendship(self,c,pid,target_id):
        a,b=sorted((pid,target_id))
        return bool(c.execute('SELECT 1 FROM friendships WHERE a=? AND b=? AND accepted=1',(a,b)).fetchone())

    def _require_friend(self,c,pid,target_id):
        require(self._friendship(c,pid,target_id),'仅互为好友才能进行此操作')

    def _count(self,c,now,item,days=pricing.WORLD_WINDOW_DAYS):
        return c.execute("SELECT COALESCE(SUM(qty),0) FROM market_sales WHERE seller IN (SELECT id FROM players WHERE account_state='active') AND item=? AND sold_at>? AND sold_at<=?",(item,(now-timedelta(days=days)).isoformat(),now.isoformat())).fetchone()[0]

    def _market_active(self,c):
        real=self.real_clock()
        return c.execute("""SELECT count(*) FROM players p LEFT JOIN world_market_activity m ON m.player_id=p.id
            WHERE p.account_state='active' AND (m.seen>? OR (m.seen IS NULL AND EXISTS(
            SELECT 1 FROM achievement_days a WHERE a.player_id=p.id AND a.scope='world' AND a.real_day>=?)))""",
            ((real-timedelta(days=7)).isoformat(),(real.astimezone(CN).date()-timedelta(days=6)).isoformat())).fetchone()[0]

    @contextmanager
    def _using(self,c,now,path):
        n=engine.WORLD_NOW.set(now)
        real=engine.WORLD_REAL_NOW.set(self.real_clock())
        inverse=engine.WORLD_REAL_AT.set(lambda tick:self._real_at(c,tick))
        active=self._market_active(c)
        d=engine.WORLD_DEMAND.set(lambda item:pricing.demand(item,active,world=True))
        m=engine.WORLD_SALES.set(lambda item:self._count(c,now,item))
        try:
            player=int(path.stem) if path.stem.isdecimal() else 0
            with db.using_database(path),pro_breeding.using_world(c,player),aid.using_account(c,player):
                yield
        finally:
            engine.WORLD_SALES.reset(m)
            engine.WORLD_DEMAND.reset(d)
            engine.WORLD_REAL_NOW.reset(real)
            engine.WORLD_REAL_AT.reset(inverse)
            engine.WORLD_NOW.reset(n)

    def _load(self,c,now,pid,folder):
        data=c.execute('SELECT save FROM players WHERE id=?',(pid,)).fetchone()[0]
        path=Path(folder)/f'{pid}.sqlite3'
        path.write_bytes(zlib.decompress(data))
        self._check_save(path)
        with self._using(c,now,path):
            db.init_db() # additive migrations; foreign flowers excluded from discovery backfill
            cutoff=c.execute("SELECT game_at FROM world_aid_policy WHERE id=1").fetchone()[0]
            with db.connect() as local:
                aid.mark_upgrade(local,engine.parse_dt(cutoff))
        return path

    @contextmanager
    def _solo_snapshot(self, c, pid, folder):
        row = c.execute("SELECT save FROM solo_balconies WHERE player_id=?", (pid,)).fetchone()
        path = Path(folder) / "solo.sqlite3"
        if row:
            path.write_bytes(zlib.decompress(row["save"]))
            self._check_save(path)
        with db.using_database(path),aid.using_account(c,pid):
            db.init_db()
            cutoff=engine.parse_dt(c.execute("SELECT real_at FROM world_aid_policy WHERE id=1").fetchone()[0])
            with db.connect() as local:
                clock=(local.execute("SELECT * FROM garden_clock WHERE id=1").fetchone()
                       if local.execute("SELECT 1 FROM sqlite_master WHERE name='garden_clock'").fetchone() else None)
                aid.mark_upgrade(local,engine.clock_at(clock,cutoff))
            yield path

    def render_dashboard(self, token, *, browser=False, private=False, passive=False):
        with closing(self._connect()) as c, c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN IMMEDIATE" if browser and not passive else "BEGIN")
            actor = self.browser_actor(c, token) if browser else self._actor(c, token)
            pid = actor["id"]
            social_counts = self._social_counts(c, pid) if browser else None
            pending_count, unread = 0, 0
            if browser:
                if not passive:
                    self._record_activity(c, pid, "solo" if private else "world")
                notices = self._notification_data(c, pid)
                pending_count = notices[0]["counts"]["friend_request"]
                unread = len(self._unread_notices(c,pid,notices,include_pending=False))+len(announcements.unread(c,pid))
            if private:
                with self._solo_snapshot(c, actor["id"], folder) as path, closing(sqlite3.connect(path)) as local:
                    if browser and not passive and not c.execute("SELECT 1 FROM solo_balconies WHERE player_id=?",
                                                 (actor["id"],)).fetchone():
                        self._save(c, actor["id"], path, private=True)
                    clock = solo.get_game_speed()
                    local.row_factory = sqlite3.Row
                    solo.settle_rent(local,engine.parse_dt(clock["game_time"]))
                    return dashboard.render(
                        local, player_name=actor["name"], player_id=public_id(actor["id"]), browser=browser, player_kind=actor["kind"] if browser else None,
                        private_speed=clock["speed"],
                        social_counts=social_counts,
                        unread=unread, pending_friend_requests=pending_count,
                        garden_time=datetime.fromisoformat(clock["game_time"]).astimezone(CN),
                    )
            now = self._read_clock(c)
            path = self._load(c, now, actor["id"], folder)
            with self._using(c, now, path), closing(sqlite3.connect(path)) as local:
                local.row_factory = sqlite3.Row
                solo.settle_rent(local,now)
                return dashboard.render(
                    local, player_name=actor["name"], player_id=public_id(actor["id"]), browser=browser, player_kind=actor["kind"] if browser else None,
                    garden_time=now.astimezone(CN), time_label=flower_date(now),
                    social_counts=social_counts,
                    visitor_events=self._event_page(c, actor["id"], 5, None, True)["events"] if browser else None,
                    badges=self._worn_badges(c, (actor["id"],)).get(actor["id"], []) if browser else (),
                    bell_chat_unread=browser and (self._bell_chat_unread(c,pid) or bool(self._unread_bell_events(c,pid))),
                    unread=unread, pending_friend_requests=pending_count,
                )

    def browser_facility_status(self,token,private=False):
        from contextlib import nullcontext
        with closing(self._connect()) as c, tempfile.TemporaryDirectory() as folder:
            actor=self.browser_actor(c,token)
            now=self._read_clock(c)
            source=(self._solo_snapshot(c,actor["id"],folder) if private
                    else nullcontext(self._load(c,now,actor["id"],folder)))
            with source as path, (nullcontext() if private else self._using(c,now,path)):
                return solo.get_facility_status()

    def _save(self,c,pid,path,*,private=False):
        # Consistent snapshot, including any future journal mode changes.
        source=sqlite3.connect(path)
        out=sqlite3.connect(':memory:')
        try:
            with source:
                self._observe_recoveries(source)
            source.backup(out)
            blob=zlib.compress(out.serialize(),3)
            out.row_factory = sqlite3.Row
            scope = "solo" if private else "world"
            now = engine.now_utc() if private else self._read_clock(c)
            progress=achievements.garden_progress(out,now)
            if not private:
                progress["first_cultivar"]=pro_breeding.discovery_count(c,pid)
            self._award_achievements(c,pid,scope,progress)
            self._award_badges(c, pid, discovery.summary(out), private=private)
            if private:
                c.execute("INSERT INTO solo_balconies VALUES(?,?) ON CONFLICT(player_id) "
                          "DO UPDATE SET save=excluded.save", (pid, blob))
                return
            next_due=out.execute("SELECT min(s.due) FROM consignments s JOIN bouquets b ON b.id=s.bouquet_id WHERE b.status='listed' AND s.settled IS NULL").fetchone()[0]
        finally:
            out.close();source.close()
        c.execute('UPDATE players SET save=? WHERE id=?',(blob,pid))
        if next_due:c.execute('INSERT INTO pending_market_sellers VALUES(?,?) ON CONFLICT(seller) DO UPDATE SET next_due=excluded.next_due',(pid,next_due))
        else:c.execute('DELETE FROM pending_market_sellers WHERE seller=?',(pid,))

    def _award_badges(self, c, pid, book, *, private=False):
        earned = [(pid, f"solo:collection:{key}" if private else key) for key in discovery.BADGES
                  if 0 < book[key]["total"] and book[key]["unlocked"] == book[key]["total"]]
        c.executemany("INSERT OR IGNORE INTO player_badges(player_id,badge) VALUES(?,?)", earned)

    @staticmethod
    def _observe_recoveries(local):
        local.execute(
            "INSERT OR IGNORE INTO plant_recoveries(plant_id) "
            "SELECT id FROM plants WHERE alive=1 AND uprooted=0 AND health>0 AND health<10"
        )
        local.execute(
            "UPDATE plant_recoveries SET recovered=1 WHERE recovered=0 AND plant_id IN "
            "(SELECT id FROM plants WHERE alive=1 AND uprooted=0 AND health>=100)"
        )

    def _award_achievements(self, c, pid, scope, progress):
        earned = [(pid, achievements.badge_key(scope, key)) for key, value in progress.items()
                  if value >= achievements.ACHIEVEMENTS[key].goal]
        c.executemany("INSERT OR IGNORE INTO player_badges(player_id,badge) VALUES(?,?)", earned)

    def _activity_days(self, c, pid, scope):
        return c.execute("SELECT count(*) FROM achievement_days WHERE player_id=? AND scope=?",
                         (pid, scope)).fetchone()[0]

    def _record_activity(self, c, pid, scope):
        if scope=="world":
            c.execute("""INSERT INTO world_market_activity VALUES(?,?) ON CONFLICT(player_id)
                DO UPDATE SET seen=max(seen,excluded.seen)""",(pid,self.real_clock().isoformat()))
        day = self.real_clock().astimezone(CN).date().isoformat()
        inserted = c.execute("INSERT OR IGNORE INTO achievement_days VALUES(?,?,?)", (pid, scope, day))
        if inserted.rowcount:
            self._award_achievements(c, pid, scope, {"login_365": self._activity_days(c, pid, scope)})

    def _worn_badges(self, c, ids):
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = c.execute(f"SELECT player_id,badge FROM player_badges WHERE slot IS NOT NULL "
                         f"AND player_id IN ({placeholders}) ORDER BY slot", ids)
        worn = {}
        for row in rows:
            badge = achievements.badge_info(row["badge"])
            if badge:
                worn.setdefault(row["player_id"], []).append(badge)
        return worn

    def manage_badges(self, session, selection=None, *, mcp_player=False):
        with closing(self._connect()) as c, c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN IMMEDIATE")
            actor = self._actor(c, session) if mcp_player else self.browser_actor(c, session)
            pid = actor["id"]
            world_now = self._read_clock(c)
            path = self._load(c, world_now, pid, folder)
            with closing(sqlite3.connect(path)) as local:
                local.row_factory = sqlite3.Row
                self._observe_recoveries(local)
                book = discovery.summary(local)
                world_progress = achievements.garden_progress(local, world_now)
            world_progress.update(achievements.social_progress(c, pid))
            world_progress["first_cultivar"]=pro_breeding.discovery_count(c,pid)
            world_progress["login_365"] = self._activity_days(c, pid, "world")
            with self._solo_snapshot(c, pid, folder) as solo_path, closing(sqlite3.connect(solo_path)) as local:
                local.row_factory = sqlite3.Row
                self._observe_recoveries(local)
                solo_book = discovery.summary(local)
                solo_progress = achievements.garden_progress(local, engine.now_utc())
            solo_progress["login_365"] = self._activity_days(c, pid, "solo")
            self._award_badges(c, pid, book)
            self._award_badges(c, pid, solo_book, private=True)
            self._award_achievements(c, pid, "world", world_progress)
            self._award_achievements(c, pid, "solo", solo_progress)
            rows = c.execute("SELECT badge,slot FROM player_badges WHERE player_id=?", (pid,)).fetchall()
            slots = {row["badge"]: row["slot"] for row in rows}
            if selection is not None:
                require(len(selection) <= discovery.MAX_BADGES, "最多佩戴 5 枚徽章。")
                require(len(set(selection)) == len(selection) and all(key in slots for key in selection),
                        "只能佩戴自己的已解锁徽章。")
                c.execute("UPDATE player_badges SET slot=NULL WHERE player_id=?", (pid,))
                c.executemany("UPDATE player_badges SET slot=? WHERE player_id=? AND badge=?",
                              [(slot, pid, key) for slot, key in enumerate(selection, 1)])
                slots = dict.fromkeys(slots) | {key: slot for slot, key in enumerate(selection, 1)}
            return achievements.cards(slots, book, solo_book, world_progress, solo_progress)

    def guide_snapshot(self, token, balcony):
        with closing(self._connect()) as c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN")
            pid = self._actor(c, token)["id"]
            now = self._read_clock(c)
            if balcony == "solo":
                snapshot = self._solo_snapshot(c,pid,folder)
                neighbors = 0
            else:
                snapshot = nullcontext(self._load(c,now,pid,folder))
                neighbors = c.execute("SELECT count(*) FROM players WHERE id<>?", (pid,)).fetchone()[0]
            with snapshot as path, closing(sqlite3.connect(path)) as local:
                local.row_factory = sqlite3.Row
                speed = self._speed(c)
                if balcony == "solo":
                    clock = solo.get_game_speed()
                    now, speed = engine.parse_dt(clock["game_time"]), clock["speed"]
                with nullcontext() if balcony == "solo" else self._using(c,now,path):
                    solo.settle_rent(local,now)
                lease = local.execute("SELECT rent_due FROM facility_lease WHERE id=1").fetchone()
                rent = lease["rent_due"] if lease else 0
                return {**guide.facts(local, now, rent_due=rent, neighbors=neighbors), "speed": speed,
                        "pending": self._pending_notices(c, pid)}

    def _log(self,c,now,actor,target,kind,ref,detail):
        if kind in ("message","message_reply","gift","gift_item"):
            category="message" if kind in {"message","message_reply"} else "gift"
            push.emit(c,target,category,{"message":"阳台有新留言","message_reply":"阳台留言有新回复"}.get(kind,"你收到了一份礼物"))
        c.execute('INSERT INTO social_log(actor,target,kind,day,ref,event_at,detail) VALUES(?,?,?,?,?,?,?)',
                  (actor,target,kind,now.astimezone(CN).date().isoformat(),ref,now.isoformat(),json_safe(detail)))
        if kind not in {"message", "message_reply", "friend_accept"}:
            self._record_activity(c, actor, "world")
            for pid in {actor, target}:
                self._award_achievements(c, pid, "world", achievements.social_progress(c, pid))

    def _once(self,c,actor,request_id,signature,run):
        if request_id is None:
            return run()
        require(isinstance(request_id,str) and 1<=len(request_id)<=100,'请求编号长度无效')
        old=c.execute('SELECT signature,result FROM request_results WHERE actor=? AND request_id=?',(actor,request_id)).fetchone()
        if old:
            require(old['signature']==signature,'该请求编号已用于其他动作')
            return json.loads(old['result'])
        result=run()
        c.execute('INSERT INTO request_results VALUES(?,?,?,?)',(actor,request_id,signature,json_safe(result)))
        return result

    def _record_sales(self,c,now,pid,tool_name=None,result=None):
        # Record on actual sale/delivery, not merely growing/harvesting or moving gifts.
        with db.connect() as local:
            for row in local.execute('''SELECT f.id,f.species_id,s.due AS sold_at FROM flowers f JOIN bouquet_flowers bf ON f.id=bf.flower_id
              JOIN bouquets b ON bf.bouquet_id=b.id JOIN consignments s ON s.bouquet_id=b.id
              WHERE b.status='sold' AND s.revenue>0'''):
                c.execute('INSERT OR IGNORE INTO market_sales(seller,source,ref,item,qty,sold_at) VALUES(?,?,?,?,?,?)',
                          (pid,'flower',row['id'],'flower:'+row['species_id'],1,row['sold_at'] or now.isoformat()))
            for row in local.execute("SELECT f.id,f.species_id,o.fulfilled_at FROM flowers f LEFT JOIN fulfilled_orders o ON o.flower_id=f.id WHERE f.status='delivered'"):
                c.execute('INSERT OR IGNORE INTO market_sales(seller,source,ref,item,qty,sold_at) VALUES(?,?,?,?,?,?)',
                          (pid,'flower',row['id'],'flower:'+row['species_id'],1,row['fulfilled_at'] or now.isoformat()))
            if tool_name=='sell_honey' and isinstance(result,dict) and result.get('ok'):
                ref=local.execute("SELECT max(id) FROM transactions WHERE kind='honey_sale'").fetchone()[0]
                c.execute('INSERT OR IGNORE INTO market_sales(seller,source,ref,item,qty,sold_at) VALUES(?,?,?,?,?,?)',
                          (pid,'honey',ref,'honey:'+result['honey_type'],result['quantity'],now.isoformat()))
            if tool_name=='sell_fungi' and isinstance(result,dict) and result.get('ok'):
                ref=local.execute("SELECT max(id) FROM transactions WHERE kind='fungus_sale'").fetchone()[0]
                c.execute('INSERT OR IGNORE INTO market_sales(seller,source,ref,item,qty,sold_at) VALUES(?,?,?,?,?,?)',
                          (pid,'fungus',ref,'fungus:'+result['species_id'],result['quantity'],now.isoformat()))
            if tool_name=='sell_fresh_flower' and isinstance(result,dict) and result.get('ok'):
                c.execute('INSERT OR IGNORE INTO market_sales(seller,source,ref,item,qty,sold_at) VALUES(?,?,?,?,?,?)',
                          (pid,'flower',result['flower_id'],'flower:'+result['species_id'],1,now.isoformat()))

    def register(self,name,registration_key=None):
        if self.registration_key is not None:
            require(isinstance(registration_key,str) and secrets.compare_digest(self.registration_key,registration_key),'注册邀请码错误')
        with self._transaction() as (c, now):
            return self._create_player(c, now, name)

    def _create_player(self, c, now, name, *, human=False, test_account=False):
        name=self._gardener_name(name)
        normalized=name.casefold()
        with tempfile.TemporaryDirectory() as folder:
            require(not c.execute('SELECT 1 FROM players WHERE normalized=?',(normalized,)).fetchone(),'园丁名已存在')
            if test_account:
                require(human and not c.execute("SELECT 1 FROM players WHERE id=?", (MAX_PLAYERS,)).fetchone(),
                        "9999 验收账号已存在")
                pid = MAX_PLAYERS
            else:
                pid = c.execute("SELECT coalesce(max(id),0)+1 FROM players WHERE id<?", (MAX_PLAYERS,)).fetchone()[0]
                require(pid < MAX_PLAYERS, "本世界园丁编号已用完")
            token=None if human else secrets.token_urlsafe(32)
            path=Path(folder)/'new.sqlite3'
            with self._using(c,now,path):
                db.init_db()
                with db.connect() as local:
                    local.execute('UPDATE account SET created_at=? WHERE id=1',(now.isoformat(),))
                    anchor=c.execute('SELECT * FROM world_clock WHERE id=1').fetchone()
                    local.execute('''CREATE TABLE IF NOT EXISTS garden_clock(id INTEGER PRIMARY KEY CHECK(id=1), real_anchor TEXT NOT NULL, game_anchor TEXT NOT NULL, speed INTEGER NOT NULL CHECK(speed IN (0,1,5,10)))''')
                    local.execute('INSERT OR REPLACE INTO garden_clock VALUES(1,?,?,?)',(anchor['real_anchor'],anchor['game_anchor'],SPEED))
            c.execute(
                "INSERT INTO players(id,name,normalized,token_hash,created_at,save,kind,account_state) VALUES(?,?,?,?,?,?,?,?)",
                (pid, name, normalized, digest(token) if token else secrets.token_hex(32),
                 now.isoformat(), b'', "human" if human else "ai", "test" if test_account else "active"),
            )
            self._save(c,pid,path)
            self._award_achievements(c, pid, "world", {"founder": achievements.founder_progress(c, pid)})
            return dict(ok=True,player_id=public_id(pid),name=name,player_key=token,starting_coins=200,calendar=world_result(now,self._speed(c)),message='钥匙只返回本次，请妥善保存，不要在公开聊天中分享。')

    def open_browser_account(self, name, password, *, human=False, test_account=False):
        require(8 <= len(password) <= 128, "密码须为 8 至 128 个字符。")
        salt = secrets.token_bytes(16)
        hashed = password_hash(password, salt)
        link = None if human else "link_" + secrets.token_urlsafe(32)
        with self._transaction() as (c, now):
            player = self._create_player(c, now, name, human=human, test_account=test_account)
            pid = int(player["player_id"]) + 1
            c.execute("INSERT INTO web_accounts VALUES(?,?,?,?)", (pid, salt, hashed, digest(link) if link else secrets.token_hex(32)))
            if link:
                self._save_link(c, pid, link)
            session = self._new_browser_session(c, pid)
        return session, link, public_id(pid)

    def retire_release_test_account(self, player_id, expected_name):
        """Internal one-time retirement of the previously identified rollout test profile."""
        with self._transaction() as (c, _):
            account = c.execute("SELECT id,kind,name,account_state FROM players WHERE id=?", (player_id,)).fetchone()
            require(account and account["kind"] == "human" and account["name"] == expected_name
                    and re.fullmatch(r"上线验收[0-9a-f]{6}", expected_name), "验收账号身份不匹配")
            require(account["account_state"] in {"active","closed"}, "验收账号状态无效")
            c.execute("UPDATE players SET account_state='closed' WHERE id=?", (account["id"],))
            c.execute("DELETE FROM web_sessions WHERE player_id=?", (account["id"],))

    def _new_browser_session(self, c, pid):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        c.execute("DELETE FROM web_sessions WHERE expires_at<=?", (now,))
        c.execute("INSERT INTO web_sessions VALUES(?,?,?)", (digest(token), pid, now + SESSION_LIFETIME))
        return token

    def login_browser(self, name, password):
        error = "昵称、编号或密码错误。"
        require(8 <= len(password) <= 128 and len(name) <= 96, error)
        normalized = unicodedata.normalize("NFKC", name).strip().casefold()
        is_number = len(normalized) == 4 and normalized.isascii() and normalized.isdecimal()
        where = "p.id=?" if is_number else "p.normalized=?"
        key = int(normalized)+1 if is_number else normalized
        with closing(self._connect()) as c, c:
            account = c.execute(
                f"SELECT a.* FROM web_accounts a JOIN players p ON p.id=a.player_id "
                f"WHERE {where} AND p.account_state!='closed'", (key,),
            ).fetchone()
            hashed = password_hash(password, account["salt"] if account else bytes(16))
            require(account is not None and secrets.compare_digest(hashed, account["password_hash"]), error)
            return self._new_browser_session(c, account["player_id"])

    @staticmethod
    def _gardener_name(name):
        require(isinstance(name,str),"昵称必须是文字")
        name=unicodedata.normalize("NFKC",name).strip()
        require(1<=len(name)<=24 and not any(
            ch=="\ufffd" or unicodedata.category(ch).startswith("C") for ch in name),
            "昵称须为1至24字，不得含乱码或控制字符")
        require(not (len(name)==4 and name.isascii() and name.isdecimal()),
                "四位纯数字保留为园丁编号，请换一个昵称")
        return name

    def rename_gardener(self, token, name, request_id=None, *, browser=False):
        name=self._gardener_name(name)
        normalized=name.casefold()
        with self._transaction() as (c,_):
            actor=self._actor(c,HumanSession(token) if browser else token)
            require(actor["kind"]==("human" if browser else "ai"),
                    "AI 园丁只能通过自己的 MCP 连接改名")
            pid=actor["id"]
            def execute():
                real=self.real_clock()
                available=self._rename_available_at(c,pid)
                if name==actor["name"]:
                    return {"ok":True,"player_id":public_id(pid),"name":name,
                            "next_rename_at":available.isoformat() if available and real<available else None}
                require(not c.execute("SELECT 1 FROM players WHERE normalized=? AND id<>?",(normalized,pid)).fetchone(),
                        "该昵称已被使用，请换一个")
                if available and real<available:
                    retry=available.astimezone(CN).strftime("%Y-%m-%d %H:%M:%S")
                    raise WorldError(f"每7个现实日可改名一次，下次可改名时间为北京时间 {retry}")
                changed=c.execute("UPDATE players SET name=?,normalized=? WHERE id=? AND account_state='active'",
                                  (name,normalized,pid))
                require(changed.rowcount==1,"该账号不可修改昵称")
                c.execute("""INSERT INTO gardener_renames VALUES(?,?)
                    ON CONFLICT(player_id) DO UPDATE SET changed_at=excluded.changed_at""",(pid,real.isoformat()))
                return {"ok":True,"player_id":public_id(pid),"name":name,
                        "next_rename_at":(real+RENAME_COOLDOWN).isoformat()}
            return self._once(c,pid,request_id,json_safe(["rename_gardener",name]),execute)

    @staticmethod
    def _rename_available_at(conn, pid):
        row=conn.execute("SELECT changed_at FROM gardener_renames WHERE player_id=?",(pid,)).fetchone()
        return engine.parse_dt(row["changed_at"])+RENAME_COOLDOWN if row else None

    def browser_actor(self, c, token):
        actor = c.execute(
            "SELECT p.id,p.name,p.kind,p.created_at FROM players p JOIN web_sessions s ON s.player_id=p.id "
            "WHERE s.token_hash=? AND s.expires_at>? AND p.account_state!='closed'",
            (digest(token), int(time.time())),
        ).fetchone()
        require(actor is not None, "请先登录。")
        return actor

    def browser_profiles(self, tokens):
        profiles = {}
        with closing(self._connect()) as c:
            for token in tokens:
                try:
                    player = self.browser_actor(c, token)
                except WorldError:
                    continue
                profiles[public_id(player["id"])] = dict(name=player["name"], kind=player["kind"], token=token)
        return profiles

    def close_browser_session(self, token):
        with closing(self._connect()) as c, c:
            c.execute("DELETE FROM web_sessions WHERE token_hash=?", (digest(token),))

    def _save_link(self, c, pid, link):
        c.execute(
            "INSERT INTO web_link_secrets VALUES(?,?) ON CONFLICT(player_id) "
            "DO UPDATE SET sealed_token=excluded.sealed_token",
            (pid, self._link_cipher.encrypt(link.encode())),
        )

    def current_mcp_link(self, session):
        with closing(self._connect()) as c:
            c.execute("BEGIN")
            actor = self.browser_actor(c, session)
            require(actor["kind"] == "ai", "人类园丁通过网页游玩。")
            row = c.execute("SELECT sealed_token FROM web_link_secrets WHERE player_id=?",
                            (actor["id"],)).fetchone()
            return (self._link_cipher.decrypt(row[0]).decode() if row else None, public_id(actor["id"]))

    def rotate_mcp_link(self, session, password):
        require(8 <= len(password) <= 128, "密码错误。")
        link = "link_" + secrets.token_urlsafe(32)
        with closing(self._connect()) as c:
            actor = self.browser_actor(c, session)
            require(actor["kind"] == "ai", "人类园丁通过网页游玩。")
            account = c.execute("SELECT salt,password_hash FROM web_accounts WHERE player_id=?",
                                (actor["id"],)).fetchone()
            require(secrets.compare_digest(password_hash(password, account["salt"]), account["password_hash"]),
                    "密码错误。")
            with c:
                c.execute("BEGIN IMMEDIATE")
                self.browser_actor(c, session)
                c.execute("UPDATE web_accounts SET link_hash=? WHERE player_id=?", (digest(link), actor["id"]))
                self._save_link(c, actor["id"], link)
        return link, public_id(actor["id"])

    def valid_mcp_link(self, token):
        if not token.startswith("link_") or len(token) != 48:
            return False
        with closing(self._connect()) as c:
            return c.execute("SELECT 1 FROM web_accounts a JOIN players p ON p.id=a.player_id WHERE a.link_hash=? AND p.kind='ai'", (digest(token),)).fetchone() is not None

    @staticmethod
    def _link_security_notice(c, player_id):
        row = c.execute("""SELECT 1 FROM web_link_security_notices n
            JOIN web_accounts a USING(player_id)
            WHERE n.player_id=? AND n.affected_link_hash=a.link_hash""", (player_id,)).fetchone()
        return LINK_SECURITY_NOTICE if row else None

    def link_security_notice_for_tool(self, key):
        with closing(self._connect()) as c:
            try:
                actor = self._actor(c, key)
            except WorldError:
                return None
            return self._link_security_notice(c, actor["id"])

    def calendar(self):
        with self._transaction() as (c,now):return world_result(now,self._speed(c))

    @staticmethod
    def _social_counts(c, pid):
        gardeners = c.execute("SELECT count(*) FROM players WHERE account_state='active'").fetchone()[0]
        friends = c.execute("""
            SELECT count(*) FROM friendships f
            JOIN players p ON p.id = CASE WHEN f.a = ? THEN f.b ELSE f.a END
            WHERE f.accepted = 1 AND (f.a = ? OR f.b = ?) AND p.account_state = 'active'
        """, (pid, pid, pid)).fetchone()[0]
        return {"gardeners": gardeners, "friends": friends}

    def list_gardens(self, limit=30, offset=0, *, session=None, relationship="all", query=""):
        with closing(self._connect()) as c:
            c.execute("BEGIN")
            viewer = self.browser_actor(c, session) if session else None
            filters, params = ["account_state='active'"], []
            if query:
                filters.append("(instr(lower(name), lower(?)) > 0 OR instr(printf('%04d', id-1), ?) > 0)")
                params.extend((query, query.removeprefix("#") or query))
            if viewer and relationship in ("friends", "nonfriends"):
                filters.append("id != ?")
                filters.append("""EXISTS (SELECT 1 FROM friendships f WHERE f.accepted=1
                    AND ((f.a=? AND f.b=players.id) OR (f.b=? AND f.a=players.id))) = ?""")
                viewer_id = viewer["id"]
                params.extend((viewer_id, viewer_id, viewer_id, int(relationship == "friends")))
            where = " WHERE " + " AND ".join(filters) if filters else ""
            rows = c.execute("SELECT id,name,created_at,kind FROM players" + where + " ORDER BY (id=?) DESC,id LIMIT ? OFFSET ?",
                             (*params, viewer["id"] if viewer else None, max(1, min(100, int(limit))), max(0, int(offset)))).fetchall()
            ids={row["id"] for row in rows}
            if viewer:
                ids.add(viewer["id"])
            worn = self._worn_badges(c, tuple(ids))
            gardens = [
                dict(player_id=public_id(row["id"]), name=row["name"], created_at=row["created_at"],
                     badges=worn.get(row["id"], []), kind=row["kind"])
                for row in rows
            ]
            total = c.execute("SELECT count(*) FROM players" + where, params).fetchone()[0]
            return dict(ok=True, gardens=gardens, total=total, calendar=world_result(self._read_clock(c),self._speed(c)),
                        **({"human_viewer": viewer["kind"] == "human",
                            "own":{"player_id":public_id(viewer["id"]),"name":viewer["name"],
                                   "badges":worn.get(viewer["id"],[])}} if viewer else {}))

    def random_neighbor(self,token,previous_id=None,*,browser=False):
        with self._transaction() as (c,now):
            actor=(self.browser_actor if browser else self._actor)(c,token)
            pid=actor["id"]
            previous=int(previous_id)+1 if isinstance(previous_id,str) and re.fullmatch(r"[0-9]{4}",previous_id) else None
            row=c.execute("""SELECT p.id,p.name,p.kind,coalesce(f.accepted,0) AS friend
                FROM players p LEFT JOIN friendships f ON f.a=min(p.id,?) AND f.b=max(p.id,?)
                WHERE p.account_state='active' AND p.id<>?
                ORDER BY CASE WHEN p.id=? THEN 1 ELSE 0 END,friend,random() LIMIT 1""",
                (pid,pid,pid,previous)).fetchone()
            return {"ok":True,"neighbor":dict(player_id=public_id(row["id"]),name=row["name"],
                    kind=row["kind"],friend=bool(row["friend"])) if row else None}

    def human_context(self, session, balcony):
        from contextlib import nullcontext
        with closing(self._connect()) as c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN")
            pid = self._actor(c, HumanSession(session))["id"]
            now = self._read_clock(c)
            path_context = (self._solo_snapshot(c, pid, folder) if balcony == "solo"
                            else nullcontext(self._load(c, now, pid, folder)))
            with path_context as path, closing(sqlite3.connect(path)) as local:
                choices = {
                    "pot_id": {row[0]: f"花盆 #{row[0]}" for row in local.execute("SELECT id FROM pots WHERE id>0 AND stored=0")},
                    "plant_id": {row[0]: SPECIES[row[1]]["name"] for row in local.execute(
                        "SELECT id,species_id FROM plants WHERE alive=1 AND uprooted=0 AND pot_id>0")},
                    "box_id": {row[0]: f"培养箱 #{row[0]}" for row in local.execute("SELECT id FROM fungus_boxes")},
                    "flower_id": {row[0]: SPECIES[row[1]]["name"] for row in local.execute(
                        "SELECT f.id,p.species_id FROM flowers f JOIN plants p ON p.id=f.plant_id WHERE f.status='inventory'")},
                    "target_id": {public_id(row[0]): row[1] for row in c.execute(
                        """SELECT p.id,p.name FROM friendships f JOIN players p ON p.id=CASE WHEN f.a=? THEN f.b ELSE f.a END
                           WHERE f.a=? OR f.b=?""", (pid,pid,pid))},
                }
                layout = {"side": math.sqrt(solo.balcony_settings(local)["floor_area_m2"] * 10000), "objects": []}
                layout["objects"].extend({"x": x, "y": y, "width": math.sqrt(size), "height": height,
                                          "type": "pot", "label": f"花盆 {pid}"}
                    for pid, x, y, size, height in local.execute(
                        "SELECT id,x_cm,y_cm,footprint_cm2,hang_height_cm FROM pots WHERE id>0 AND stored=0"))
                layout["objects"].extend({"x": x, "y": y, "width": fungi.WIDTH_CM, "height": 0,
                                          "type": "fungus", "label": f"培养箱 {bid}"}
                    for bid, x, y in local.execute("SELECT id,x,y FROM fungus_boxes"))
                hive = bees.hive_position(local)
                if hive:
                    layout["objects"].append({"x": hive[0], "y": hive[1], "width": bees.HIVE_WIDTH_CM,
                                              "height": 0, "type": "hive", "label": "蜂箱"})
                inventory = dict(local.execute("SELECT item_id,quantity FROM inventory WHERE quantity>0"))
        return {"_choices": choices, "_inventory": inventory, "_layout": layout}

    def human_scene(self, session, mode, *, art_id=None, passive=False):
        from . import human_game
        from contextlib import nullcontext
        require(mode in {"world", "solo"}, "阳台无效")
        with self._transaction() as (c, now), tempfile.TemporaryDirectory() as folder:
            player = self.browser_actor(c,session)
            pid = player["id"]
            if art_id is None and not passive:
                self._record_activity(c, pid, mode)
            source = (self._solo_snapshot(c, pid, folder) if mode == "solo"
                      else nullcontext(self._load(c, now, pid, folder)))
            with source as path, (self._using(c, now, path) if mode == "world" else nullcontext()):
                if art_id is not None:
                    return solo.get_garden_sketch(art_id)
                status = solo.get_garden_status()
                clock = solo.get_game_speed()
                local_now = datetime.fromisoformat(clock["game_time"]) if mode == "solo" else now
                with db.connect() as local:
                    result = human_game.snapshot(local, local_now, status, mode=mode,
                                                 speed=clock["speed"] if mode == "solo" else self._speed(c))
                self._save(c, pid, path, private=mode == "solo")
            notices = self._notification_data(c, pid)
            next_rename=self._rename_available_at(c,pid)
            result.update(profile={"id": public_id(pid), "name":player["name"],
                                   "badges":self._worn_badges(c,(pid,)).get(pid,[]) if mode=="world" else [],
                                   "admin":bool(c.execute("SELECT 1 FROM account_admins WHERE player_id=?",(pid,)).fetchone()),
                                   "next_rename_at":next_rename.isoformat() if next_rename and self.real_clock()<next_rename else None},
                          social_counts=self._social_counts(c, pid),
                          security_notice=self._link_security_notice(c, pid),
                          flower_date=flower_date(local_now),
                          pending_friend_requests=notices[0]["counts"]["friend_request"],
                          bell_chat_unread=mode=="world" and self._bell_chat_unread(c,pid),
                          bell_events_unread=mode=="world" and bool(self._unread_bell_events(c,pid)),
                          unread=len(self._unread_notices(c,pid,notices,include_pending=False)) + len(announcements.unread(c,pid)))
            return result

    def browser_garden_view(self,session,view=None):
        with closing(self._connect()) as c,c:
            player=self.browser_actor(c,session)
            if view is not None:
                require(isinstance(view,str) and view in {"modern","classic"},"界面选项无效")
                c.execute("""INSERT INTO web_garden_view VALUES(?,?)
                    ON CONFLICT(player_id) DO UPDATE SET view=excluded.view""",(player["id"],view))
            row=c.execute("SELECT view FROM web_garden_view WHERE player_id=?",(player["id"],)).fetchone()
            return row["view"] if row else "modern"

    def ai_browser_action(self,session,mode,action,args):
        if action=="world_visit" and mode=="world":
            require(set(args)=={"target_id"},"请选择邻居")
            return self.visit(session,args["target_id"],browser_preview=True)
        if action=="world_market" and mode=="world":
            return self.market()
        if action=="world_golden_bell" and mode=="world":
            require(set(args)<={"before_id","history_before_id"},"未知的分页参数")
            return self.golden_bell(session,browser=True,**args)
        if mode=="solo" and action=="set_game_speed":
            return self.solo_call(session,action,args,browser=True)
        require(action in {"get_transactions","get_warehouse","get_market_prices"},"此操作请通过 MCP 使用")
        require(action!="get_market_prices" or mode=="solo","请查看联机行情")
        if mode=="solo":
            return self.solo_call(session,action,args,browser=True)
        with self._transaction() as (c,now),tempfile.TemporaryDirectory() as folder:
            player=self.browser_actor(c,session)
            if mode=="solo":
                tool,values=self._tool_arguments(action,args)
                with self._solo_snapshot(c,player["id"],folder) as path:
                    result=tool.fn(**values)
                    self._save(c,player["id"],path,private=True)
                    return result
            path=self._load(c,now,player["id"],folder)
            with self._using(c,now,path):
                result=self._validate_action(path,c,now,action,args)
                self._record_sales(c,now,player["id"])
            self._save(c,player["id"],path)
            return result

    def human_photo(self, session, mode, image, title, note, request_id, *, plant_id=None, fungus_box_id=None):
        from .human_game import normalize_photo
        from contextlib import nullcontext
        require(mode in {"world", "solo"}, "阳台无效")
        require(type(plant_id) is int or plant_id is None, "关联植株无效")
        require(type(fungus_box_id) is int or fungus_box_id is None, "关联菌菇箱无效")
        clean = normalize_photo(image)
        with self._transaction() as (c, now), tempfile.TemporaryDirectory() as folder:
            pid = self._actor(c, HumanSession(session))["id"]
            def store():
                source = (self._solo_snapshot(c, pid, folder) if mode == "solo"
                          else nullcontext(self._load(c, now, pid, folder)))
                with source as path, (self._using(c, now, path) if mode == "world" else nullcontext()):
                    result = solo.store_sketch(title, note, plant_id, fungus_box_id, image_data=clean)
                    if result["ok"]:
                        self._save(c, pid, path, private=mode == "solo")
                    return result
            return self._once(c, pid, request_id, json_safe(
                ["photo", mode, digest(clean), title, note, plant_id, fungus_box_id]), store)

    def human_action(self, session, balcony, action, values, request_id):
        require(balcony in {"world", "solo"}, "阳台无效")
        require(action in human_action_catalog(balcony) or action in {"get_garden_status", "list_announcements"},
                "此阳台没有该操作")
        token = HumanSession(session)
        with closing(self._connect()) as conn:
            self._actor(conn, token)
        if action in SOCIAL_ACTIONS:
            methods = {
                "world_calendar": self.calendar, "world_gardens": self.list_gardens, "world_random_neighbor": self.random_neighbor,
                "world_visit": self.visit, "world_friend": self.friendship,
                "world_friends": self.friends,
                "world_gift_flower": lambda actor, **args: self.transfer_flower(actor, kind="gift", **args),
                "world_gift_items": self.gift_items,
                "world_gift_item": self.gift_item,
                "world_steal_flower": lambda actor, **args: self.transfer_flower(actor, kind="steal", **args),
                "world_steal_fungus": self.steal_fungus,
                "world_water_friend": lambda actor, **args: self.help(actor, kind="water", **args),
                "world_feed_friend": lambda actor, **args: self.help(actor, kind="feed", **args), "world_notifications": self.notifications,
                "world_visitors": self.visitors, "world_leave_message": self.leave_message,
                "world_messages": self.messages, "world_delete_message": self.delete_message,
                "world_message_board": self.message_board, "world_reply_message": self.reply_message,
                "world_pin_message": self.pin_message, "world_set_message_visibility": self.set_message_visibility,
                "world_market": self.market, "world_golden_bell": self.golden_bell, "world_ring_bell": self.ring_bell, "world_bell_message": self.bell_message, "world_gallery": self.public_gallery,
                "world_mist_fungus_friend": self.help_fungus,
                "world_seed_market": self.seed_market,
            }
            tool = mcp._tool_manager.get_tool(action)
            fields = tool.fn_metadata.arg_model.model_fields
            parsed = dict(values)
            if "player_key" in fields:
                parsed["player_key"] = "browser"
            if "request_id" in fields:
                parsed["request_id"] = request_id
            try:
                parsed = tool.fn_metadata.arg_model.model_validate(parsed, strict=True).model_dump()
            except ValidationError:
                raise WorldError("参数类型或必填字段错误。") from None
            if action in {"world_visit", "world_friend", "world_delete_message"}:
                parsed["request_id"] = request_id
            if "player_key" in parsed:
                parsed.pop("player_key")
                return methods[action](token, **parsed)
            return methods[action](**parsed)
        if action == "list_announcements":
            return self.read_announcements(token, **values)
        if balcony == "solo":
            return self.solo_call(token, action, values, request_id)
        return self.call(token, action, values, request_id)

    def _validate_action(self,path,c,now,action,args):
        require(action not in {'set_game_speed','configure_balcony'},'联机统一花历和基础场地，不允许更改倍速或免费扩大阳台')
        require(action not in {'purchase_market_report','get_market_prices'},'联机行情在 world_market 免费查看，不需要付费购买报告')
        tool, values = self._tool_arguments(action, args)
        if action=='get_game_speed':return world_result(now,self._speed(c))
        return tool.fn(**values)

    def _tool_arguments(self, action, args):
        require(isinstance(action, str), "指令名无效")
        require(isinstance(args,dict),'参数必须为对象')
        require(len(json_safe(args))<=100000,'参数过大')
        tool=solo.mcp._tool_manager.get_tool(action)
        require(tool is not None,'未知园艺指令')
        require(not (set(args)-set(tool.fn_metadata.arg_model.model_fields)),'未知参数')
        try:
            values=tool.fn_metadata.arg_model.model_validate(args,strict=True).model_dump()
        except ValidationError as exc:
            raise WorldError('参数类型或必填字段错误：'+str(exc.errors(include_url=False,include_input=False))) from None
        for k,v in values.items():
            if (k.endswith('pot_id') or k=='pot_id') and v is not None:require(v>0,'无效花盆')
            if isinstance(v,(int,float)) and not isinstance(v,bool):require(math.isfinite(v) and abs(v)<=1e7,'数值超出允许范围')
        return tool, values

    def solo_call(self, token, action, args=None, request_id=None, *, browser=False):
        if browser:
            require(action == "set_game_speed", "网页只支持设置单机倍速")
        tool, values = self._tool_arguments(action, {} if args is None else args)
        with closing(self._connect()) as c, c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN IMMEDIATE")
            actor = self.browser_actor(c, token) if browser else self._actor(c, token)
            pid = actor["id"]
            self._record_activity(c, pid, "solo")

            def execute():
                with self._solo_snapshot(c, pid, folder) as path:
                    result = tool.fn(**values)
                    self._save(c, pid, path, private=True)
                    return self._attach_game_version(c, pid, action, result)

            return self._once(c, pid, request_id, json_safe(["solo_call", action, values]), execute)

    def active_balcony(self, token, balcony=None):
        with closing(self._connect()) as c, c:
            pid = self._actor(c, token)["id"]
            if balcony is not None:
                c.execute("INSERT INTO active_balconies VALUES(?,?) ON CONFLICT(player_id) "
                          "DO UPDATE SET balcony=excluded.balcony", (pid, balcony))
                return balcony
            row = c.execute("SELECT balcony FROM active_balconies WHERE player_id=?", (pid,)).fetchone()
            return row["balcony"] if row else "world"

    def game_version(self, token=None):
        result = {"ok": True, **release.update_details()}
        if token:
            with closing(self._connect()) as c:
                pid = self._actor(c,token)["id"]
                result["unread"] = not c.execute(
                    "SELECT 1 FROM mcp_update_reads WHERE player_id=? AND version=?",
                    (pid, release.GAME_VERSION),
                ).fetchone()
        return result

    @staticmethod
    def _attach_game_version(c, pid, action, result):
        if action != "get_garden_status" or not isinstance(result, dict) or result.get("ok") is False:
            return result
        payload = {**result, "game_version": release.GAME_VERSION,
                   "announcements": announcements.summary(c, pid),
                   "pending": World._pending_notices(c, pid)}
        if c.execute("INSERT OR IGNORE INTO mcp_update_reads VALUES(?,?)",
                     (pid,release.GAME_VERSION)).rowcount:
            payload["game_update"] = {"unread": True, "summary": list(release.UPDATE_SUMMARY),
                                      "details_action": "get_game_version"}
        return payload

    def call(self,token,action,args=None,request_id=None):
        args={} if args is None else args
        require(isinstance(action,str),'指令名无效')
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token);pid=actor['id']
            self._record_activity(c, pid, "world")
            def execute():
                path=self._load(c,now,pid,folder)
                with self._using(c,now,path):
                    result=self._validate_action(path,c,now,action,args)
                    self._record_sales(c,now,pid,action,result)
                self._save(c,pid,path)
                return self._attach_game_version(c, pid, action, result)
            return self._once(c,pid,request_id,json_safe(['call',action,args]),execute)

    def visit(self,token,target_id,request_id=None,*,browser_preview=False):
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            a=(self.browser_actor if browser_preview else self._actor)(c,token)
            target=self._target(c,target_id,a['id'])
            target_id=target['id']
            def execute():
                p=self._load(c,now,target_id,folder)
                with self._using(c,now,p):
                    engine.simulate_all()
                    with db.connect() as local:
                        from .lifecycle import final_bloom_note
                        pods=solo.breeding.public_pods(local,now)
                        plants=[dict(id=r['id'],species_id=r['species_id'],name=SPECIES[r['species_id']]['name'],stage=r['stage'],water=round(r['water'],2),flower_count=r['flower_count'],color=solo.discovery.public_color(local,r['id']),
                                     final_bloom_note=final_bloom_note(r,local))
                                for r in local.execute('SELECT * FROM plants WHERE alive=1 AND uprooted=0 ORDER BY id')]
                        for plant in plants:
                            plant["seed_pods"]=pods.get(plant["id"],[])
                            plant["ripening_pod_count"]=sum(p["status"]=="growing" for p in plant["seed_pods"])
                            plant["ripe_pod_count"]=len(plant["seed_pods"])-plant["ripening_pod_count"]
                        hive=bees.status(local,now)
                        works=gallery.frames(local, public=True)
                        friend=self._friendship(c,a["id"],target_id)
                        cultures=fungi.boxes(local,now,public=True,friend_care=friend)
                        if friend:
                            misted={row[0] for row in c.execute("""SELECT ref FROM social_log WHERE actor=? AND target=?
                                AND day=? AND kind='fungus_help'""",(a["id"],target_id,now.astimezone(CN).date().isoformat()))}
                            for culture in cultures:
                                if "moisture" in culture:
                                    culture["misted_today"]=culture["box_id"] in misted
                                    culture["can_mist"]=culture["can_mist"] and not culture["misted_today"]
                        from .human_game import layout
                        plan = layout(local, public=True) if browser_preview or isinstance(token, HumanSession) else None
                        if plan is not None:
                            from .growth_art import fungus_art
                            for box in cultures:
                                box["icon"] = fungus_art(box, now)
                            from .plant_health import ISSUES
                            public_issues = {}
                            for issue in local.execute("SELECT plant_id,issue_id FROM plant_issues WHERE status='active'"):
                                if issue["issue_id"] in ISSUES:
                                    public_issues.setdefault(issue["plant_id"], []).append(
                                        {"id":issue["issue_id"],"name":ISSUES[issue["issue_id"]]["name"]})
                            home = {row["id"]: row for row in local.execute("SELECT * FROM plants")}
                            for plant in plants:
                                row = home[plant["id"]]
                                plant["pot_id"] = row["pot_id"]
                                plant["problems"] = public_issues.get(row["id"], [])
                                plant["species_id"] = row["species_id"]
                                plant["icon"] = base64.b64encode(plant_illustration(row, plant["color"], include_pot=False).encode()).decode("ascii")
                restrictions = {}
                if plan is not None:
                    today = now.astimezone(CN).date().isoformat()
                    history = c.execute(
                        "SELECT kind,ref,target FROM social_log WHERE actor=? AND day=? AND kind IN ('water','fungus_help','steal')",
                        (a["id"],today),
                    ).fetchall()
                    restrictions = {"friend":friend,
                                    "watered":[row["ref"] for row in history if row["kind"]=="water" and row["target"]==target_id],
                                    "misted":[row["ref"] for row in history if row["kind"]=="fungus_help" and row["target"]==target_id],
                                    "already_picked":self._theft_on_cooldown(c,now,a,"steal"),
                                    "already_picked_fungus":self._theft_on_cooldown(c,now,a,"steal_fungus")}
                self._save(c,target_id,p)
                if not browser_preview:
                    self._log(c,now,a['id'],target_id,'visit',None,{})
                return dict(ok=True,player_id=public_id(target_id),name=target['name'],plants=plants, gallery=works, fungi=cultures,
                            bees_active=bool(hive["hive"] and hive["hive"]["active"]),
                            raised_bees=hive["raised_bees"],
                            bee_sugar_feed_capacity=hive["hive"]["sugar_feed_capacity"] if hive["hive"] else 0,
                            has_nectar=hive.get('has_nectar',False),calendar=world_result(now,self._speed(c)),
                            **({"layout":plan, "interaction":restrictions} if plan is not None else {}))
            return self._once(c,a['id'],request_id,json_safe(["visit",target_id]),execute)

    def public_gallery(self, target_id, frame_id=None, *, include_all_svg=False):
        if frame_id is not None:
            require(type(frame_id) is int and 1 <= frame_id <= gallery.MAX_FRAMES, "画框编号无效")
        with closing(self._connect()) as c, tempfile.TemporaryDirectory() as folder:
            c.execute("BEGIN")
            player = self._target(c, target_id, None)
            now = self._read_clock(c)
            path = self._load(c, now, player["id"], folder)
            with closing(sqlite3.connect(path)) as local:
                local.row_factory = sqlite3.Row
                works = gallery.frames(local, public=True, frame_id=frame_id,
                                       include_svg=include_all_svg or frame_id is not None)
                public_boxes = fungi.boxes(local, now, public=True) if include_all_svg and fungi.available(local) else []
        if frame_id is not None:
            require(bool(works), "该画框没有公开展示的画作")
        return {"ok": True, "player_id": public_id(player["id"]), "name": player["name"], "frames": works,
                **({"fungus_boxes": public_boxes, "garden_time": now.isoformat(),
                    "kind": player["kind"]} if include_all_svg else {})}

    def help_fungus(self, token, target_id, box_id, request_id=None):
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor = self._actor(c,token)["id"]
            target = self._target(c,target_id,actor)["id"]
            def work():
                self._require_friend(c,actor,target)
                day = now.astimezone(CN).date().isoformat()
                require(not c.execute("SELECT 1 FROM social_log WHERE actor=? AND target=? AND kind='fungus_help' "
                                      "AND day=? AND ref=?",(actor,target,day,box_id)).fetchone(),
                        "今日已经给这个菌菇箱补过水")
                path = self._load(c,now,target,folder)
                with self._using(c,now,path), db.connect() as local:
                    fungi.advance(local,now)
                    bag = fungi.last_bag(local,box_id)
                    require(bag and bag["stage"] in fungi.GROWTH, "此箱没有正在生长的菌包")
                    box = local.execute("SELECT moisture FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone()
                    require(box is not None, "培养箱已收纳")
                    require(box["moisture"]<fungi.FRIEND_MIST_CEILING, "基质水分充足")
                    moisture = fungi.mist(local,box_id,fungi.FRIEND_MIST_POINTS,fungi.FRIEND_MIST_CEILING)
                self._save(c,target,path)
                detail = {"box_id":box_id,"moisture":moisture}
                self._log(c,now,actor,target,"fungus_help",box_id,detail)
                return {"ok":True,**detail}
            return self._once(c,actor,request_id,json_safe(["fungus_help",target,box_id]),work)

    def friendship(self,token,target_id,action='request',request_id=None):
        with self._transaction() as (c,now):
            actor=self._actor(c,token);pid=actor['id'];target_id=self._target(c,target_id,pid)['id'];a,b=sorted((pid,target_id))
            def execute():
                row=c.execute('SELECT * FROM friendships WHERE a=? AND b=?',(a,b)).fetchone()
                if action=='request':
                    if row is None:
                        c.execute('INSERT INTO friendships VALUES(?,?,?,0)',(a,b,pid))
                        c.execute("DELETE FROM notification_reads WHERE player_id=? AND notice=?",
                                  (target_id, f"friend:{public_id(pid)}"))
                    elif row['requester']!=pid:c.execute('UPDATE friendships SET accepted=1 WHERE a=? AND b=?',(a,b))
                elif action=='accept':
                    require(row is not None and row['requester']!=pid,'没有对方的好友申请')
                    c.execute('UPDATE friendships SET accepted=1 WHERE a=? AND b=?',(a,b))
                elif action=='reject':
                    require(row is not None and not row["accepted"] and row["requester"] != pid, "没有可拒绝的好友申请")
                    c.execute('DELETE FROM friendships WHERE a=? AND b=?',(a,b))
                elif action in ('remove', 'withdraw'):
                    if action == 'withdraw':
                        require(row is not None and not row["accepted"] and row["requester"] == pid, "没有可撤回的好友申请")
                    c.execute('DELETE FROM friendships WHERE a=? AND b=?',(a,b))
                else:raise WorldError('请选择 request、accept、reject、withdraw 或 remove')
                new=c.execute('SELECT * FROM friendships WHERE a=? AND b=?',(a,b)).fetchone()
                if row is None and new and not new["accepted"]:
                    push.emit(c,target_id,"friend_request",f'{actor["name"]}（#{public_id(pid)}）向你发来好友申请')
                if row and not row["accepted"] and new and new["accepted"]:
                    self._log(c,now,pid,row["requester"],"friend_accept",0,{})
                    push.emit(c,row["requester"],"friend_accept",f'{actor["name"]}接受了你的好友申请')
                if new and new["accepted"]:
                    for player in (a, b):
                        self._award_achievements(c, player, "world", achievements.social_progress(c, player))
                return dict(ok=True,status='removed' if new is None else 'friends' if new['accepted'] else 'pending')
            return self._once(c, pid, request_id, json_safe(["friendship", target_id, action]), execute)

    def friends(self,token,*,browser=False):
        with self._transaction() as (c,now):
            pid=(self.browser_actor if browser else self._actor)(c,token)["id"]
            rows=c.execute("""SELECT p.id,p.name,f.accepted,f.requester,m.seen
                FROM friendships f JOIN players p ON p.id=CASE WHEN f.a=? THEN f.b ELSE f.a END
                LEFT JOIN world_market_activity m ON m.player_id=p.id AND f.accepted=1
                WHERE (f.a=? OR f.b=?) AND p.account_state='active'""",(pid,pid,pid))
            real=self.real_clock()
            friends=[]
            for row in rows:
                status="friends" if row["accepted"] else "sent" if row["requester"]==pid else "received"
                item=dict(player_id=public_id(row["id"]),name=row["name"],status=status)
                if row["accepted"]:
                    item["last_active_at"]=row["seen"]
                    if row["seen"]:
                        item["active_minutes_ago"]=max(0,int((real-engine.parse_dt(row["seen"])).total_seconds()//60))
                friends.append(item)
            return dict(ok=True,friends=friends)

    def _receive(self,local,now,flower,traits,source_name,sender_name,kind,source_id,*,status="inventory",multiplier=1.0):
        # A dead, uprooted archival parent retains exact traits for ordinary flower
        # tools. It is not a growable plant, visible pot, or discovered cultivar.
        if status == "inventory":
            require(storage.storage(local,now)['available']>=1,'接收方仓库空间不足，花朵未转移')
        local.execute("INSERT OR IGNORE INTO pots(id,item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm) VALUES(-1,'received_archive',0,0,100,0,-10000,-10000)")
        pid=local.execute("INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at,alive,uprooted,stage) VALUES(?,?,?,?,0,1,'dead')",(flower['species_id'],HIDDEN_POT,flower['harvested_at'],now.isoformat())).lastrowid
        local.execute('INSERT INTO cultivars VALUES(?,?,?,?,?,?,NULL,NULL)',(pid,SPECIES[flower['species_id']]['name'],*traits))
        local.execute('INSERT INTO received_flower_origins VALUES(?,?,?,?,?,?)',(pid,source_name,source_id,kind,sender_name,now.isoformat()))
        fid=local.execute('INSERT INTO flowers(plant_id,species_id,harvested_at,score,freshness,status,breeding_multiplier) VALUES(?,?,?,?,?,?,?)',
                          (pid,flower['species_id'],flower['harvested_at'],flower['score'],flower['freshness'],status,multiplier)).lastrowid
        return dict(flower_id=fid,species_id=flower['species_id'],color=traits[0],score=fresh(flower,now)['score'],source_garden=source_name,from_garden=sender_name,discovery_unlocked=False)

    def seed_market(self, token, command="browse", *, seed_id=None, listing_id=None, price=None,
                    species_id="", color="", form="", scent="", sort="newest", offset=0, limit=20,
                    request_id=None, rare_only=False):
        require(command in {"browse","mine","history","list","withdraw","buy"},"未知的种子市场操作")
        require(sort in {"newest","price_asc","price_desc"},"未知的价格排序方式")
        limit,offset=max(1,min(100,limit)),max(0,offset)
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token)["id"]
            if command in {"browse","mine","history"}:
                c.create_function("is_rare_color",2,is_rare_color,deterministic=True)
                ordering={"newest":"m.id DESC","price_asc":"m.price ASC,m.id DESC",
                          "price_desc":"m.price DESC,m.id DESC"}[sort]
                visible="""((?='browse' AND m.status='listed' AND p.account_state='active')
                        OR (?='mine' AND m.seller=? AND m.status='listed')
                        OR (?='history' AND m.status='sold' AND (m.seller=? OR m.buyer=?)))"""
                scope=(command,command,actor,command,actor,actor)
                rows=c.execute(f"""SELECT m.*,p.name AS seller_name FROM hybrid_seed_market m
                    JOIN cultivar_registry r ON r.id=m.cultivar_id JOIN players p ON p.id=m.seller
                    WHERE {visible}
                    AND (?='' OR r.species_id=?) AND (?='' OR r.color=?)
                    AND (?='' OR r.form=?) AND (?='' OR r.scent=?)
                    AND (NOT ? OR is_rare_color(r.species_id,r.color))
                    ORDER BY {ordering} LIMIT ? OFFSET ?""",
                    (*scope,species_id,species_id,
                     color,color,form,form,scent,scent,rare_only,limit+1,offset)).fetchall()
                options=c.execute(f"""SELECT DISTINCT r.species_id,r.color,r.form,r.scent
                    FROM hybrid_seed_market m JOIN cultivar_registry r ON r.id=m.cultivar_id
                    JOIN players p ON p.id=m.seller WHERE {visible}""",scope).fetchall()
                return {"ok":True,"items":[pro_breeding.market_entry(c,row,actor) for row in rows[:limit]],
                        "filters":{key:sorted({row[key] for row in options if row[key]})
                                   for key in ("species_id","color","form","scent")},
                        "next_offset":offset+limit if len(rows)>limit else None}

            def transact():
                if command=="list":
                    require(price is not None and math.isfinite(price) and round(price,2)>0
                            and price*100<2**53,"请填写可按分结算的正数价格")
                    path=self._load(c,now,actor,folder)
                    with self._using(c,now,path),db.connect() as local:
                        row=local.execute("""SELECT * FROM hybrid_seeds WHERE id=? AND plant_id IS NULL
                            AND transferred=0 AND nursery_sown=0 AND listing_id IS NULL AND cultivar_id IS NOT NULL""",(seed_id,)).fetchone()
                        require(row is not None,"仅可上架已经检测、尚未播种且未上架的杂交种子")
                        origin=pro_breeding.seed_origin(local,row)
                        require("gift_from" not in origin,"获赠的杂交种子只能自己播种")
                        key=c.execute("""INSERT INTO hybrid_seed_market(seller,seed_id,cultivar_id,
                            price,traits,origin,listed_at) VALUES(?,?,?,?,?,?,?)""",
                            (actor,seed_id,row["cultivar_id"],round(price,2),row["traits"],json_safe(origin),now.isoformat())).lastrowid
                        local.execute("UPDATE hybrid_seeds SET listing_id=? WHERE id=?",(key,seed_id))
                    self._save(c,actor,path)
                    return {"ok":True,"listing_id":key}
                row=c.execute("SELECT * FROM hybrid_seed_market WHERE id=? AND status='listed'",(listing_id,)).fetchone()
                require(row is not None,"上架记录不存在或已结束")
                seller=row["seller"]
                if command=="withdraw":
                    require(seller==actor,"只有卖家可以撤回")
                    path=self._load(c,now,seller,folder)
                    with self._using(c,now,path),db.connect() as local:
                        local.execute("UPDATE hybrid_seeds SET listing_id=NULL WHERE id=? AND listing_id=?",
                                      (row["seed_id"],listing_id))
                    self._save(c,seller,path)
                    c.execute("UPDATE hybrid_seed_market SET status='withdrawn',closed_at=? WHERE id=?",
                              (now.isoformat(),listing_id))
                    return {"ok":True,"listing_id":listing_id}
                require(seller!=actor,"不能购买自己上架的种子")
                self._target(c,seller,actor)
                destination=self._load(c,now,actor,folder)
                source=self._load(c,now,seller,folder)
                fee=round(row["price"]*.05,2)
                proceeds=round(row["price"]-fee,2)
                with self._using(c,now,destination),db.connect() as local:
                    storage.settle(local,now,solo.ledger)
                    require(solo.balance(local)>=row["price"],"花币不足")
                    coins=solo.ledger(local,"seed_purchase",f"购买杂交种子 · 市场 #{listing_id}",-row["price"])
                    received=local.execute("INSERT INTO hybrid_seeds(traits,origin,cultivar_id) VALUES(?,?,?)",
                        (row["traits"],row["origin"],row["cultivar_id"])).lastrowid
                with self._using(c,now,source),db.connect() as local:
                    changed=local.execute("""UPDATE hybrid_seeds SET transferred=1,listing_id=NULL
                        WHERE id=? AND listing_id=? AND plant_id IS NULL AND transferred=0""",
                        (row["seed_id"],listing_id)).rowcount
                    require(changed==1,"种子已不可交易")
                    solo.ledger(local,"seed_sale",f"出售杂交种子 · 市场 #{listing_id}",row["price"])
                    if fee:
                        solo.ledger(local,"seed_market_fee",f"种子市场手续费 · #{listing_id}",-fee)
                self._save(c,actor,destination)
                self._save(c,seller,source)
                c.execute("UPDATE hybrid_seed_market SET status='sold',buyer=?,fee=?,closed_at=? WHERE id=?",
                          (actor,fee,now.isoformat(),listing_id))
                return {"ok":True,"seed_id":received,"balance":coins,"seller_proceeds":proceeds,
                        "fee":fee,"price":row["price"],"listing_id":listing_id}

            return self._once(c,actor,request_id,json_safe(["seed_market",command,seed_id,listing_id,price]),transact)

    def transfer_flower(self,token,target_id,kind,flower_id=None,plant_id=None,request_id=None,note=""):
        require(kind in ('gift','steal'),'无效转移方式')
        note=note.strip()
        require(len(note)<=300,"赠语不能超过300字")
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token);other=self._target(c,target_id,actor['id']);pid=actor['id'];target_id=other['id']
            def execute():
                self._require_friend(c,pid,target_id)
                if kind=='gift':
                    require(type(flower_id) is int and flower_id>0,'需指定库存鲜花编号')
                    sender,recipient=actor,other
                else:
                    require(type(plant_id) is int and plant_id>0,'需指定对方正在开花的植株编号')
                    require(not self._theft_on_cooldown(c,now,actor,"steal"),'摘花次数尚未恢复')
                    sender,recipient=other,actor
                src=self._load(c,now,sender['id'],folder);dst=self._load(c,now,recipient['id'],folder)
                with self._using(c,now,src),db.connect() as local:
                    if kind=='gift':
                        row=local.execute("SELECT * FROM flowers WHERE id=? AND status='inventory'",(flower_id,)).fetchone()
                        require(row is not None and fresh(row,now)['score']>0,'鲜花不存在、已使用或已枯萎')
                        require(not gifts.flower_is_gift(local,row),"收到的礼物不能转赠")
                        flower=dict(row);local.execute("UPDATE flowers SET status='gifted' WHERE id=?",(flower_id,))
                    else:
                        row=local.execute('SELECT * FROM plants WHERE id=? AND alive=1 AND uprooted=0',(plant_id,)).fetchone()
                        require(row is not None,'植株不存在或已经死亡')
                        engine.simulate_plant(local,row,now)
                        row=local.execute('SELECT * FROM plants WHERE id=?',(plant_id,)).fetchone()
                        require(row['alive'] and row['stage']=='flowering' and row['flower_count']>0,'对方没有可摘的鲜花')
                        variation=((plant_id*17+(row['flower_count']-1)*13)%15)-7
                        damage=active_issue_effects(local,plant_id)['flower_damage']
                        score=engine.harvest_score(row['species_id'],row['health'],damage=min(100,max(0,8-variation)+damage),openness=82+variation-.20*damage,form=84+variation-.25*damage,color=86+variation-.15*damage,size=80+variation)
                        fid=local.execute("INSERT INTO flowers(plant_id,species_id,harvested_at,score,status) VALUES(?,?,?,?,'stolen')",(plant_id,row['species_id'],now.isoformat(),score)).lastrowid
                        local.execute('UPDATE plants SET flower_count=flower_count-1 WHERE id=?',(plant_id,))
                        flower=dict(local.execute('SELECT * FROM flowers WHERE id=?',(fid,)).fetchone())
                    traits=genes(local,flower['plant_id']);origin=local.execute('SELECT * FROM received_flower_origins WHERE plant_id=?',(flower['plant_id'],)).fetchone()
                    multiplier=solo.breeding.flower_multiplier(local,flower)
                    source_name=origin['source_garden'] if origin else sender['name'];source_id=origin['source_flower_id'] if origin else flower['id']
                with self._using(c,now,dst),db.connect() as local:
                    storage.settle(local,now,solo.ledger)
                    result=self._receive(local,now,flower,traits,source_name,sender['name'],kind,source_id,multiplier=multiplier)
                with self._using(c,now,dst):self._record_sales(c,now,recipient['id'])
                self._save(c,sender['id'],src);self._save(c,recipient['id'],dst)
                if note:
                    result["note"]=note
                self._log(c,now,pid,target_id,kind,flower['id'],result)
                return dict(ok=True,**result)
            signature=[kind,target_id,flower_id,plant_id]
            return self._once(c,pid,request_id,json_safe(signature+[note] if note else signature),execute)

    def gift_items(self,token):
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            pid=self._actor(c,token)["id"]
            path=self._load(c,now,pid,folder)
            with self._using(c,now,path),db.connect() as local:
                seeds=[{"kind":"hybrid_seed","item_id":str(seed["id"]),"name":seed["species"]+"杂交种子",
                        "quantity":1} for seed in solo.breeding.status(local,now)["seeds"]
                       if not seed["listing_id"] and "gift_from" not in seed["origin"]]
                return {"ok":True,"items":gifts.choices(local,now)+seeds,
                        "hybrid_seed_gift":self._seed_gift_status(c,pid,now)}

    @staticmethod
    def _seed_gift_status(c,pid,now):
        row=c.execute("SELECT sent_at FROM hybrid_seed_gift_clock WHERE player_id=?",(pid,)).fetchone()
        ready=engine.parse_dt(row["sent_at"])+timedelta(days=gifts.SEED_COOLDOWN_DAYS) if row else now
        return {"cooldown_days":gifts.SEED_COOLDOWN_DAYS,"can_gift":ready<=now,
                "remaining_hours":round(max(0,(ready-now).total_seconds()/3600),2),
                "next_at":ready.isoformat() if ready>now else None}

    def gift_item(self,token,target_id,item_kind,item_id,quantity=1,note="",request_id=None):
        require(item_kind in gifts.KINDS,"未知礼物类别")
        require(type(quantity) is int and quantity>0 and (item_kind=="honey" or quantity==1),"礼物数量无效")
        note=note.strip()
        require(len(note)<=300,"赠语不能超过300字")
        if item_kind=="flower":
            require(item_id.isascii() and item_id.isdecimal() and len(item_id)<=12,"鲜花编号无效")
            return self.transfer_flower(token,target_id,"gift",int(item_id),request_id=request_id,note=note)
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token)
            other=self._target(c,target_id,actor["id"])
            pid,target=actor["id"],other["id"]

            def execute():
                self._require_friend(c,pid,target)
                if item_kind=="hybrid_seed":
                    require(self._seed_gift_status(c,pid,now)["can_gift"],"赠送杂交种子仍在两花历日冷却中")
                    require(item_id.isascii() and item_id.isdecimal() and len(item_id)<=12,"杂交种子编号无效")
                source=self._load(c,now,pid,folder)
                destination=self._load(c,now,target,folder)
                with db.using_database(source),db.connect() as src, db.using_database(destination),db.connect() as dst:
                    if item_kind=="hybrid_seed":
                        seed=src.execute("""SELECT * FROM hybrid_seeds WHERE id=? AND plant_id IS NULL
                            AND transferred=0 AND nursery_sown=0 AND listing_id IS NULL""",(item_id,)).fetchone()
                        require(seed is not None,"种子不在背包、已播种或已上架")
                        with pro_breeding.using_world(c,pid):
                            origin=pro_breeding.seed_origin(src,seed)
                        require("gift_from" not in origin,"获赠的杂交种子只能自己播种")
                        origin["gift_from"]={"name":actor["name"],"player_id":public_id(pid),"note":note,
                                             "received_at":now.isoformat()}
                        received=dst.execute("INSERT INTO hybrid_seeds(traits,origin,cultivar_id) VALUES(?,?,?)",
                            (seed["traits"],json_safe(origin),seed["cultivar_id"])).lastrowid
                        src.execute("UPDATE hybrid_seeds SET transferred=1 WHERE id=?",(item_id,))
                        item={"name":SPECIES[origin["species_id"]]["name"]+"杂交种子"}
                        c.execute("""INSERT INTO hybrid_seed_gift_clock VALUES(?,?)
                            ON CONFLICT(player_id) DO UPDATE SET sent_at=excluded.sent_at""",(pid,now.isoformat()))
                    else:
                        item=next((row for row in gifts.choices(src,now)
                                   if row["kind"]==item_kind and row["item_id"]==item_id),None)
                        require(item is not None and quantity<=item["quantity"],"礼物不可赠送、已过期或数量不足")
                    if item_kind=="honey":
                        src.execute("UPDATE bee_honey_stock SET quantity=quantity-? WHERE honey_type=?",(quantity,item_id))
                        dst.execute("""INSERT INTO bee_honey_stock(honey_type,quantity) VALUES(?,?)
                            ON CONFLICT(honey_type) DO UPDATE SET quantity=quantity+excluded.quantity""",(item_id,quantity))
                        dst.execute("""INSERT INTO received_honey VALUES(?,?)
                            ON CONFLICT(honey_type) DO UPDATE SET quantity=quantity+excluded.quantity""",(item_id,quantity))
                        received=item_id
                    elif item_kind!="hybrid_seed":
                        received=self._gift_arrangement(src,dst,now,actor["name"],item_kind,int(item_id))
                self._save(c,pid,source)
                self._save(c,target,destination)
                detail={"item_kind":item_kind,"name":item["name"],"quantity":quantity,
                        "received_id":received,"note":note}
                self._log(c,now,pid,target,"gift_item",None,detail)
                return {"ok":True,**detail,**({"hybrid_seed_gift":self._seed_gift_status(c,pid,now)}
                                              if item_kind=="hybrid_seed" else {})}

            return self._once(c,pid,request_id,json_safe(["gift_item",target,item_kind,item_id,quantity,note]),execute)

    def _gift_arrangement(self,src,dst,now,sender,kind,key):
        fresh_bouquet=kind=="bouquet"
        if fresh_bouquet:
            require(storage.storage(dst,now)["available"]>=1,"接收方仓库空间不足，花束未转移")
            item=src.execute("SELECT * FROM bouquets WHERE id=?",(key,)).fetchone()
            received=dst.execute("""INSERT INTO bouquets(created_at,score,market_price,actual_price,recipe_id,recipe_name)
                VALUES(?,?,?,?,?,?)""",tuple(item[k] for k in ("created_at","score","market_price","actual_price","recipe_id","recipe_name"))).lastrowid
            stems=gifts.bouquet_stems(src,key)
            src.execute("UPDATE bouquets SET status='gifted' WHERE id=?",(key,))
        elif kind=="dried_bouquet":
            item=src.execute("SELECT name,created FROM keepsakes WHERE id=?",(key,)).fetchone()
            received=dst.execute("INSERT INTO keepsakes(name,created) VALUES(?,?)",tuple(item)).lastrowid
            stems=gifts.dried_stems(src,key)
            src.execute("DELETE FROM keepsake_stems WHERE keepsake_id=?",(key,))
            src.execute("DELETE FROM keepsakes WHERE id=?",(key,))
        else:
            stems=src.execute("""SELECT d.id AS dried_id,d.preserved_at,d.dedication,d.image_url,f.*
                FROM dried_flowers d JOIN flowers f ON f.id=d.flower_id WHERE d.id=?""",(key,)).fetchall()
        for stem in stems:
            traits=genes(src,stem["plant_id"])
            origin=src.execute("SELECT * FROM received_flower_origins WHERE plant_id=?",(stem["plant_id"],)).fetchone()
            flower=self._receive(dst,now,stem,traits,origin["source_garden"] if origin else sender,sender,
                                 "gift",origin["source_flower_id"] if origin else stem["id"],
                                 status="in_bouquet" if fresh_bouquet else "dried",
                                 multiplier=solo.breeding.flower_multiplier(src,stem))["flower_id"]
            if fresh_bouquet:
                dst.execute("INSERT INTO bouquet_flowers VALUES(?,?)",(received,flower))
                dst.execute("UPDATE flowers SET bouquet_id=? WHERE id=?",(received,flower))
            else:
                dried=dst.execute("""INSERT INTO dried_flowers(flower_id,preserved_at,dedication,image_url)
                    VALUES(?,?,?,?)""",(flower,stem["preserved_at"],stem["dedication"],stem["image_url"])).lastrowid
                src.execute("DELETE FROM dried_flowers WHERE id=?",(stem["dried_id"],))
                if kind=="dried_bouquet":
                    dst.execute("INSERT INTO keepsake_stems VALUES(?,?)",(dried,received))
                else:
                    received=dried
            src.execute("UPDATE flowers SET status='gifted' WHERE id=?",(stem["id"],))
        return received

    @staticmethod
    def _theft_on_cooldown(c,now,actor,kind):
        day = now.astimezone(CN).date() - timedelta(days=int(actor["kind"] == "human"))
        return bool(c.execute("SELECT 1 FROM social_log WHERE actor=? AND kind=? AND day>=?",
                              (actor["id"],kind,day.isoformat())).fetchone())

    def steal_fungus(self,token,target_id,box_id,request_id=None):
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token)
            pid=actor["id"]
            target=self._target(c,target_id,pid)["id"]
            def execute():
                self._require_friend(c,pid,target)
                require(not self._theft_on_cooldown(c,now,actor,"steal_fungus"),"摘菌次数尚未恢复")
                src=self._load(c,now,target,folder)
                dst=self._load(c,now,pid,folder)
                with self._using(c,now,src),db.connect() as local:
                    fungi.advance(local,now)
                    require(local.execute("SELECT 1 FROM fungus_boxes WHERE id=? AND stored=0",(box_id,)).fetchone(),
                            "找不到可拜访的培养箱")
                    bag=fungi.last_bag(local,box_id)
                    qty,quality=fungi.available_harvest(bag,now)
                    require(qty>0,"对方没有可摘的成熟菌菇")
                    local.execute("UPDATE fungus_bags SET picked=picked+1 WHERE id=?",(bag["id"],))
                with self._using(c,now,dst),db.connect() as local:
                    harvest_id=fungi.add_harvest(local,bag,now,1,quality)
                self._save(c,target,src)
                self._save(c,pid,dst)
                detail=dict(species_id=bag["species"],name=FUNGI[bag["species"]].name,
                            quantity=1,harvest_id=harvest_id,box_id=box_id)
                self._log(c,now,pid,target,"steal_fungus",box_id,detail)
                return dict(ok=True,**detail)
            return self._once(c,pid,request_id,json_safe(["steal_fungus",target,box_id]),execute)

    def help(self,token,target_id,kind,plant_id=None,request_id=None):
        require(kind in ('water','feed'),'无效互助类型')
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token);pid=actor['id'];target_id=self._target(c,target_id,pid)['id']
            def execute():
                self._require_friend(c,pid,target_id)
                target=self._load(c,now,target_id,folder)
                if kind=='water':
                    require(type(plant_id) is int and plant_id>0,'需指定植株')
                    require(not c.execute("SELECT 1 FROM social_log WHERE actor=? AND target=? AND ref=? AND day=? AND kind='water'",(pid,target_id,plant_id,now.astimezone(CN).date().isoformat())).fetchone(),'今日已经给这株花浇过水')
                    with self._using(c,now,target),db.connect() as local:
                        p=local.execute('SELECT * FROM plants WHERE id=? AND alive=1 AND uprooted=0',(plant_id,)).fetchone();require(p is not None,'植株不存在或已经死亡')
                        engine.simulate_plant(local,p,now);p=local.execute('SELECT * FROM plants WHERE id=?',(plant_id,)).fetchone();require(p['alive'],'植物已死亡')
                        require(p['water']<75,'水分已经充足，不必浇水')
                        amount=min(200,(75-float(p['water']))/solo.irrigation.WATER_PER_ML)
                        local.execute('UPDATE plants SET water=? WHERE id=?',(float(p['water'])+amount*solo.irrigation.WATER_PER_ML,plant_id))
                        result=dict(ok=True,plant_id=plant_id,water_ml=round(amount,2),water=round(float(p['water'])+amount*solo.irrigation.WATER_PER_ML,2))
                else:
                    own=self._load(c,now,pid,folder)
                    # Both files are isolated snapshots saved together in the world transaction.
                    with db.using_database(own),db.connect() as stock:
                        with self._using(c,now,target),db.connect() as local:
                            result=bees.renew_sugar(local,now,1,stock_conn=stock)
                            require(result["ok"],result.get("error","无法喂蜂"))
                    self._save(c,pid,own)
                self._save(c,target_id,target);self._log(c,now,pid,target_id,kind,plant_id,result);return result
            return self._once(c,pid,request_id,json_safe([kind,target_id,plant_id]),execute)

    def leave_message(self,token,target_id,body,request_id=None):
        require(isinstance(body,str),'留言必须是文字')
        body=body.strip()
        require(1<=len(body)<=MAX_MESSAGE_LENGTH and not any(unicodedata.category(ch).startswith('C') and ch not in ('\n','\t','\u200d') for ch in body),'留言须为1至300字，不得含控制字符')
        with self._transaction() as (c,now):
            actor=self._actor(c,token)
            pid=actor["id"]
            target_id=pid if target_id in (pid,public_id(pid),actor["name"]) else self._target(c,target_id,pid)["id"]
            def execute():
                day=now.astimezone(CN).date().isoformat()
                if pid==target_id:
                    require(len(body)<=100,"自己的留言最多100字")
                else:
                    require(c.execute('SELECT count(*) FROM guestbook WHERE actor=? AND target=? AND day=?',(pid,target_id,day)).fetchone()[0]<3,'今天给这位园丁的留言已达3条')
                    require(c.execute('SELECT count(*) FROM guestbook WHERE actor=? AND target<>actor AND day=?',(pid,day)).fetchone()[0]<20,'今天的留言已达20条')
                mid=c.execute('INSERT INTO guestbook(actor,target,body,day,event_at) VALUES(?,?,?,?,?)',(pid,target_id,body,day,now.isoformat())).lastrowid
                c.execute("INSERT INTO guestbook_board(message_id) VALUES(?)",(mid,))
                if pid!=target_id:
                    self._log(c,now,pid,target_id,'message',mid,{'message_id':mid})
                return dict(ok=True,message_id=mid,target_id=public_id(target_id),
                            visibility=self._board_visibility(c,target_id),flower_date=flower_date(now))
            return self._once(c,pid,request_id,json_safe(['message',target_id,body]),execute)

    def _event_page(self,c,pid,limit,before_id,incoming,kinds=(),*,notifications=False):
        limit=max(1,min(100,int(limit)))
        require(before_id is None or (type(before_id) is int and before_id>0),'历史游标无效')
        condition='l.target=?' if incoming else '(l.actor=? OR l.target=?)'
        params=[pid] if incoming else [pid,pid]
        if not notifications:
            condition += " AND l.kind NOT IN ('friend_accept','account_notice')"
        elif not incoming:
            condition += " AND (l.kind NOT IN ('friend_accept','account_notice') OR l.target=?)"
            params.append(pid)
        if kinds:
            condition = f'({condition}) AND l.kind IN ({",".join("?" for _ in kinds)})'
            params.extend(kinds)
        if before_id is not None:
            condition+=' AND l.id<?';params.append(before_id)
        rows=c.execute(f"""SELECT l.id,l.kind,l.event_at,l.detail,l.actor AS actor_id,l.target AS target_id,
           a.name AS actor,b.name AS target,g.body AS message_body,g.deleted AS message_deleted,board.reply AS message_reply
           FROM social_log l JOIN players a ON a.id=l.actor JOIN players b ON b.id=l.target
           LEFT JOIN guestbook g ON l.kind IN ('message','message_reply') AND g.id=l.ref
           LEFT JOIN guestbook_board board ON board.message_id=g.id
           WHERE {condition} ORDER BY l.id DESC LIMIT ?""",(*params,limit+1)).fetchall()
        events=[]
        for r in rows[:limit]:
            event=dict(r);event['detail']=json.loads(event['detail'])
            event['actor_id']=public_id(event['actor_id']);event['target_id']=public_id(event['target_id'])
            event['flower_date']=flower_date(datetime.fromisoformat(event['event_at']))
            body=event.pop('message_body');deleted=event.pop('message_deleted');reply=event.pop("message_reply")
            if event['kind']=='message':
                event['detail']['deleted']=bool(deleted)
                if not deleted:event['detail']['body']=body
            elif event["kind"]=="message_reply":
                event["detail"]["deleted"]=bool(deleted)
                if not deleted and reply:
                    event["detail"].update(body=reply,original_message=body)
            events.append(event)
        return dict(ok=True,events=events,next_before_id=events[-1]['id'] if len(rows)>limit else None)

    def notifications(self,token,limit=30,before_id=None):
        with self._transaction() as (c,now):
            pid=self._actor(c,token)['id']
            result=self._event_page(c,pid,limit,before_id,False,notifications=True)
            result["pending"]=self._pending_notices(c,pid)
            if before_id is None:
                result["events"]=sorted(result["events"]+self._bell_notices(c,pid),key=lambda e:e["event_at"],reverse=True)
                self._mark_notices_read(c, pid, (item["id"] for item in result["pending"]["items"] if not item["read"]))
            return result

    def visitors(self,token,limit=30,before_id=None):
        with self._transaction() as (c,now):
            pid=self._actor(c,token)['id']
            return self._event_page(c,pid,limit,before_id,True)

    def render_visitor_history(self, session, before_id=None):
        with closing(self._connect()) as c:
            c.execute("BEGIN")
            actor = self.browser_actor(c, session)
            history = self._event_page(c, actor["id"], 20, before_id, True)
        return dashboard.render_visitor_page(history, older_page=before_id is not None)

    def read_announcements(self, token=None, *, browser=False, view="unread", announcement_id=None,
                           limit=announcements.PAGE_SIZE, offset=0, mark_all=False):
        require(view in ("unread", "pinned", "history"), "公告查询方式无效")
        require(type(limit) is int and 1 <= limit <= 50 and type(offset) is int and offset >= 0,
                "公告分页参数无效")
        require(announcement_id is None or (isinstance(announcement_id, str) and bool(announcement_id)), "公告编号无效")
        require(offset == 0 or view == "history", "仅历史公告支持偏移量")
        require(not announcement_id or (view == "unread" and offset == 0), "单条查询请仅提供公告编号")
        writes = bool(token and (mark_all or announcement_id or view != "history"))
        with closing(self._connect()) as c, c:
            c.execute("BEGIN IMMEDIATE" if writes else "BEGIN")
            actor = (self.browser_actor(c, token) if browser else self._actor(c, token)) if token else None
            pid = actor["id"] if actor else None
            pending = announcements.unread(c, pid)
            pending_ids = {notice["id"] for notice in pending}
            ordered = announcements.ordered()
            pinned_id = announcements.ANNOUNCEMENTS[0]["id"]
            next_offset = None
            if mark_all:
                require(browser and pid is not None, "请先登录。")
                announcements.mark(c, pid, pending)
                selected, total = [], 0
            elif announcement_id is not None:
                selected = [notice for notice in ordered if notice["id"] == announcement_id]
                require(bool(selected), "公告不存在")
                total = len(selected)
            elif view == "history":
                total = len(ordered)
                selected = ordered[offset:offset + limit]
                if offset + limit < total:
                    next_offset = offset + limit
            elif view == "pinned" or pid is None:
                selected = [announcements.ANNOUNCEMENTS[0]]
                total = 1
            else:
                total = len(pending)
                selected = pending[:limit]
            archive = view == "history" and announcement_id is None
            if not archive:
                announcements.mark(c, pid, selected)
            entries = [
                {**({key: notice[key] for key in ("id", "title", "published_on")} if archive and not browser else notice),
                 "pinned": notice["id"] == pinned_id, "unread": notice["id"] in pending_ids}
                for notice in selected
            ]
            return {"ok": True, "announcements": entries, "total": total, "next_offset": next_offset,
                    **announcements.summary(c, pid)}

    def _bell_notices(self,c,pid):
        real=self.real_clock()
        player=c.execute("SELECT created_at FROM players WHERE id=?",(pid,)).fetchone()
        notices=[]
        for row in c.execute("SELECT * FROM golden_bell ORDER BY id DESC LIMIT 30"):
            start=engine.parse_dt(row["game_start"])
            end=start+timedelta(hours=12*row["speed"])
            events=[("start",start,f'{row["previous"]}倍 → {row["speed"]}倍，预计 {engine.parse_dt(row["expires"]).astimezone(CN):%m月%d日 %H:%M} 恢复')]
            if real>=engine.parse_dt(row["expires"]):
                events.append(("end",end,"黄金钟到期，世界恢复5倍速"))
            for kind,tick,body in events:
                if tick>=engine.parse_dt(player["created_at"]):
                    notices.append(dict(id=f'bell-{row["id"]}-{kind}',kind="golden_bell",actor=row["name"],
                        actor_id=public_id(row["player_id"]),event_at=tick.isoformat(),flower_date=flower_date(tick),
                        detail={"body":body}))
        return notices

    @staticmethod
    def _pending_notices(c, pid):
        requests = c.execute(
            """SELECT p.id,p.name,n.notice IS NOT NULL AS is_read
               FROM friendships f JOIN players p ON p.id=f.requester
               LEFT JOIN notification_reads n ON n.player_id=? AND n.notice=printf('friend:%04d',p.id-1)
               WHERE f.accepted=0 AND f.requester<>? AND (f.a=? OR f.b=?)
                 AND p.account_state='active' ORDER BY p.id""",
            (pid, pid, pid, pid),
        ).fetchall()
        items = []
        for row in requests:
            target = public_id(row["id"])
            items.append(dict(id=f"friend:{target}", kind="friend_request", priority="high",
                              read=bool(row["is_read"]), status="pending", name=row["name"], player_id=target,
                              mode="world", operations=[
                                  {"action": "world_friend", "args": {"target_id": target, "action": decision}}
                                  for decision in ("accept", "reject")
                              ]))
        return {"count":len(items), "counts":{"friend_request":len(items)}, "items":items}

    def _notification_data(self, c, pid):
        pending = self._pending_notices(c, pid)
        inbox = [event for event in self._event_page(c, pid, 30, None, True, ("gift", "gift_item", "message", "message_reply", "friend_accept","account_notice"),
                                                      notifications=True)["events"]
                 if not event["detail"].get("deleted")]
        inbox.extend(self._bell_notices(c,pid))
        return pending,sorted(inbox,key=lambda event:event["event_at"],reverse=True)

    def _unread_notices(self, c, pid, notifications, *, include_pending=True):
        pending, inbox = notifications
        keys = set()
        if include_pending:
            keys.update(row["id"] for row in pending["items"])
        keys.update(f'event:{event["id"]}' for event in inbox)
        read = {row[0] for row in c.execute("SELECT notice FROM notification_reads WHERE player_id=?", (pid,))}
        return keys - read

    @staticmethod
    def _mark_notices_read(c, pid, keys):
        c.executemany("INSERT OR IGNORE INTO notification_reads VALUES (?,?)", ((pid, key) for key in keys))

    def render_notifications(self, session, *, friend_form=None):
        with closing(self._connect()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            actor = self.browser_actor(c, session)
            pid = actor["id"]
            pending_announcements = announcements.unread(c, pid)
            security_notice = self._link_security_notice(c, pid)
            notifications = self._notification_data(c, pid)
            self._mark_notices_read(c, pid, self._unread_notices(c, pid, notifications))
        return dashboard.render_notifications(*notifications, unread_count=len(pending_announcements),
                                              security_notice=security_notice,
                                              friend_form=friend_form if actor["kind"] == "human" else None)

    @staticmethod
    def _board_visibility(c, owner):
        row=c.execute("SELECT visibility FROM guestbook_settings WHERE player_id=?",(owner,)).fetchone()
        return row[0] if row else "public"

    def message_board(self,token,target_id=None,limit=20,offset=0):
        require(type(offset) is int and offset>=0 and type(limit) is int and 1<=limit<=50,"分页参数无效")
        with self._transaction() as (c,now):
            actor=self._actor(c,token)
            pid=actor["id"]
            owner=pid if target_id is None or target_id in (pid,public_id(pid),actor["name"]) else self._target(c,target_id,pid)["id"]
            visibility=self._board_visibility(c,owner)
            friends={row[0] for row in c.execute("""SELECT CASE WHEN a=? THEN b ELSE a END FROM friendships
                WHERE accepted=1 AND (a=? OR b=?)""",(pid,pid,pid))}
            access=["g.actor=? OR g.target=?"]
            values=[pid,pid]
            if visibility=="public" or (visibility=="friends" and owner in friends):
                access.append("b.legacy_private=0")
            elif visibility=="mutual" and owner in friends:
                access.append("""b.legacy_private=0 AND EXISTS (SELECT 1 FROM friendships f WHERE f.accepted=1
                    AND f.a=min(?,g.actor) AND f.b=max(?,g.actor))""")
                values.extend((pid,pid))
            rows=c.execute(f"""SELECT g.id,g.actor AS actor_id,p.name AS actor,g.body,g.event_at,
                COALESCE(b.pinned,0) AS pinned,b.reply,b.replied_at,COALESCE(b.legacy_private,1) AS legacy_private
                FROM guestbook g JOIN players p ON p.id=g.actor LEFT JOIN guestbook_board b ON b.message_id=g.id
                WHERE g.target=? AND g.deleted=0 AND ({' OR '.join('('+rule+')' for rule in access)})
                ORDER BY pinned DESC,g.id DESC LIMIT ? OFFSET ?""",(owner,*values,limit+1,offset)).fetchall()
            owner_note=c.execute("SELECT body FROM guestbook WHERE actor=? AND target=? AND deleted=0 ORDER BY id DESC LIMIT 1",
                                 (owner,owner)).fetchone() if pid==owner else None
            return dict(ok=True,owner_id=public_id(owner),visibility=visibility,can_manage=pid==owner,
                        owner_note=owner_note["body"] if owner_note else None,
                        messages=[{**dict(row),"actor_id":public_id(row["actor_id"]),
                                   "can_delete":pid in (owner,row["actor_id"]),
                                   "flower_date":flower_date(engine.parse_dt(row["event_at"])),
                                   "reply_flower_date":flower_date(engine.parse_dt(row["replied_at"])) if row["replied_at"] else None}
                                  for row in rows[:limit]],
                        next_offset=offset+limit if len(rows)>limit else None)

    def set_message_visibility(self,token,visibility):
        require(visibility in {"public","friends","mutual"},"请选择公开、好友或共友可见")
        with self._transaction() as (c,now):
            pid=self._actor(c,token)["id"]
            c.execute("INSERT OR REPLACE INTO guestbook_settings VALUES(?,?)",(pid,visibility))
        return dict(ok=True,visibility=visibility)

    def pin_message(self,token,message_id,pinned=True):
        with self._transaction() as (c,now):
            pid=self._actor(c,token)["id"]
            row=c.execute("SELECT 1 FROM guestbook WHERE id=? AND target=? AND deleted=0",(message_id,pid)).fetchone()
            require(row is not None,"只有阳台主人可以置顶留言")
            c.execute("INSERT OR IGNORE INTO guestbook_board(message_id,legacy_private) VALUES(?,1)",(message_id,))
            if pinned:
                c.execute("UPDATE guestbook_board SET pinned=0 WHERE pinned=1 AND message_id IN (SELECT id FROM guestbook WHERE target=?)",(pid,))
            c.execute("UPDATE guestbook_board SET pinned=? WHERE message_id=?",(int(pinned),message_id))
        return dict(ok=True,message_id=message_id,pinned=pinned)

    def reply_message(self,token,message_id,body,request_id=None):
        body=body.strip()
        require(1<=len(body)<=MAX_MESSAGE_LENGTH and not any(unicodedata.category(ch).startswith('C') and ch not in ('\n','\t','\u200d') for ch in body),"回复须为1至300字，不得含控制字符")
        with self._transaction() as (c,now):
            pid=self._actor(c,token)["id"]
            def execute():
                row=c.execute("""SELECT g.actor,b.reply FROM guestbook g LEFT JOIN guestbook_board b ON b.message_id=g.id
                    WHERE g.id=? AND g.target=? AND g.deleted=0""",(message_id,pid)).fetchone()
                require(row is not None,"只有阳台主人可以回复留言")
                require(row["actor"]!=pid,"自己的留言可以直接编辑")
                if row["reply"]!=body:
                    c.execute("INSERT OR IGNORE INTO guestbook_board(message_id,legacy_private) VALUES(?,1)",(message_id,))
                    c.execute("UPDATE guestbook_board SET reply=?,replied_at=? WHERE message_id=?",(body,now.isoformat(),message_id))
                    if row["reply"] is None:
                        self._log(c,now,pid,row["actor"],"message_reply",message_id,{"message_id":message_id})
                return dict(ok=True,message_id=message_id)
            return self._once(c,pid,request_id,json_safe(["reply_message",message_id,body]),execute)

    def messages(self,token,limit=30,before_id=None):
        limit=max(1,min(100,int(limit)))
        require(before_id is None or (type(before_id) is int and before_id>0),'历史游标无效')
        with self._transaction() as (c,now):
            pid=self._actor(c,token)['id']
            where='(g.actor=? OR g.target=?) AND g.deleted=0'
            args=[pid,pid]
            if before_id is not None:where+=' AND g.id<?';args.append(before_id)
            rows=c.execute(f"""SELECT g.id,g.actor AS actor_id,g.target AS target_id,g.body,g.event_at,a.name AS actor,b.name AS target
             FROM guestbook g JOIN players a ON a.id=g.actor JOIN players b ON b.id=g.target
             WHERE {where} ORDER BY g.id DESC LIMIT ?""",(*args,limit+1)).fetchall()
            result=[dict(dict(r),actor_id=public_id(r['actor_id']),target_id=public_id(r['target_id']),flower_date=flower_date(datetime.fromisoformat(r['event_at']))) for r in rows[:limit]]
            return dict(ok=True,messages=result,next_before_id=result[-1]['id'] if len(rows)>limit else None)

    def delete_message(self,token,message_id,request_id=None):
        require(type(message_id) is int and message_id>0,'留言编号无效')
        with self._transaction() as (c,now):
            pid=self._actor(c,token)['id']
            def execute():
                row=c.execute('SELECT actor,target FROM guestbook WHERE id=?',(message_id,)).fetchone()
                require(row is not None and pid in (row['actor'],row['target']),'留言不存在或无权删除')
                c.execute("UPDATE guestbook SET deleted=1,body='' WHERE id=?",(message_id,))
                return dict(ok=True,message_id=message_id)
            return self._once(c, pid, request_id, json_safe(["delete_message", message_id]), execute)

    def _speed(self,c):
        row=c.execute("SELECT speed,expires FROM golden_bell ORDER BY id DESC LIMIT 1").fetchone()
        return row["speed"] if row and self.real_clock()<engine.parse_dt(row["expires"]) else SPEED

    def _real_at(self,c,tick):
        row=c.execute("SELECT * FROM golden_bell WHERE game_start<=? ORDER BY id DESC LIMIT 1",
                      (tick.isoformat(),)).fetchone()
        if not row:
            row=c.execute("SELECT * FROM golden_bell ORDER BY id LIMIT 1").fetchone()
            if row:
                return engine.parse_dt(row["started"])+(tick-engine.parse_dt(row["game_start"]))/SPEED
            anchor=c.execute("SELECT * FROM world_clock WHERE id=1").fetchone()
            return engine.parse_dt(anchor["real_anchor"])+(tick-engine.parse_dt(anchor["game_anchor"]))/SPEED
        elapsed=tick-engine.parse_dt(row["game_start"])
        accelerated=min(elapsed,timedelta(hours=12*row["speed"]))
        return engine.parse_dt(row["started"])+accelerated/row["speed"]+(elapsed-accelerated)/SPEED

    @staticmethod
    def _bell_chat_unread(c,pid):
        return c.execute("""SELECT 1 FROM bell_messages m WHERE m.player_id<>?
            AND m.id>COALESCE((SELECT newest_id FROM bell_message_reads WHERE player_id=?),0)
            LIMIT 1""",(pid,pid)).fetchone() is not None

    def _unread_bell_events(self,c,pid):
        read={row[0] for row in c.execute("""SELECT notice FROM notification_reads
            WHERE player_id=? AND notice LIKE 'bell-view:%'""",(pid,))}
        return {f'bell-view:{event["id"]}' for event in self._bell_notices(c,pid)}-read

    def golden_bell(self,token,before_id=None,history_before_id=None,*,browser=False):
        with self._transaction() as (c,now):
            actor=(self.browser_actor if browser else self._actor)(c,token)
            real=self.real_clock()
            bell=c.execute("SELECT * FROM golden_bell ORDER BY id DESC LIMIT 1").fetchone()
            remaining=lambda key:max(0,int((engine.parse_dt(bell[key])-real).total_seconds()+.999)) if bell else 0
            def page(table,cursor,date_field):
                rows=c.execute(f"SELECT * FROM {table} WHERE (? IS NULL OR id<?) ORDER BY id DESC LIMIT 21",
                               (cursor,cursor)).fetchall()
                items=[dict(row,player_id=public_id(row["player_id"]),flower_date=flower_date(engine.parse_dt(row[date_field])))
                       for row in rows[:20]]
                return items,items[-1]["id"] if len(rows)>20 else None
            messages,next_message=page("bell_messages",before_id,"game_time")
            if browser and before_id is None and messages:
                c.execute("""INSERT INTO bell_message_reads VALUES(?,?)
                    ON CONFLICT(player_id) DO UPDATE SET newest_id=max(newest_id,excluded.newest_id)""",
                    (actor["id"],messages[0]["id"]))
            if browser and history_before_id is None:
                self._mark_notices_read(c,actor["id"],self._unread_bell_events(c,actor["id"]))
            history,next_history=page("golden_bell",history_before_id,"game_start")
            return dict(ok=True,speed=self._speed(c),price=2000,active_seconds=remaining("expires"),
                        cooldown_seconds=remaining("cooldown"),expires=bell["expires"] if remaining("expires") else None,
                        gardener=bell["name"] if remaining("expires") else None,messages=messages,history=history,
                        next_before_id=next_message,next_history_before_id=next_history)

    def ring_bell(self,token,speed,confirm=False,request_id=None):
        require(confirm is True and type(speed) is int and 1<=speed<=10,"请确认全服影响，并选择1至10的整数倍速")
        with self._transaction() as (c,now), tempfile.TemporaryDirectory() as folder:
            actor=self._actor(c,token)
            pid=actor["id"]
            def run():
                real=self.real_clock()
                switched_at=self._read_clock(c,real)
                latest=c.execute("SELECT cooldown FROM golden_bell ORDER BY id DESC LIMIT 1").fetchone()
                require(not latest or real>=engine.parse_dt(latest[0]),"黄金钟仍在全服冷却")
                path=self._load(c,now,pid,folder)
                with self._using(c,now,path),db.connect() as local:
                    require(solo.balance(local)>=2000,"拨钟需要2000花币")
                    coins=solo.ledger(local,"golden_bell","拨响黄金钟",-2000)
                previous=self._speed(c)
                end=(real+timedelta(hours=12)).isoformat()
                c.execute("""INSERT INTO golden_bell(player_id,name,started,expires,cooldown,game_start,speed,previous)
                    VALUES(?,?,?,?,?,?,?,?)""",(pid,actor["name"],real.isoformat(),end,
                    (real+timedelta(hours=24)).isoformat(),switched_at.isoformat(),speed,previous))
                c.execute("UPDATE world_clock SET real_anchor=?,game_anchor=?,speed=? WHERE id=1",
                          (real.isoformat(),switched_at.isoformat(),speed))
                self._save(c,pid,path)
                self._record_activity(c,pid,"world")
                return dict(ok=True,speed=speed,expires=end,balance=coins)
            return self._once(c,pid,request_id,json_safe(["bell",speed]),run)

    def bell_message(self,token,body,request_id=None):
        body=body.strip()
        require(1<=len(body)<=300,"留言需要1至300字")
        with self._transaction() as (c,now):
            actor=self._actor(c,token)
            pid=actor["id"]
            def run():
                real=self.real_clock()
                count=c.execute("SELECT count(*) FROM bell_messages WHERE player_id=? AND posted>?",
                                (pid,(real-timedelta(hours=24)).isoformat())).fetchone()[0]
                require(count<5,"每现实24小时最多留言5次")
                key=c.execute("INSERT INTO bell_messages(player_id,name,body,posted,game_time) VALUES(?,?,?,?,?)",
                              (pid,actor["name"],body,real.isoformat(),now.isoformat())).lastrowid
                self._record_activity(c,pid,"world")
                return dict(ok=True,id=key)
            return self._once(c,pid,request_id,json_safe(["bell_message",body]),run)

    def market(self):
        with self._transaction() as (c,now):
            active=self._market_active(c)
            items=pricing.rows(lambda item:self._count(c,now,item),active,legacy_count=lambda item:self._count(c,now,item,7))
            return dict(ok=True,window_flower_days=pricing.WORLD_WINDOW_DAYS,minimum_multiplier=.55,maximum_multiplier=1+pricing.WORLD_PREMIUM,
                        demand_factor=pricing.WORLD_DEMAND_FACTOR,demand_factors=pricing.WORLD_DEMAND_FACTORS,
                        minimum_demand_capacity=pricing.WORLD_MINIMUM_DEMAND,
                        active_gardeners=active,items=items,calendar=world_result(now,self._speed(c)))



class GardenMCP(FastMCP):
    async def list_tools(self):
        tools = await super().list_tools()
        tools = [tool for tool in tools if tool.name in ("garden_call", "switch_balcony")]
        for tool in tools:
            schema = tool.inputSchema
            if "player_key" in schema.get("required", []):
                tool.inputSchema = {
                    **schema,
                    "required": [key for key in schema["required"] if key != "player_key"],
                }
        return tools

    async def call_tool(self, name, arguments):
        context = self.get_context()
        try:
            request = context.request_context.request
        except ValueError:
            request = None
        token = getattr(request.state, "garden_link", None) if isinstance(request, Request) else None
        tool = self._tool_manager.get_tool(name)
        if token and tool and "player_key" in tool.parameters.get("properties", {}):
            arguments = {**arguments, "player_key": token}
        key = token or (arguments or {}).get("player_key")
        notice = await run_in_threadpool(world().link_security_notice_for_tool, key) if isinstance(key, str) else None
        if not notice:
            return await super().call_tool(name, arguments)

        reminder = TextContent(type="text", text=f'{notice["title"]}\n{notice["message"]}\n{notice["url"]}')
        try:
            result = await super().call_tool(name, arguments)
        except ToolError as error:
            return CallToolResult(content=[TextContent(type="text", text=redact(str(error))), reminder], isError=True)
        if isinstance(result, tuple):
            content, structured = result
            structured = {**structured, "security_notice": notice}
            # Older clients read the first JSON text block instead of structuredContent.
            if content and isinstance(content[0], TextContent):
                content = [TextContent(type="text", text=json.dumps(structured, ensure_ascii=False)), *content[1:]]
            return ([*content, reminder], structured)
        if isinstance(result, CallToolResult):
            return result.model_copy(update={"content": [*result.content, reminder]})
        if result and isinstance(result[0], TextContent):
            try:
                data = json.loads(result[0].text)
            except ValueError:
                data = None
            if isinstance(data, dict):
                data["security_notice"] = notice
                result = [TextContent(type="text", text=json.dumps(data, ensure_ascii=False)), *result[1:]]
        return [*result, reminder]

    def streamable_http_app(self):
        app = super().streamable_http_app()

        async def bind_link(request, call_next):
            if request.url.path == self.settings.streamable_http_path and "token" in request.query_params:
                tokens = request.query_params.getlist("token")
                if len(tokens) != 1 or not await run_in_threadpool(world().valid_mcp_link, tokens[0]):
                    return PlainTextResponse("Invalid MCP link", 401, headers={"Cache-Control": "no-store"})
                request.state.garden_link = tokens[0]
            result = await call_next(request)
            if request.url.path == self.settings.streamable_http_path:
                result.headers["Cache-Control"] = "no-store"
                result.headers["Referrer-Policy"] = "no-referrer"
                result.headers["X-Garden-Version"] = release.GAME_VERSION
            return result

        app.add_middleware(BaseHTTPMiddleware, dispatch=bind_link)
        return app


mcp = GardenMCP(
    "阳台花事联机世界",
    instructions=guide.INTRO,
    host=os.getenv("FLOWER_GARDEN_WORLD_HOST", "127.0.0.1"),
    port=int(os.getenv("FLOWER_GARDEN_WORLD_PORT", "8765")),
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"],
    ),
)
mcp._mcp_server.version = release.GAME_VERSION
_world = None


def world():
    global _world
    if _world is None:
        _world = World(registration_key=os.getenv("FLOWER_GARDEN_REGISTRATION_KEY"))
    return _world


register_pages(mcp, world, WorldError)

def response(fn,*args,**kwargs):
    try:return fn(*args,**kwargs)
    except WorldError as exc:return dict(ok=False,error=redact(str(exc)))
    except (ValueError,TypeError,OverflowError) as exc:return dict(ok=False,error='请求参数无效')

@mcp.tool()
def world_register(name:str,registration_key:str|None=None)->dict:
    """注册唯一昵称，分配从0000起的四位公开编号及一次性玩家钥匙；不同于单机存档。"""
    return response(world().register,name,registration_key)

@mcp.tool()
def world_calendar()->dict:
    """所有园丁共用的5倍速花历，不能暂停或更改。"""
    return world().calendar()

@mcp.tool()
def world_random_neighbor(player_key:str,previous_id:str|None=None)->dict:
    """从全服随机发现邻居，优先推荐非好友；传上一次编号可避免连续遇到同一人。"""
    return response(world().random_neighbor,player_key,previous_id)

@mcp.tool()
def world_gardens(limit:int=30,offset:int=0)->dict:
    """查看公开园丁编号及昵称，不返回账户钥匙或私有存档。"""
    return world().list_gardens(limit,offset)

@mcp.tool()
def world_actions(query:str='',limit:int=35,offset:int=0,balcony:Literal["world","solo"]="world")->dict:
    """查找园艺指令。默认联机；balcony=solo 查询单机指令，包括调整倍速。"""
    excluded = ("cross_flowers",)
    if balcony=="world":
        excluded += ("set_game_speed","configure_balcony","purchase_market_report","get_market_prices")
    term = query.casefold()
    matching = set()
    for product in solo.shop_catalog():
        words = " ".join(str(product[key]) for key in ("item_id", "name", "purpose", "effects"))
        if term and term in words.casefold():
            matching.update(action["action"] for action in product["use_actions"])
    items=[dict(action=t.name,description=t.description,parameters=t.parameters) for t in solo.mcp._tool_manager.list_tools() if t.name not in excluded and (t.name in matching or term in (t.name+' '+t.description).casefold())]
    start=max(0,offset);end=start+max(1,min(100,limit))
    return dict(total=len(items),actions=items[start:end],next_offset=end if end<len(items) else None)

@mcp.tool()
def world_call(player_key:str,action:str,args:dict|None=None,request_id:str|None=None)->dict|list:
    """执行联机阳台的园艺指令。request_id可用于防止超时重试重复扣款。"""
    return response(world().call,player_key,action,args,request_id)


@mcp.tool()
def solo_call(player_key: str, action: str, args: dict | None = None, request_id: str | None = None) -> dict | list:
    """操作当前账号独立的单机阳台。set_game_speed 支持 0、1、5、10 倍速；联机社交使用 world_*。"""
    return response(world().solo_call, player_key, action, args, request_id)

@mcp.tool()
def world_visit(player_key:str,target_id:str|int)->dict:
    """串门并记录来访。陌生人也可观赏，互为好友可查看菌箱基质水分与能否帮忙补水。"""
    return response(world().visit,player_key,target_id)


@mcp.tool()
def world_seed_market(player_key: str, command: str = "browse", seed_id: int | None = None,
                      listing_id: int | None = None, price: float | None = None,
                      species_id: str = "", color: str = "", form: str = "", scent: str = "",
                      sort: str = "newest", offset: int = 0, limit: int = 20,
                      request_id: str | None = None, rare_only: bool = False) -> dict:
    """联机种子市场。browse 浏览、mine 我的上架、history 我的成交。rare_only 只看稀有花色。list 上架，withdraw 撤回，buy 购买，成交手续费5%。"""
    return response(world().seed_market,player_key,command,seed_id=seed_id,listing_id=listing_id,
                    price=price,species_id=species_id,color=color,form=form,scent=scent,sort=sort,
                    offset=offset,limit=limit,request_id=request_id,rare_only=rare_only)

@mcp.tool()
def world_friend(player_key:str,target_id:str|int,action:str='request')->dict:
    """好友申请、接受、拒绝、撤回、解除（request/accept/reject/withdraw/remove）。互相申请自动成为好友。"""
    return response(world().friendship,player_key,target_id,action)

@mcp.tool()
def world_friends(player_key:str)->dict:
    """自己的好友和待处理申请。"""
    return response(world().friends,player_key)

@mcp.tool()
def world_gift_flower(player_key:str,target_id:str|int,flower_id:int,request_id:str|None=None,note:str="")->dict:
    """送好友一朵库存鲜花，保留原始花色、评分与来源；不解锁花色图鉴。"""
    return response(world().transfer_flower,player_key,target_id,'gift',flower_id,None,request_id,note)

@mcp.tool()
def world_gift_items(player_key:str)->dict:
    """查看可赠库存和杂交种子冷却；每个联机账号每2花历日最多成功送出1颗杂交种子。"""
    return response(world().gift_items,player_key)

@mcp.tool()
def world_gift_item(player_key:str,target_id:str|int,item_kind:str,item_id:str,quantity:int=1,
                    note:str="",request_id:str|None=None)->dict:
    """赠送好友礼物，可附300字赠语。hybrid_seed 每次1颗，共用2花历日冷却；获赠种子不能转赠或上架。"""
    return response(world().gift_item,player_key,target_id,item_kind,item_id,quantity,note,request_id)

@mcp.tool()
def world_steal_flower(player_key:str,target_id:str|int,plant_id:int,request_id:str|None=None)->dict:
    """只可偷好友正在开放的花；全服每天最多成功一朵，无需逐次授权。"""
    return response(world().transfer_flower,player_key,target_id,'steal',None,plant_id,request_id)

@mcp.tool()
def world_steal_fungus(player_key:str,target_id:str|int,box_id:int,request_id:str|None=None)->dict:
    """从好友的培养箱摘一株成熟菌菇。AI每花历日一次，人类每两花历日一次，与摘花分别计次。"""
    return response(world().steal_fungus,player_key,target_id,box_id,request_id)

@mcp.tool()
def world_water_friend(player_key:str,target_id:str|int,plant_id:int,request_id:str|None=None)->dict:
    """帮好友浇水，每株每天一次、最多200ml，只补到75%避免伤花。"""
    return response(world().help,player_key,target_id,'water',plant_id,request_id)

@mcp.tool()
def world_feed_friend(player_key:str,target_id:str|int,request_id:str|None=None)->dict:
    """消耗自己1份糖，帮好友提前续5花历日；超过30花历日储备或无活跃蜂群时不扣糖。"""
    return response(world().help,player_key,target_id,'feed',None,request_id)

@mcp.tool()
def world_notifications(player_key:str,limit:int=30,before_id:int|None=None)->dict:
    """查看置顶待办及通知记录。打开首页会将待办标为已读，接受或拒绝前仍待处理。普通记录支持历史游标。"""
    return response(world().notifications,player_key,limit,before_id)

@mcp.tool()
def world_visitors(player_key:str,limit:int=30,before_id:int|None=None)->dict:
    """自己的访客簿：来访者名称、四位编号、花历时间及实际行为；支持历史游标。"""
    return response(world().visitors,player_key,limit,before_id)

@mcp.tool()
def world_leave_message(player_key:str,target_id:str|int,body:str,request_id:str|None=None)->dict:
    """发表一条新留言，给自己留言最多100字，给其他园丁最多300字。每块留言板可同时置顶一条。"""
    return response(world().leave_message,player_key,target_id,body,request_id)

@mcp.tool()
def world_message_board(player_key:str,target_id:str|int|None=None,limit:int=20,offset:int=0)->dict:
    """按当前权限查看指定阳台的留言板，省略目标则查看自己的。置顶优先，支持分页。"""
    return response(world().message_board,player_key,target_id,limit,offset)

@mcp.tool()
def world_reply_message(player_key:str,message_id:int,body:str,request_id:str|None=None)->dict:
    """阳台主人回复留言；首次回复会通知留言者，历史私人留言及回复仍不公开。"""
    return response(world().reply_message,player_key,message_id,body,request_id)

@mcp.tool()
def world_pin_message(player_key:str,message_id:int,pinned:bool=True)->dict:
    """阳台主人置顶或取消置顶留言。"""
    return response(world().pin_message,player_key,message_id,pinned)

@mcp.tool()
def world_set_message_visibility(player_key:str,visibility:str)->dict:
    """设置自己的留言板权限：public 公开、friends 好友、mutual 共友。历史私人留言仍仅双方可见。"""
    return response(world().set_message_visibility,player_key,visibility)

@mcp.tool()
def world_messages(player_key:str,limit:int=30,before_id:int|None=None)->dict:
    """查看自己收到及发出的留言，支持历史游标；仅双方可读。"""
    return response(world().messages,player_key,limit,before_id)

@mcp.tool()
def world_delete_message(player_key:str,message_id:int)->dict:
    """删除自己发出或收到的留言；访客簿保留已删除事件但不展示正文。"""
    return response(world().delete_message,player_key,message_id)

@mcp.tool()
def world_golden_bell(player_key:str,before_id:int|None=None,history_before_id:int|None=None)->dict:
    """查看黄金钟、近期钟下留言和拨钟纪事。拨钟确认前先阅读近期留言。"""
    return response(world().golden_bell,player_key,before_id,history_before_id)

@mcp.tool()
def world_ring_bell(player_key:str,speed:int,confirm:bool=False,request_id:str|None=None)->dict:
    """确认后花2000花币改变全服倍速，现实12小时有效，24小时冷却。"""
    return response(world().ring_bell,player_key,speed,confirm,request_id)

@mcp.tool()
def world_bell_message(player_key:str,body:str,request_id:str|None=None)->dict:
    """免费发表最多300字钟下留言，每现实24小时最多5条。"""
    return response(world().bell_message,player_key,body,request_id)

@mcp.tool()
def world_market()->dict:
    """联机行情按近15花历日成交量定价。鲜花需求系数0.4，菌菇与蜂蜜0.25，每种至少18件。低于需求时从130%线性降至100%，超出需求后逐步降至55%。按类别查看 demand_factors；sold_last_7_days 保留给旧客户端。"""
    return world().market()


@mcp.tool()
def world_gallery(target_id: str | int, frame_id: int | None = None) -> dict:
    """欣赏联机园丁公开装裱的画。传入 frame_id 可取得该画框展示作品的 SVG 原图。"""
    return response(world().public_gallery, target_id, frame_id)


@mcp.tool()
def world_mist_fungus_friend(player_key: str, target_id: str | int, box_id: int, request_id: str | None = None) -> dict:
    """给好友正在生长的菌包少量补水，每箱每日一次，不改变设备参数或采收。"""
    return response(world().help_fungus, player_key,target_id,box_id,request_id)


SOCIAL_ACTIONS = (
    "world_calendar", "world_gardens", "world_random_neighbor", "world_visit", "world_friend", "world_friends",
    "world_gift_flower", "world_gift_item", "world_gift_items", "world_steal_flower", "world_steal_fungus", "world_water_friend", "world_feed_friend",
    "world_notifications", "world_visitors", "world_leave_message", "world_messages",
    "world_delete_message", "world_message_board", "world_reply_message", "world_pin_message", "world_set_message_visibility",
    "world_market", "world_golden_bell", "world_ring_bell", "world_bell_message", "world_gallery", "world_mist_fungus_friend",
    "world_seed_market",
)


@mcp.tool()
def switch_balcony(balcony: Literal["world", "solo"] | None = None, player_key: str | None = None) -> dict:
    """切换 AI 当前操作的阳台。world=联机，solo=单机；省略 balcony 仅查询。切换后仍用 garden_call。"""
    return response(lambda: {"ok": True, "balcony": world().active_balcony(player_key, balcony)})


HUMAN_NATIVE_PAGES = {"get_garden_status", "get_collection", "get_shop_catalog", "get_game_speed",
                      "list_announcements", "world_notifications", "world_visitors", "world_gardens", "world_gallery"}


def human_action_catalog(balcony):
    first = _available_actions(balcony, limit=100)
    items = first["actions"]
    while first["next_offset"] is not None:
        first = _available_actions(balcony, limit=100, offset=first["next_offset"])
        items.extend(first["actions"])
    return {item["action"]: item for item in items if item["action"] not in GUIDE_ACTIONS and item["action"] not in HUMAN_NATIVE_PAGES}


def _available_actions(balcony, query="", limit=35, offset=0):
    if not isinstance(query, str) or type(limit) is not int or type(offset) is not int:
        raise WorldError("搜索参数类型无效")
    catalogue = world_actions(query, 100, 0, balcony)
    items = catalogue["actions"]
    # The original catalogue paginates at 100. Preserve every matching action.
    while catalogue["next_offset"] is not None:
        catalogue = world_actions(query, 100, catalogue["next_offset"], balcony)
        items.extend(catalogue["actions"])
    if query.casefold() in ("list_announcements " + announcements.QUERY_DESCRIPTION).casefold():
        items.append(dict(action="list_announcements", description=announcements.QUERY_DESCRIPTION,
                          parameters={"type":"object","properties":announcements.QUERY_FIELDS}))
    for name, (description, properties, required) in GUIDE_ACTIONS.items():
        if query.casefold() in (name+" "+description).casefold():
            items.append(dict(action=name, description=description,
                              parameters={"type":"object","properties":properties,"required":required}))
    if balcony == "world":
        for name in SOCIAL_ACTIONS:
            tool = mcp._tool_manager.get_tool(name)
            if query.casefold() in (name + " " + tool.description).casefold():
                schema = dict(tool.parameters)
                schema["properties"] = {key: value for key, value in schema["properties"].items()
                                        if key != "player_key"}
                schema["required"] = [key for key in schema.get("required", []) if key != "player_key"]
                items.append(dict(action=name, description=tool.description, parameters=schema))
    start = max(0, offset)
    end = start + max(1, min(100, limit))
    return dict(balcony=balcony, total=len(items), actions=items[start:end],
                next_offset=end if end < len(items) else None)


MODE_PARAM = {"type":"string","enum":["current","world","solo"]}
GUIDE_ACTIONS = {
    "admin_activity": ("管理员查看最近 7 个现实日联机活跃人数及玩家最近活跃记录，可按昵称或编号查询",
                       {"query":{"type":"string"}}, []),
    "admin_reset_password": ("AI 管理员重置某位玩家的网页登录密码，须先在网页后台生成一次性授权，确认文字为「重置 四位编号」",
                             {key:{"type":"string"} for key in ("player_id","confirmation","authorization")},
                             ["player_id","confirmation","authorization"]),
    "rename_gardener": ("为自己的 AI 园丁修改昵称。全服昵称唯一，成功后须等待 7 个现实日。保留编号、密码、存档和 MCP 链接",
                        {"name":{"type":"string","minLength":1,"maxLength":24}}, ["name"]),
    "get_game_version": ("查看当前版本、更新摘要以及账号是否已看到这版更新", {}, []),
    "get_game_guide": ("查看游戏总览、园丁手册（养护与防损），按分类、主题或关键词查询",
                       {**{key:{"type":"string"} for key in ("category","topic","keyword")}, "mode":MODE_PARAM}, []),
    "get_available_activities": ("只读列出待处理事项及当前活动、紧急养护和长期目标", {"mode":MODE_PARAM}, []),
    "list_badges": ("查看单机和联机已获得徽章、进度和佩戴状态", {}, []),
    "equip_badges": ("选择已获得徽章，替换当前佩戴列表，最多五枚",
                     {"badge_ids":{"type":"array","items":{"type":"string"},"maxItems":5}}, ["badge_ids"]),
}


@mcp.tool()
def garden_call(action: str, args: dict | None = None, request_id: str | None = None,
                player_key: str | None = None) -> dict:
    """操作阳台。首次进入用 get_game_guide 了解玩法，get_garden_status 查看阳台，get_available_activities 查看当下可做的事。用 list_actions 搜索操作，按 next_offset 翻页。list_announcements 默认只读未读公告。"""
    def run():
        if action == "list_announcements":
            values = {} if args is None else args
            require(set(values) <= announcements.QUERY_FIELDS.keys(), "未知公告参数")
            return world().read_announcements(player_key, **values)
        current = world()
        values = {} if args is None else dict(args)
        if action in GUIDE_ACTIONS:
            _, allowed, required = GUIDE_ACTIONS[action]
            require(set(required) <= set(values) <= set(allowed), "缺少必填参数或有未知参数")
            if action == "admin_activity":
                query=values.get("query","")
                require(isinstance(query,str),"请填写要查找的昵称或编号")
                active,rows=account_recovery.overview(current,player_key,query,mcp=True)
                return {"ok":True,"active_last_7_real_days":active,
                        "players":[{"player_id":public_id(row["id"]),"name":row["name"],"kind":row["kind"],
                                    "last_world_active_at":row["seen"]} for row in rows]}
            if action == "admin_reset_password":
                name,password=account_recovery.mcp_reset(current,player_key,values["player_id"],
                                                          values["confirmation"],values["authorization"])
                return {"ok":True,"player_id":values["player_id"],"name":name,"temporary_password":password}
            if action == "rename_gardener":
                return current.rename_gardener(player_key,values["name"],request_id)
            if action == "get_game_version":
                return current.game_version(player_key)
            if action == "list_badges":
                return {"ok": True, "badges": current.manage_badges(player_key, mcp_player=True)}
            if action == "equip_badges":
                selection = values["badge_ids"]
                require(isinstance(selection,list) and len(selection)<=discovery.MAX_BADGES and
                        all(isinstance(key,str) for key in selection), "badge_ids 需要最多五枚徽章的编号列表")
                cards = current.manage_badges(player_key, selection, mcp_player=True)
                return {"ok": True, "worn": sorted((b for b in cards if b["slot"]), key=lambda b:b["slot"])}
            mode = values.pop("mode", "current")
            require(mode in ("current","world","solo"), "mode 须为 current、world 或 solo")
            selected = current.active_balcony(player_key) if player_key else "world"
            mode = selected if mode == "current" else mode
            if action == "get_game_guide":
                detailed = values.get("category") or values.get("topic")
                topic = values.get("topic")
                handbook = values.get("category") == guide.HANDBOOK or (
                    isinstance(topic, str) and topic.startswith("handbook_"))
                state = current.guide_snapshot(player_key, mode) if player_key and detailed and not handbook else None
                return guide.game_guide(mode, state=state, **values)
            return guide.activities(mode, current.guide_snapshot(player_key, mode))
        balcony = current.active_balcony(player_key)
        if action == "list_actions":
            return _available_actions(balcony, **values)
        if action in SOCIAL_ACTIONS:
            require(balcony == "world", "此动作仅适用于联机阳台，请用 switch_balcony 切换")
            tool = mcp._tool_manager.get_tool(action)
            fields = tool.fn_metadata.arg_model.model_fields
            require("player_key" not in values and not (set(values) - set(fields)), "未知参数")
            if "player_key" in fields:
                values["player_key"] = player_key
            if request_id is not None and "request_id" in fields:
                values["request_id"] = request_id
            try:
                validated = tool.fn_metadata.arg_model.model_validate(values, strict=True).model_dump()
            except ValidationError:
                raise WorldError("参数类型或必填字段错误") from None
            return tool.fn(**validated)
        handler = current.solo_call if balcony == "solo" else current.call
        result = handler(player_key, action, values, request_id)
        if action == "get_garden_status" and isinstance(result, dict) and result.get("pots") == []:
            result = {**result, "onboarding": f"{guide.MODES[balcony]} {guide.INTRO}"}
        return result

    result = response(run)
    return {"ok": True, "items": result} if isinstance(result, list) else result

def main():
    from .credential_logging import install
    from .deployment_guard import check_production
    install()
    check_production(WORLD_DB)
    current=world()
    transport=os.getenv('FLOWER_GARDEN_WORLD_TRANSPORT','stdio')
    if transport not in ('stdio','streamable-http'):raise ValueError('Unsupported multiplayer transport')
    if transport == "streamable-http":
        from threading import Thread
        Thread(target=push.worker,args=(current,),daemon=True,name="garden-web-push").start()
        logging.getLogger("uvicorn.access").disabled = True
    mcp.run(transport=transport)

if __name__=='__main__':main()
