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
    from flower_garden import engine
    from flower_garden.catalog import SPECIES
    with db.connect() as conn:
        stems=conn.execute("SELECT species_id,score FROM flowers WHERE plant_id=? ORDER BY id",(plant_id,)).fetchall()
        expected=round(sum(engine.market_quote("flower:"+stem["species_id"],
            SPECIES[stem["species_id"]]["base_flower_price"],conn=conn,offset=index)*stem["score"]/100
            for index,stem in enumerate(stems))*1.2,2)
    assert bouquet["actual_price"] == expected

    sold=server.sell_bouquet(bouquet["bouquet_id"])
    assert sold["ok"]
    assert sold["status"] == "listed" and sold["revenue"] is None
    from datetime import datetime
    due=datetime.fromisoformat(sold["due"])
    monkeypatch.setattr(server,"now_utc",lambda:due)
    server.get_garden_status()
    with db.connect() as conn:
        row=conn.execute("SELECT * FROM bouquets").fetchone()
        assert row["status"]=="sold"
        assert row["actual_price"]==round(expected*row["score"]/bouquet["score"],2)
    assert server.sell_bouquet(bouquet["bouquet_id"])["ok"] is False


def test_nutrient_is_not_spent_if_offline_simulation_kills_plant(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"dead-plant.sqlite3")
    db.init_db()
    now=datetime.now(timezone.utc)
    with db.connect() as conn:
        conn.execute("""INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,occupied_by)
            VALUES('pot_small',2,2,100,225,1)""")
        conn.execute("""INSERT INTO plants(
            id,species_id,pot_id,planted_at,last_simulated_at,age_hours,stage,health,water,
            nutrients,stress_hours,severe_stress_hours,alive,flower_count,root_health,
            height_cm,canopy_cm,branch_count,leaf_count,root_volume_l)
            VALUES(1,'marigold',1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ((now-timedelta(days=20)).isoformat(),(now-timedelta(days=4)).isoformat(),
             24*20,'vegetative',1,0,10,95,95,1,0,50,5,3,1,2,1.5))
        before=conn.execute("SELECT quantity FROM inventory WHERE item_id='nutrient_balanced'").fetchone()["quantity"]
    result=server.apply_nutrient(1,10)
    assert result["ok"] is False
    assert "已死亡" in result["error"]
    with db.connect() as conn:
        after=conn.execute("SELECT quantity FROM inventory WHERE item_id='nutrient_balanced'").fetchone()["quantity"]
        alive=conn.execute("SELECT alive FROM plants WHERE id=1").fetchone()["alive"]
    assert alive == 0
    assert after == before

