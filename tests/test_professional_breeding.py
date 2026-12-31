from concurrent.futures import ThreadPoolExecutor
import json

from flower_garden import db, multiplayer as mp


def seed(world, player, folder, *, resistance=8, balance=100, color="琥珀镶边"):
    with world._transaction() as (conn,now):
        path=world._load(conn,now,player,folder)
        with db.using_database(path),db.connect() as local:
            local.execute("UPDATE account SET coins=?",(balance,))
            local.execute("UPDATE inventory SET quantity=1 WHERE item_id='seed_trait_analyzer'")
            local.execute("UPDATE inventory SET quantity=3 WHERE item_id='seed_trait_reagent'")
            origin={"species_id":"marigold","father_id":1,"mother_id":2,
                    "breeder":{"name":f"园丁{player}","player_id":f"{player-1:04d}"}}
            identifier=local.execute("INSERT INTO hybrid_seeds(traits,origin) VALUES(?,?)",
                (json.dumps([color,"单瓣","清甜",resistance]),json.dumps(origin))).lastrowid
        world._save(conn,player,path)
    return identifier


def test_registry_discovery_market_race_and_persistent_traits(tmp_path):
    world=mp.World(tmp_path/"world.sqlite")
    keys=[world.register(f"园丁{i}")["player_key"] for i in range(1,5)]
    s1=seed(world,1,tmp_path)
    s2=seed(world,2,tmp_path,resistance=10)
    seed(world,3,tmp_path)
    seed(world,4,tmp_path,balance=0)
    def scan(pair):
        i,identifier=pair
        return world.call(keys[i],"inspect_hybrid_seed",{"seed_id":identifier})
    with ThreadPoolExecutor(max_workers=2) as pool:
        scans=list(pool.map(scan,[(0,s1),(1,s2)]))
    champion=next(i for i,result in enumerate(scans) if result["seed"]["cultivar"]["can_name"])
    assert sum(result["seed"]["cultivar"]["can_name"] for result in scans)==1
    assert scans[0]["seed"]["cultivar"]["id"]==scans[1]["seed"]["cultivar"]["id"]
    assert scan((0,s1))["reagent_used"]==0
    entry=scans[0]["seed"]["cultivar"]["id"]
    def name(i):
        return world.call(keys[champion],"name_registered_cultivar",{"cultivar_id":entry,"name":f"秋光{i}"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(result["ok"] for result in pool.map(name,[1,2]))==1
    assert not world.call(keys[1-champion],"name_registered_cultivar",{"cultivar_id":entry,"name":"另起名字"})["ok"]
    assert world.solo_call(keys[0],"get_cultivar_registry")["entries"]==[]
    listing=world.seed_market(keys[0],"list",seed_id=s1,price=20)["listing_id"]
    assert not world.call(keys[0],"sow_hybrid_seed",{"seed_id":s1,"pot_id":1})["ok"]
    assert world.seed_market(keys[0],"withdraw",listing_id=listing)["ok"]
    listing=world.seed_market(keys[0],"list",seed_id=s1,price=20)["listing_id"]
    assert world.seed_market(keys[1],species_id="marigold",color="琥珀镶边")["items"][0]["id"]==listing
    ordinary=seed(world,2,tmp_path,color="橙黄")
    assert "rare_color" not in next(row for row in world.call(keys[1],"get_breeding_status")["seeds"]
                                    if row["id"]==ordinary)
    assert world.call(keys[1],"inspect_hybrid_seed",{"seed_id":ordinary})["seed"]["rare_color"] is False
    common_listing=world.seed_market(keys[1],"list",seed_id=ordinary,price=20)["listing_id"]
    assert [row["id"] for row in world.seed_market(keys[2],limit=1)["items"]]==[common_listing]
    rare=world.seed_market(keys[2],rare_only=True,limit=1)["items"]
    assert [row["id"] for row in rare]==[listing] and rare[0]["rare_color"]
    def buy(i):
        try:
            return world.seed_market(keys[i],"buy",listing_id=listing)
        except mp.WorldError:
            return {"ok":False}
    assert not buy(0)["ok"]
    assert not buy(3)["ok"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        bought=list(pool.map(buy,[1,2]))
    assert sum(x["ok"] for x in bought)==1
    winner=next(i+1 for i,result in enumerate(bought) if result["ok"])
    result=next(result for result in bought if result["ok"])
    assert result["fee"]==1 and result["seller_proceeds"]==19
    received=world.call(keys[winner],"inspect_hybrid_seed",{"seed_id":result["seed_id"]})
    assert received["reagent_used"]==0 and received["seed"]["traits"]==scans[0]["seed"]["traits"]
    assert received["seed"]["origin"]["breeder"]["player_id"]=="0000"
    assert world.call(keys[0],"get_breeding_status")["seeds"]==[]
    assert world.seed_market(keys[0],"history")["items"][0]["status"]=="sold"
    ledger=world.call(keys[0],"get_transactions")
    assert [(row["kind"],row["amount"]) for row in ledger[:2]]==[("seed_market_fee",-1),("seed_sale",20)]


def test_hybrid_seed_gift_is_atomic_and_shares_two_day_cooldown(tmp_path):
    from datetime import datetime, timedelta, timezone
    import pytest

    clock = [datetime(2026, 6, 1, tzinfo=timezone.utc)]
    world = mp.World(tmp_path/"world.sqlite", real_clock=lambda: clock[0])
    sender, first, second = [world.register(f"Test{i}")["player_key"] for i in range(3)]
    for index, receiver in enumerate((first, second), 1):
        world.friendship(sender, f"{index:04d}")
        world.friendship(receiver, "0000", "accept")
    original = seed(world, 1, tmp_path)
    other = seed(world, 1, tmp_path, resistance=10)
    detected = world.call(sender, "inspect_hybrid_seed", {"seed_id": original})["seed"]
    with pytest.raises(mp.WorldError):
        world.gift_item(sender, "0001", "hybrid_seed", "999", note="hello")
    assert world.gift_items(sender)["hybrid_seed_gift"]["can_gift"]

    def send(target):
        try:
            return world.gift_item(sender, target, "hybrid_seed", str(original), note="hello")
        except mp.WorldError:
            return None

    targets = ("0001", "0002")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, targets))
    assert sum(result is not None for result in results) == 1
    winner = next(index for index, result in enumerate(results) if result)
    recipient = (first, second)[winner]
    received = world.call(recipient, "get_breeding_status")["seeds"][0]
    assert received["traits"] == detected["traits"]
    assert received["cultivar"]["id"] == detected["cultivar"]["id"]
    assert received["origin"]["breeder"]["player_id"] == "0000"
    assert received["origin"]["gift_from"]["note"] == "hello"
    assert not world.call((first, second)[1-winner], "get_breeding_status")["seeds"]
    assert not [item for item in world.gift_items(recipient)["items"] if item["kind"] == "hybrid_seed"]
    with pytest.raises(mp.WorldError):
        world.gift_item(recipient, "0000", "hybrid_seed", str(received["id"]))
    with pytest.raises(mp.WorldError):
        world.seed_market(recipient, "list", seed_id=received["id"], price=20)
    clock[0] += timedelta(hours=9, minutes=35)
    assert not world.gift_items(sender)["hybrid_seed_gift"]["can_gift"]
    clock[0] += timedelta(minutes=1)
    assert world.gift_items(sender)["hybrid_seed_gift"]["can_gift"]
    assert world.gift_item(sender, "0001", "hybrid_seed", str(other))["ok"]
