"""Password recovery and narrowly scoped website administration."""

from contextlib import closing
from datetime import timedelta
import hashlib
import json
import secrets
import unicodedata


SCHEMA = """
CREATE TABLE IF NOT EXISTS account_recovery (
 player_id INTEGER PRIMARY KEY REFERENCES players(id), question TEXT NOT NULL,
 salt BLOB NOT NULL, answer_hash BLOB NOT NULL, code_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_limits (
 bucket TEXT PRIMARY KEY, opened TEXT NOT NULL, attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS account_admins (player_id INTEGER PRIMARY KEY REFERENCES players(id));
CREATE TABLE IF NOT EXISTS admin_reset_grants (
 token_hash TEXT PRIMARY KEY, administrator_id INTEGER NOT NULL REFERENCES players(id),
 player_id INTEGER NOT NULL REFERENCES players(id), expires TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS password_reset_audit (
 id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL REFERENCES players(id),
 administrator_id INTEGER REFERENCES players(id), happened_at TEXT NOT NULL
);
"""


def _limit(conn, now, bucket, maximum):
    from .engine import parse_dt

    row = conn.execute("SELECT opened,attempts FROM recovery_limits WHERE bucket=?",(bucket,)).fetchone()
    if row and now < parse_dt(row["opened"])+timedelta(hours=1):
        if row["attempts"] >= maximum:
            return False
        conn.execute("UPDATE recovery_limits SET attempts=attempts+1 WHERE bucket=?",(bucket,))
    else:
        conn.execute("""INSERT INTO recovery_limits VALUES(?,?,1) ON CONFLICT(bucket)
            DO UPDATE SET opened=excluded.opened,attempts=1""",(bucket,now.isoformat()))
    return True


def _password(conn, pid, value):
    from .multiplayer import password_hash, require

    row=conn.execute("SELECT salt,password_hash FROM web_accounts WHERE player_id=?",(pid,)).fetchone()
    require(isinstance(value,str) and 8<=len(value)<=128 and row is not None and secrets.compare_digest(
        password_hash(value,row["salt"]),row["password_hash"]),"当前密码错误")


def _reset(conn,pid,password,now,admin=None,*,consume_recovery=True):
    from .multiplayer import password_hash

    salt=secrets.token_bytes(16)
    conn.execute("UPDATE web_accounts SET salt=?,password_hash=? WHERE player_id=?",
                 (salt,password_hash(password,salt),pid))
    conn.execute("DELETE FROM web_sessions WHERE player_id=?",(pid,))
    if consume_recovery:
        conn.execute("DELETE FROM account_recovery WHERE player_id=?",(pid,))
    conn.execute("INSERT INTO password_reset_audit(player_id,administrator_id,happened_at) VALUES(?,?,?)",
                 (pid,admin,now.isoformat()))


def configure(world,session,password,question,answer):
    from .multiplayer import password_hash, require

    question,answer=question.strip(),answer.strip()
    require(4<=len(question)<=100 and 4<=len(answer)<=128,"问题须为4至100字，答案须为4至128字")
    with world._transaction() as (conn,_):
        pid=world.browser_actor(conn,session)["id"]
        _password(conn,pid,password)
        salt=secrets.token_bytes(16)
        conn.execute("""INSERT INTO account_recovery VALUES(?,?,?,?,?) ON CONFLICT(player_id)
            DO UPDATE SET question=excluded.question,salt=excluded.salt,
              answer_hash=excluded.answer_hash,code_hash=excluded.code_hash""",
            (pid,question,salt,password_hash(answer,salt),""))


def current_question(world,session):
    with closing(world._connect()) as conn:
        pid=world.browser_actor(conn,session)["id"]
        row=conn.execute("SELECT question FROM account_recovery WHERE player_id=?",(pid,)).fetchone()
        return row["question"] if row else ""


def change_password(world,session,current,password):
    from .multiplayer import require

    require(8<=len(password)<=128,"新密码须为8至128字符")
    with world._transaction() as (conn,_):
        pid=world.browser_actor(conn,session)["id"]
        _password(conn,pid,current)
        _reset(conn,pid,password,world.real_clock(),consume_recovery=False)


def recover(world, identity, ip, *, answer=None, password=None):
    from .multiplayer import password_hash, public_id

    identity=unicodedata.normalize("NFKC",identity).strip().casefold()
    if not 1<=len(identity)<=96:
        return None
    if answer is not None and (not 4<=len(answer.strip())<=128 or not 8<=len(password or "")<=128):
        return None
    with world._transaction() as (conn,_):
        real=world.real_clock()
        # Hash the source bucket so addresses do not become a stored access log.
        source=hashlib.sha256(ip.encode()).hexdigest()
        conn.execute("DELETE FROM recovery_limits WHERE opened<?",((real-timedelta(hours=2)).isoformat(),))
        if not _limit(conn,real,"source:"+source,30):
            return None
        by_id=len(identity)==4 and identity.isascii() and identity.isdecimal()
        match="p.id=?" if by_id else "p.normalized=?"
        row=conn.execute(f"""SELECT p.id,p.name,r.question,r.salt,r.answer_hash
            FROM players p JOIN web_accounts a ON a.player_id=p.id
            LEFT JOIN account_recovery r ON r.player_id=p.id
            WHERE p.account_state='active' AND {match}""",
            (int(identity)+1 if by_id else identity,)).fetchone()
        if not row:
            return None
        pid=row["id"]
        if answer is not None and not _limit(conn,real,"player:"+public_id(pid),8):
            return None
        if answer is None:
            return {"number":public_id(pid),"name":row["name"],"question":row["question"]}
        hashed=password_hash(answer.strip(),row["salt"] or bytes(16))
        if not row["answer_hash"] or not secrets.compare_digest(hashed,row["answer_hash"]):
            return None
        _reset(conn,pid,password,real,consume_recovery=False)
        return True


def _admin(world,conn,session,*,mcp=False):
    from .multiplayer import require

    actor=(world._actor if mcp else world.browser_actor)(conn,session)
    require(conn.execute("SELECT 1 FROM account_admins WHERE player_id=?",(actor["id"],)).fetchone(),
            "此页面仅管理员可访问")
    return actor["id"]


def overview(world,session,query="",*,mcp=False):
    with closing(world._connect()) as conn:
        _admin(world,conn,session,mcp=mcp)
        since=(world.real_clock()-timedelta(days=7)).isoformat()
        active=conn.execute("""SELECT count(*) FROM world_market_activity m JOIN players p ON p.id=m.player_id
            WHERE m.seen>=? AND p.account_state='active'""",(since,)).fetchone()[0]
        query=unicodedata.normalize("NFKC",query).strip().casefold()[:96]
        rows=conn.execute("""SELECT p.id,p.name,p.kind,m.seen, EXISTS(
            SELECT 1 FROM account_admins g WHERE g.player_id=p.id) AS admin
            FROM players p JOIN web_accounts a ON a.player_id=p.id
            LEFT JOIN world_market_activity m ON m.player_id=p.id
            WHERE p.account_state='active' AND (?='' OR p.normalized=? OR printf('%04d',p.id-1)=?)
            ORDER BY m.seen DESC,p.id LIMIT 30""",(query,query,query)).fetchall()
        return active,rows


def _reset_target_id(number,confirmation):
    from .multiplayer import require
    require(isinstance(number,str) and len(number)==4 and number.isascii() and number.isdecimal() and confirmation==f"重置 {number}",
            "请输入页面显示的完整确认文字")
    return int(number)+1


def _reset_target(conn,pid):
    from .multiplayer import require
    target=conn.execute("""SELECT p.name FROM players p JOIN web_accounts a ON a.player_id=p.id
        WHERE p.id=? AND p.account_state='active' AND NOT EXISTS(
            SELECT 1 FROM account_admins WHERE player_id=p.id)""",(pid,)).fetchone()
    require(target is not None,"该账号不能由管理员重置")
    return target["name"]


def _complete_admin_reset(world,conn,admin,pid):
    from .fair import CN
    name=_reset_target(conn,pid)
    temporary=secrets.token_urlsafe(18)
    _reset(conn,pid,temporary,world.real_clock(),admin)
    game=world._read_clock(conn)
    conn.execute("""INSERT INTO social_log(actor,target,kind,day,event_at,detail)
        VALUES(?,?,'account_notice',?,?,?)""",(admin,pid,game.astimezone(CN).date().isoformat(),
        game.isoformat(),json.dumps({"body":"管理员已重置你的网页登录密码。请用收到的临时密码登录，然后在「设置 → 账号安全」修改密码。存档和 MCP 链接继续有效。"},ensure_ascii=False)))
    return name,temporary


def admin_reset(world,session,number,confirmation,password):
    pid=_reset_target_id(number,confirmation)
    with world._transaction() as (conn,_):
        admin=_admin(world,conn,session)
        _password(conn,admin,password)
        return _complete_admin_reset(world,conn,admin,pid)


def authorize_mcp_reset(world,session,number,confirmation,password):
    from .multiplayer import digest,require

    pid=_reset_target_id(number,confirmation)
    with world._transaction() as (conn,_):
        admin=_admin(world,conn,session)
        kind=conn.execute("SELECT kind FROM players WHERE id=?",(admin,)).fetchone()[0]
        require(kind=="ai","只有 AI 管理员可以通过 MCP 重置")
        _password(conn,admin,password)
        name=_reset_target(conn,pid)
        real=world.real_clock()
        conn.execute("DELETE FROM admin_reset_grants WHERE expires<=? OR (administrator_id=? AND player_id=?)",
                     (real.isoformat(),admin,pid))
        token=secrets.token_urlsafe(24)
        conn.execute("INSERT INTO admin_reset_grants VALUES(?,?,?,?)",
                     (digest(token),admin,pid,(real+timedelta(minutes=5)).isoformat()))
        return name,token


def mcp_reset(world,key,number,confirmation,authorization):
    from .multiplayer import digest, require

    pid=_reset_target_id(number,confirmation)
    require(isinstance(authorization,str) and len(authorization)==32,"请从网页后台获取一次性授权")
    with world._transaction() as (conn,_):
        admin=_admin(world,conn,key,mcp=True)
        consumed=conn.execute("""DELETE FROM admin_reset_grants
            WHERE token_hash=? AND administrator_id=? AND player_id=? AND expires>?""",
            (digest(authorization),admin,pid,world.real_clock().isoformat()))
        require(consumed.rowcount==1,"授权无效、已用过或已过期")
        return _complete_admin_reset(world,conn,admin,pid)
