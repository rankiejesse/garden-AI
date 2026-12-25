from flower_garden import db, server

def test_mcp_garden_flow_from_free_balcony_to_bouquet_sale(tmp_path, monkeypatch):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"mcp-flow.sqlite3")
    db.init_db()

    status=server.get_garden_status()
    assert status["facility"]["kind"] == "free_balcony"
    assert status["coins"] > 0

    pot=server.create_pot("pot_small",x_cm=0,y_cm=0)
    assert pot["ok"]
    pot_id=pot["pot_id"]
    assert server.fill_pot(pot_id,2)["ok"]

    planted=server.plant_seed("marigold",pot_id)
    assert planted["ok"]
    plant_id=planted["plant_id"]

    # Place the plant in a ripe flowering state so this test exercises the
    # business flow without waiting for real elapsed growth days.
    with db.connect() as conn:
        conn.execute("""UPDATE plants SET stage='flowering',flower_count=2,
            health=95,water=65,nutrients=65 WHERE id=?""",(plant_id,))

    harvested=server.harvest_flowers(plant_id,2)
    assert harvested["ok"]
    assert len(harvested["individual_scores"]) == 2

    with db.connect() as conn:
        flower_ids=[r["id"] for r in conn.execute(
            "SELECT id FROM flowers WHERE plant_id=? ORDER BY id",(plant_id,))]

    bouquet=server.make_bouquet(flower_ids,"florist_mix")
    assert bouquet["ok"]
    expected=round(bouquet["market_price"]*1.2*bouquet["score"]/100,2)
    assert bouquet["actual_price"] == expected

    sold=server.sell_bouquet(bouquet["bouquet_id"])
    assert sold["ok"]
    assert sold["revenue"] == expected
    assert server.sell_bouquet(bouquet["bouquet_id"])["ok"] is False
