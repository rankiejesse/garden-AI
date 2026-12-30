from datetime import datetime, timezone
import pytest
from flower_garden import aid, db, server

def at(day):
    return datetime.fromisoformat(day + "T12:00:00+08:00")

@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path/"garden.sqlite3")
    db.init_db()
    def set_balance(value):
        with db.connect() as c:
            c.execute("UPDATE account SET coins=? WHERE id=1", (value,))
    return set_balance

def test_eligible_success_and_duplicate(garden, monkeypatch):
    garden(1.48)
    monkeypatch.setattr(server, "now_utc", lambda: at("2027-01-05"))
    monkeypatch.setattr(aid.random, "random", lambda: 0.39)
    r=server.claim_gardener_aid()
    assert r["received"]==1 and r["balance"]==2.48 and r["today_result"]["won"]
    assert server.claim_gardener_aid()["received"]==0
    db.init_db()
    assert server.get_garden_status()["coins"]==2.48
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM gardener_aid_draws").fetchone()[0]==1
        assert c.execute("SELECT COUNT(*) FROM transactions WHERE kind='aid'").fetchone()[0]==1

def test_failed_draw_never_rerolls(garden, monkeypatch):
    garden(0)
    monkeypatch.setattr(server,"now_utc",lambda:at("2027-01-15"))
    monkeypatch.setattr(aid.random,"random",lambda:0.50)
    r=server.claim_gardener_aid()
    assert r["today_result"]=={"won":False,"amount":0}
    monkeypatch.setattr(aid.random,"random",lambda:0.0)
    assert server.claim_gardener_aid()["balance"]==0

def test_offline_multiple_dates_stops_at_threshold(garden, monkeypatch):
    garden(7.48)
    today=[at("2027-01-04")]
    monkeypatch.setattr(server,"now_utc",lambda:today[0])
    monkeypatch.setattr(aid.random,"random",lambda:0)
    assert server.claim_gardener_aid()["draws"]==[]
    today[0]=at("2027-02-01")
    r=server.claim_gardener_aid()
    assert [x["date"] for x in r["draws"]]==["2027-01-05","2027-01-10","2027-01-15"]
    assert r["received"]==3 and r["balance"]==10.48

def test_exact_threshold_and_same_day_after_purchase(garden, monkeypatch):
    garden(10)
    monkeypatch.setattr(server,"now_utc",lambda:at("2027-01-25"))
    monkeypatch.setattr(aid.random,"random",lambda:0.0)
    assert server.claim_gardener_aid()["draws"]==[]
    # Soil costs three per litre; the free-standing game purchase leaves 1.5.
    assert server.buy_item("soil_basic",.5)["ok"]
    assert server.claim_gardener_aid()["balance"]==9.5
    assert server.claim_gardener_aid()["received"]==0

def test_no_retroactive_rewards_before_upgrade_and_cn_date(garden, monkeypatch):
    garden(0)
    now=datetime(2027,2,4,16,1,tzinfo=timezone.utc) # Beijing February 5
    monkeypatch.setattr(server,"now_utc",lambda:now)
    monkeypatch.setattr(aid.random,"random",lambda:0.0)
    r=server.claim_gardener_aid()
    assert r["date"]=="2027-02-05"
    assert r["received"]==1 and len(r["draws"])==1

def test_balance_changes_do_not_create_retroactive_draws(garden, monkeypatch):
    garden(11)
    today=[at("2027-01-05")]
    monkeypatch.setattr(server,"now_utc",lambda:today[0])
    monkeypatch.setattr(aid.random,"random",lambda:0)
    assert server.claim_gardener_aid()["received"]==0
    # January 5 starts above the threshold. Spending on January 10 makes that day's draw available.
    today[0]=at("2027-01-10")
    assert server.buy_item("soil_basic",1)["balance"]==8
    today[0]=at("2027-01-16")
    r=server.claim_gardener_aid()
    assert r["received"]==2
    assert [x["date"] for x in r["draws"]]==["2027-01-10","2027-01-15"]
    assert r["balance"]==10

def test_clock_rollback_does_not_reopen_a_date(garden,monkeypatch):
    garden(0)
    today=[at("2027-01-25")]
    monkeypatch.setattr(server,"now_utc",lambda:today[0])
    monkeypatch.setattr(aid.random,"random",lambda:0)
    assert server.claim_gardener_aid()["received"]==1
    today[0]=at("2027-01-15")
    assert not server.claim_gardener_aid()["draws"]
    today[0]=at("2027-01-25")
    assert not server.claim_gardener_aid()["draws"]


def test_upgrade_keeps_draws_and_skips_past_new_draw_dates(garden,monkeypatch):
    garden(0)
    monkeypatch.setattr(server,"now_utc",lambda:at("2027-01-20"))
    monkeypatch.setattr(aid.random,"random",lambda:0)
    with db.connect() as conn:
        conn.execute("INSERT INTO gardener_aid_clock VALUES(1,'2027-01-05')")
        conn.execute("INSERT INTO gardener_aid_draws VALUES('2027-01-05',0,0,0)")
    assert [row["date"] for row in server.claim_gardener_aid()["draws"]]==["2027-01-20"]
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM gardener_aid_draws").fetchone()[0]==2


def test_account_day_limit_shared_across_saves(garden,monkeypatch,tmp_path):
    from flower_garden import multiplayer
    garden(0)
    monkeypatch.setattr(server,"now_utc",lambda:at("2027-01-10"))
    monkeypatch.setattr(aid.random,"random",lambda:0)
    world=multiplayer.World(tmp_path/"world.sqlite3")
    world.register("低保园丁")
    with world._transaction() as (conn,_),aid.using_account(conn,1):
        assert server.claim_gardener_aid()["received"]==1
        with db.using_database(tmp_path/"separate-solo.sqlite3"):
            db.init_db()
            with db.connect() as local:
                local.execute("UPDATE account SET coins=0")
            result=server.claim_gardener_aid()
            assert result["received"]==0 and not result["eligible_today"]
