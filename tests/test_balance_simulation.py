import json
from datetime import datetime, timedelta, timezone

from flower_garden import db, server, engine


def _prepare_scenario(tmp_path, monkeypatch, species_id, days, lease=False):
    monkeypatch.setattr(db,"DB_PATH",tmp_path/f"{species_id}-{days}.sqlite3")
    from flower_garden import storage
    monkeypatch.setattr(storage,"randint",lambda a,b:2)
    db.init_db()
    clock=[datetime(2026,6,1,tzinfo=timezone.utc)]
    monkeypatch.setattr(server,"now_utc",lambda:clock[0])
    monkeypatch.setattr(engine,"now_utc",lambda:clock[0])
    monkeypatch.setattr(server.facilities,"real_clock",lambda:clock[0])

    if lease:
        assert server.lease_flowerhouse("small")["ok"]
    if species_id=="marigold":
        pot_item="pot_small"
        pot_size=2.0
        soil_item="soil_basic"
    else:
        pot_item="pot_medium"
        pot_size=8.0
        soil_item="soil_basic"
        assert server.buy_item("seed_"+species_id,1)["ok"]
        assert server.buy_item(pot_item,1)["ok"]
        assert server.buy_item(soil_item,pot_size-4)["ok"]
    pot=server.create_pot(pot_item,0,0)
    assert pot["ok"],pot
    assert server.fill_pot(pot["pot_id"],pot_size,soil_item)["ok"]
    planted=server.plant_seed(species_id,pot["pot_id"])
    assert planted["ok"],planted
    return clock,pot["pot_id"],planted["plant_id"]


def _run_care_simulation(tmp_path, monkeypatch, species_id, days, lease=False, disease_free=False, treat_diseases=False):
    # Economic baselines isolate rent and yield from the independent disease system.
    if disease_free:
        monkeypatch.setattr(engine, "advance_plant_health",
                            lambda conn, plant_id, age, weather, water, soil, ventilation, health: health)
    clock,pot_id,plant_id=_prepare_scenario(tmp_path,monkeypatch,species_id,days,lease)
    if treat_diseases:
        # Supply emergency working capital so this comparison tests treatment, not bankruptcy.
        with db.connect() as conn:
            conn.execute("UPDATE account SET coins=coins+1000 WHERE id=1")
    harvests=[]
    fertilizer_purchases=0
    for day in range(1,days+1):
        clock[0]=datetime(2026,6,1,tzinfo=timezone.utc)+timedelta(days=day)
        if lease:
            with db.connect() as conn:
                server.accrue_facility_rent(conn,clock[0])
        plant=server.inspect_plant(plant_id)
        if not plant["alive"]:
            break
        if treat_diseases:
            for issue in plant["active_issues"]:
                item_id = issue["recommended_treatment"]
                treated = server.treat_plant(plant_id,item_id,issue["issue_id"])
                if not treated["ok"]:
                    assert server.buy_item(item_id,1)["ok"]
                    treated = server.treat_plant(plant_id,item_id,issue["issue_id"])
                assert treated["ok"],treated
            plant = server.inspect_plant(plant_id)
        if plant["stage"]=="flowering" and plant["flower_count"]>0:
            count=min(3,int(plant["flower_count"]))
            harvested=server.harvest_flowers(plant_id,count)
            assert harvested["ok"],harvested
            with db.connect() as conn:
                ids=[row["id"] for row in conn.execute(
                    "SELECT id FROM flowers WHERE plant_id=? AND status='inventory' ORDER BY id",
                    (plant_id,)).fetchall()]
            bouquet=server.make_bouquet(ids, "single_statement")
            assert bouquet["ok"],bouquet
            sold=server.sell_bouquet(bouquet["bouquet_id"])
            assert sold["ok"],sold
            harvests.append({"day":day,"flowers":count,"id":bouquet["bouquet_id"],"score":bouquet["score"]})
        if float(plant["nutrients"])<34:
            inventory={row["item_id"]:row["quantity"] for row in server.get_inventory()}
            if inventory.get("nutrient_balanced",0)<1:
                assert server.buy_item("nutrient_balanced",1)["ok"]
                fertilizer_purchases+=1
            assert server.apply_nutrient(plant_id,100,"nutrient_balanced")["ok"]
        assert server.water_plant(plant_id,150)["ok"]
    server.get_transactions()
    with db.connect() as c:
        for item in harvests:
            item["revenue"]=c.execute("SELECT revenue FROM consignments WHERE bouquet_id=?",(item["id"],)).fetchone()[0] or 0
    final=server.inspect_plant(plant_id)
    with db.connect() as conn:
        balance=float(conn.execute("SELECT coins FROM account WHERE id=1").fetchone()["coins"])
        rent=conn.execute("SELECT rent_due FROM facility_lease WHERE id=1").fetchone()
        rent_due=float(rent["rent_due"]) if rent else 0.0
        soil=conn.execute("SELECT * FROM soil_batches WHERE id=?",(conn.execute(
            "SELECT soil_batch_id FROM pots WHERE id=?",(pot_id,)).fetchone()["soil_batch_id"],)).fetchone()
        transactions=[dict(row) for row in conn.execute("SELECT * FROM transactions ORDER BY id").fetchall()]
    revenue=sum(x["revenue"] for x in harvests)
    expenses=sum(-float(x["amount"]) for x in transactions if float(x["amount"])<0)
    report={"species_id":species_id,"days_requested":days,"days_completed":day,
            "alive":bool(final["alive"]),"stage":final["stage"],"health":round(float(final["health"]),2),
            "death_reason":final.get("death_reason"),"severe_stress_hours":round(float(final["severe_stress_hours"]),2),
            "water":round(float(final["water"]),2),"nutrients":round(float(final["nutrients"]),2),
            "soil_npk":{"n":round(float(soil["nitrogen"]),2),"p":round(float(soil["phosphorus"]),2),
                        "k":round(float(soil["potassium"]),2)},
            "soil_condition":server.get_soil_status(pot_id)["condition_score"],
            "harvests":harvests,"revenue":round(revenue,2),"cash_expenses":round(expenses,2),
            "cash_net":round(revenue-expenses,2),"economic_net":round(revenue-expenses-rent_due,2),
            "balance":round(balance,2),
            "rent_due":round(rent_due,2),"fertilizer_purchases":fertilizer_purchases}
    return report


def test_30_day_marigold_care_harvest_and_sales_loop(tmp_path,monkeypatch):
    report=_run_care_simulation(tmp_path,monkeypatch,"marigold",30)
    print("P3_30_DAY_REPORT="+json.dumps(report,ensure_ascii=False,sort_keys=True))
    assert report["harvests"],report
    assert report["revenue"]>0
    assert report["soil_npk"]["n"]<65
    assert report["soil_condition"]>0


def test_90_day_mini_rose_rebloom_and_rent_cashflow(tmp_path,monkeypatch):
    report=_run_care_simulation(tmp_path,monkeypatch,"mini_rose",90,lease=True,disease_free=True)
    print("P3_90_DAY_REPORT="+json.dumps(report,ensure_ascii=False,sort_keys=True))
    assert report["harvests"],report
    assert len(report["harvests"])>=2,report
    assert report["rent_due"]==240.0,report
    assert report["revenue"]>0
    assert report["cash_expenses"]>0
    assert report["soil_condition"]>0


def test_90_day_mini_rose_free_balcony_baseline(tmp_path,monkeypatch):
    report=_run_care_simulation(tmp_path,monkeypatch,"mini_rose",90,lease=False,disease_free=True)
    print("P3_90_DAY_FREE_BALCONY_REPORT="+json.dumps(report,ensure_ascii=False,sort_keys=True))
    assert report["alive"],report
    assert len(report["harvests"])==3,report
    assert report["rent_due"]==0
    assert report["revenue"]>0
    assert report["economic_net"]>0
    assert report["economic_net"]==round(report["revenue"]-report["cash_expenses"],2)




def test_90_day_untreated_mini_rose_disease_is_fatal(tmp_path,monkeypatch):
    report=_run_care_simulation(tmp_path,monkeypatch,"mini_rose",90)
    assert not report["alive"],report
    assert report["days_completed"] < 90,report
    assert report["health"] == 0,report


def test_90_day_treated_mini_rose_survives(tmp_path,monkeypatch):
    report=_run_care_simulation(tmp_path,monkeypatch,"mini_rose",90,treat_diseases=True)
    assert report["alive"],report
    assert report["days_completed"] == 90,report
    assert len(report["harvests"]) >= 3,report
