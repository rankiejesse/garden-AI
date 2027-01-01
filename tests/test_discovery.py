import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from flower_garden import db, engine, server as s, discovery
from flower_garden.fair import PALETTES
from flower_garden.seasons import LIMITED, genes


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path/"garden.sqlite3")
    now=[datetime(2027,8,1,12,tzinfo=timezone.utc)]
    for mod in (s,engine):
        monkeypatch.setattr(mod,"now_utc",lambda:now[0])
    db.init_db()
    assert s.create_pot("pot_small")["ok"]
    assert s.fill_pot(1,2)["ok"]
    return now


def tool(tool_name, **args):
    return asyncio.run(s.mcp._tool_manager.call_tool(tool_name,args))


def seed():
    return s.plant_seed("marigold",1)["plant_id"]


def test_empty_counts_and_no_spoiler(garden):
    g=s.get_collection()
    for k,total in (("flowers",26),("colors",145),("ordinary_colors",143),("rare_colors",36),
                    ("seasonal_cultivars",4),("forms",3),("scents",4),("bouquets",12),
                    ("orders",10),("shows",8),("issues",10)):
        assert g[k]=={"unlocked":0,"total":total,"locked":total,"entries":[]}
    p=seed()
    assert s.inspect_plant(p)["color"]=="未解锁"
    assert s.inspect_plant(p)["growth_feedback"]["color"]=="未解锁"
    assert s.get_collection()["flowers"]["unlocked"]==0
    guide=tool("color_guide",species_id="marigold")
    assert guide["marigold"]["percent"]=={}
    assert guide["marigold"]["locked"]==5
    from flower_garden.dashboard import render
    with db.connect() as c:
        c.execute("PRAGMA query_only=ON")
        page=render(c)
        assert "发现图鉴" in page and "花色</span><small>0/145" in page and "未知 · 145 项" in page
        assert all(col not in page for col in PALETTES["marigold"])


def test_first_bloom_even_if_offline_death_and_no_harvest(garden):
    p=seed()
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='bud',age_hours=216,water=95,nutrients=99 WHERE id=?",(p,))
        original=c.execute("SELECT * FROM plants WHERE id=?",(p,)).fetchone()
        engine.simulate_plant(c,original,garden[0]+timedelta(days=40),
                              weather={"temperature":23,"light":.85,"rain_to_pot":.3,"humidity":55})
        assert c.execute("SELECT alive FROM plants WHERE id=?",(p,)).fetchone()[0]==0
        assert c.execute("SELECT COUNT(*) FROM flowers").fetchone()[0]==0
        assert discovery.has_bloom(c,p)
        color=genes(c,p)[0]
        assert discovery.public_color(c,p)==color
        assert discovery.summary(c)["colors"]["unlocked"]==1
    garden[0]+=timedelta(days=40)
    assert s.uproot_plant(p)["ok"]
    db.init_db()
    assert s.get_collection()["flowers"]["unlocked"]==1


def test_backfill_harvested_color_and_no_guessed_bloom(garden):
    p=seed()
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=2 WHERE id=?",(p,))
    h=s.harvest_flowers(p,2); assert h["ok"]
    assert s.make_bouquet(h["flower_ids"],"single_statement")["ok"]
    assert s.sell_bouquet(1)["ok"]
    assert s.uproot_plant(p,True)["ok"]
    p2=seed()
    with db.connect() as c:
        c.execute("UPDATE plants SET alive=0,stage='dead',age_hours=999 WHERE id=?",(p2,))
        c.execute("DROP TABLE flower_discoveries")
    db.init_db()
    db.init_db()
    g=s.get_collection()
    assert g["flowers"]["unlocked"]==1 and g["colors"]["unlocked"]==1
    assert g["achievements"]["opened_plants"]==1
    assert g["bouquets"]["entries"]==["一枝成诗"]
    with db.connect() as c:
        assert c.execute("SELECT source FROM flower_discoveries").fetchone()[0]=="legacy_harvest"
        assert not discovery.has_bloom(c,p2)


def test_seasonal_special_color_hidden_then_unlocked(garden):
    # August seasonal zinnia has a color outside its ordinary palette.
    assert s.buy_item("seed_zinnia",1)["ok"]
    result=tool("plant_seasonal",pot_id=1)
    assert result["ok"]
    p=result["plant_id"]
    board=tool("get_season_board")
    assert board["traits"] is None and board["cultivars"][0]["color"] is None
    assert s.get_collection()["seasonal_cultivars"]["unlocked"]==0
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=2 WHERE id=?",(p,))
        original=c.execute("SELECT * FROM plants WHERE id=?",(p,)).fetchone()
        engine.simulate_plant(c,original,garden[0])
    g=s.get_collection()
    assert g["seasonal_cultivars"]["entries"]==["晴昼"]
    assert g["colors"]["unlocked"]==1 and g["ordinary_colors"]["unlocked"]==0
    assert g["colors"]["entries"][0]["kind"]=="seasonal"
    assert s.inspect_plant(p)["color"]==LIMITED["summer"][2]


def test_issue_only_on_diagnosis_and_once_after_restart(garden):
    p=seed()
    with db.connect() as c:
        c.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
                     VALUES(?,'aphids','pest',18,'active',1,1)""",(p,))
    assert s.get_collection()["issues"]["unlocked"]==0
    db.init_db()
    assert s.get_collection()["issues"]["unlocked"]==0
    assert s.diagnose_plant(p)["issues"][0]["issue_id"]=="aphids"
    assert s.get_collection()["issues"]["entries"]==[{"id":"aphids","name":"蚜虫","cured":False}]
    assert s.buy_item("insecticidal_soap",1)["ok"]
    assert s.treat_plant(p,"insecticidal_soap","aphids")["resolved"]
    assert s.get_collection()["issues"]["entries"]==[{"id":"aphids","name":"蚜虫","cured":True}]


def test_legacy_issue_migration(garden):
    p=seed()
    with db.connect() as c:
        c.execute("""INSERT INTO plant_issues(plant_id,issue_id,issue_type,severity,status,onset_day,last_progress_day)
                     VALUES(?,'thrips','pest',0,'resolved',1,1)""",(p,))
        c.execute("DELETE FROM discovery_migrations")
    db.init_db()
    assert s.get_collection()["issues"]["entries"]==[{"id":"thrips","name":"蓟马","cured":True}]


def test_order_and_medal_history(garden):
    p=seed()
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=2 WHERE id=?",(p,))
    h=s.harvest_flowers(p,2)
    with db.connect() as c:
        c.execute("INSERT INTO fulfilled_orders VALUES(?,?,?,?)",("fest-2027-12-25",h["flower_ids"][0],10,garden[0].isoformat()))
        c.execute("INSERT INTO fair_results VALUES(?,?,?,?,?,?)",("普通-2-solo","一枝独秀","银奖",85,8,garden[0].isoformat()))
    before=s.get_garden_status()["coins"]
    g=s.get_collection()
    assert g["orders"]["entries"]==["冬日花礼"]
    assert g["shows"]["entries"][0]["best_grade"]=="银奖"
    assert g["medals"]["entries"]==["银奖"]
    assert s.get_garden_status()["coins"]==before


def test_hybrid_names_known_traits_hidden_until_bloom(garden):
    assert s.buy_item("pot_medium",1)["ok"]
    assert s.create_pot("pot_medium",40,0)["ok"]
    assert s.buy_item("soil_basic",4)["ok"]
    assert s.fill_pot(2,6)["ok"]
    first=seed()
    second=s.plant_seed("marigold",2)["plant_id"]
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=1 WHERE id IN (?,?)",(first,second))
    assert s.buy_item("pollination_brush")["ok"]
    pod=tool("pollinate_flowers",father_plant_id=first,mother_plant_id=second)["pod"]
    garden[0]=datetime.fromisoformat(pod["ready_at"])
    seeds=tool("harvest_hybrid_seeds",pollination_id=pod["id"])["seed_ids"]
    child=tool("sow_hybrid_seed",seed_id=seeds[0],pot_id=2)
    assert child["ok"] and child["sterile"] and not child["discovered"]
    cid=child["plant_id"]
    assert not tool("name_hybrid",plant_id=cid,name="春光")["ok"]
    assert s.inspect_plant(cid)["color"]=="未解锁"
    assert s.get_collection()["achievements"]["hybrids_created"]==1
    assert s.get_collection()["achievements"]["hybrids_bloomed"]==0
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=2 WHERE id=?",(cid,))
    assert tool("name_hybrid",plant_id=cid,name="春光")["ok"]
    r=s.get_collection()
    assert r["achievements"]["hybrids_bloomed"]==1
    assert r["achievements"]["hybrids"][0]["name"]=="春光"
    assert tool("get_season_board")["cultivars"][0]["discovered"]


def test_discovery_tracks_distinct_species_color_not_repeated_flowers(garden):
    p=seed()
    with db.connect() as c:
        c.execute("INSERT INTO cultivars VALUES(?, '罕见', '琥珀镶边', '单瓣', '清甜', 1, NULL, NULL)",(p,))
        c.execute("UPDATE plants SET stage='flowering',flower_count=2 WHERE id=?",(p,))
    assert s.harvest_flowers(p,2)["ok"]
    initial=s.get_collection()
    assert initial["colors"]["unlocked"]==1 and initial["rare_colors"]["unlocked"]==1
    guide=tool("color_guide",species_id="marigold")
    assert guide["marigold"]["percent"]=={"琥珀镶边":2}
    assert guide["marigold"]["locked"]==4
    assert s.get_collection()==initial
