from datetime import datetime, timedelta

import pytest

from flower_garden import bees, db, engine, festival, server


def at(text):
    return datetime.fromisoformat(f"2027-06-{text}+08:00")


@pytest.fixture
def game(tmp_path,monkeypatch):
    now=[at("17T23:59:00")]
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"festival.sqlite3")
    for module in (server,engine):
        monkeypatch.setattr(module,"now_utc",lambda:now[0])
    db.init_db()
    with db.connect() as c:
        c.execute("UPDATE account SET coins=10000")
    return now


def action(name,**args):
    return server.mcp._tool_manager.get_tool(name).fn(**args)


def test_festival_time_shop_discount_purchases_and_packaging(game):
    assert not festival.active(game[0])
    assert not festival.active(at("21T00:00:00"))
    game[0]=at("18T00:00:00")
    assert action("get_gardener_festival")["remaining_hours"]==72
    products={row["item_id"]:row for row in server.get_shop_catalog()}
    assert products["permanent_cottage"]["price"]==2850
    assert action("buy_cottage")["cost"]==2850
    assert server.get_garden_status()["warehouse"]["capacity"]==80
    assert server.buy_balcony_expansion(1)["cost"]==2850
    assert server.buy_item("soil_basic",1.5)["cost"]==round(4.5*.95,2)
    assert server.create_pot("pot_small")["ok"]
    assert server.fill_pot(1,2)["ok"]
    p=server.plant_seed("marigold",1)["plant_id"]
    with db.connect() as c:
        flower=c.execute("""INSERT INTO flowers(plant_id,species_id,harvested_at,score)
            VALUES(?,'marigold',?,100)""",(p,game[0].isoformat())).lastrowid
    assert server.quote_bouquet([flower],"single_statement")["packaging_cost"]==1
    assert action("get_season_board")["classic_show"]["fee"]==14
    assert server.enter_flower_exhibition(flower)["receipt"]["fee"]==14
    game[0]=at("21T00:00:00")
    assert server.quote_bouquet([flower],"single_statement")["packaging_cost"]==2


def test_capture_and_wish_apply_at_action_time(game,monkeypatch):
    game[0]=at("18T00:00:00")
    assert server.create_pot("pot_small")["ok"]
    assert server.fill_pot(1,2)["ok"]
    p=server.plant_seed("marigold",1)["plant_id"]
    with db.connect() as c:
        c.execute("UPDATE plants SET stage='flowering',flower_count=1 WHERE id=?",(p,))
    calls=[]
    monkeypatch.setattr(bees,"capture_roll",lambda conn,n,chance: calls.append(chance) or True)
    monkeypatch.setattr(bees,"capture_queen_roll",lambda *_:False)
    assert server.capture_bee()["caught"]
    assert calls==[.5]
    assert not server.capture_bee()["ok"]
    assert server.buy_item("pot_small")["ok"]
    assert server.create_pot("pot_small",40,0)["ok"]
    assert server.buy_item("soil_basic",2)["ok"]
    assert server.fill_pot(2,2)["ok"]
    assert server.buy_item("seed_marigold")["ok"]
    p=server.plant_seed("marigold",2)["plant_id"]
    assert server.use_bee(p,1)["bonus_percentage_points"]==4
    assert not server.use_bee(p,1)["ok"]
    game[0]+=timedelta(days=3)
    with db.connect() as c:
        assert c.execute("SELECT bonus FROM bee_festival_wishes WHERE plant_id=?",(p,)).fetchone()[0]==4
