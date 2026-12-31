from datetime import datetime, timezone

import pytest

from flower_garden import db, multiplayer as mp


def test_all_gift_kinds_preserve_stock_and_block_regifting(tmp_path):
    world=mp.World(tmp_path/"world.sqlite3",lambda:datetime(2026,7,1,tzinfo=timezone.utc))
    source=world.register("送礼园丁")["player_key"]
    recipient=world.register("收礼园丁")["player_key"]
    world.friendship(source,"0001")
    world.friendship(recipient,"0000","accept")
    with world._transaction() as (c,now):
        path=world._load(c,now,1,tmp_path)
        with db.using_database(path),db.connect() as local:
            date=now.isoformat()
            pot=local.execute("INSERT INTO pots(item_id,capacity_l,soil_l,durability,footprint_cm2,x_cm,y_cm) VALUES('pot_small',2,2,100,225,0,0)").lastrowid
            plant=local.execute("INSERT INTO plants(species_id,pot_id,planted_at,last_simulated_at) VALUES('marigold',?,?,?)",(pot,date,date)).lastrowid
            for status in ("inventory","dried","dried","dried","used"):
                local.execute("INSERT INTO flowers(plant_id,species_id,harvested_at,score,status) VALUES(?,'marigold',?,87,?)",(plant,date,status))
            local.executemany("INSERT INTO dried_flowers(flower_id,preserved_at,dedication) VALUES(?,?,'原寄语')",
                              [(key,date) for key in (2,3,4)])
            local.execute("INSERT INTO keepsakes(id,name,created) VALUES(1,'纪念束',?)",(date,))
            local.executemany("INSERT INTO keepsake_stems VALUES(?,1)",[(2,),(3,)])
            local.execute("INSERT INTO bouquets(id,created_at,score,market_price,actual_price) VALUES(1,?,87,20,20)",(date,))
            local.execute("INSERT INTO bouquet_flowers VALUES(1,5)")
            local.execute("INSERT INTO bee_honey_stock VALUES('wildflower',3,3)")
        world._save(c,1,path)
    options=world.gift_items(source)["items"]
    assert {item["kind"] for item in options}=={"flower","dried_flower","dried_bouquet","bouquet","honey"}
    for option in options:
        args=(source,"0001",option["kind"],option["item_id"])
        outcome=world.gift_item(*args,note="送你一份春天",request_id=option["kind"])
        assert outcome["ok"]
        assert world.gift_item(*args,note="送你一份春天",request_id=option["kind"])==outcome
    assert world.gift_items(recipient)["items"]==[]
    with pytest.raises(mp.WorldError,match="不能转赠"):
        world.transfer_flower(recipient,"0000","gift",flower_id=1)
    with pytest.raises(mp.WorldError,match="不可赠送"):
        world.gift_item(recipient,"0000","honey","wildflower")
    assert world.notifications(recipient)["events"][0]["detail"]["note"]=="送你一份春天"
    assert world.call(recipient,"sell_honey",{"honey_type":"wildflower"})["ok"]
