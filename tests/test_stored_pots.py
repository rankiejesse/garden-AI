from uuid import uuid4

from flower_garden import multiplayer


def test_store_and_replace_empty_pot_with_original_soil(tmp_path):
    world=multiplayer.World(tmp_path/"packed.sqlite3")
    session,key,_=world.open_browser_account("收盆验收","sample-password")
    def act(name,**args):
        return world.call(key,name,args,uuid4().hex)
    pot=act("create_pot",item_id="pot_small",x_cm=30,y_cm=55)["pot_id"]
    assert act("fill_pot",pot_id=pot,soil_l=2)["ok"]
    assert act("buy_item",item_id="plant_labels")["ok"]
    assert act("label_garden_item",target="pot",target_id=pot,label="带土的盆")["ok"]
    assert act("store_pot",pot_id=pot)["soil_l"]==2
    assert not act("store_pot",pot_id=pot)["ok"]
    assert not act("plant_seed",pot_id=pot,species_id="marigold")["ok"]
    assert act("get_garden_status")["pots"]==[]
    assert act("list_stored_pots")["pots"][0]["label"]=="带土的盆"
    assert world.solo_call(key,"list_stored_pots")["pots"]==[]
    assert act("buy_item",item_id="pot_small")["ok"]
    assert act("create_pot",item_id="pot_small",x_cm=30,y_cm=55)["ok"]
    assert not act("place_stored_pot",pot_id=pot,x_cm=30,y_cm=55)["ok"]
    assert act("place_stored_pot",pot_id=pot,x_cm=90,y_cm=55)["soil_l"]==2
    assert act("buy_item",item_id="seed_marigold")["ok"]
    assert act("plant_seed",pot_id=pot,species_id="marigold")["ok"]
    assert not act("store_pot",pot_id=pot)["ok"]
    assert world.browser_profiles([session])
