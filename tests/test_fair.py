import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from flower_garden import db, engine, server as s
from flower_garden.fair import PALETTES, draw_color, shows, premiums, qualifies


class Fair(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db,"DB_PATH",Path(tmp)/"fair.db"))
        self.now = datetime(2026,6,1,tzinfo=timezone.utc)
        for mod in (s,engine):
            self.enterContext(patch.object(mod,"now_utc",lambda:self.now))
        db.init_db()
        s.create_pot("pot_small")
        s.fill_pot(1,2)
        s.plant_seed("marigold",1)

    def tool(self,name,**args):
        return asyncio.run(s.mcp._tool_manager.call_tool(name,args))

    def cut(self):
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='flowering',flower_count=3")
        self.assertTrue(s.harvest_flowers(1,3)["ok"])

    def test_palettes_and_calendar(self):
        self.assertEqual(set(PALETTES),set(s.SPECIES))
        for k,p in PALETTES.items():
            self.assertEqual(sum(p.values()),100)
            self.assertNotIn(draw_color(k,Random(1),list(p)[:2]),list(p)[:2])
        self.assertEqual(len({e["theme"] for i in range(180) for e in shows(self.now+timedelta(days=i))}),8)
        self.assertEqual(premiums(self.now.replace(month=2,day=14))["rose"],1.35)
        self.assertFalse(premiums(self.now.replace(month=2,day=15)))
        self.assertTrue(qualifies("rare",[dict(species_id="mini_rose",color="烟紫",bred=False)]))

    def test_holding(self):
        with db.connect() as c:
            c.execute("UPDATE plants SET species_id='mini_rose',stage='flowering',flower_count=3,age_hours=768")
        s.harvest_flowers(1,2)
        for day in range(1,46):
            self.now+=timedelta(days=1)
            p=s.inspect_plant(1)
            s.water_plant(1,150)
            if day<=25:
                self.assertEqual((p["stage"],p["flower_count"]),("flowering",1))
            if day==25:
                self.assertTrue(s.harvest_flowers(1,1)["ok"])
            if 25<day<45:
                self.assertEqual(p["flower_count"],0)
        self.assertGreater(p["flower_count"],0)
        self.assertEqual(p["held_hours"],600)

    def test_rush(self):
        self.cut()
        from flower_garden.fair import rush_orders
        for hour in range(120*30):
            self.now=datetime(2026,6,1,tzinfo=timezone.utc)+timedelta(hours=hour)
            if rush_orders(self.now) and rush_orders(self.now)[0]["hours"]==24:
                break
        else:
            self.skipTest("no collector window in this interval")
        o=rush_orders(self.now)[0]
        with db.connect() as c:
            c.execute("UPDATE plants SET species_id=?",(o["species_id"],))
            c.execute("UPDATE flowers SET species_id=?,score=90,harvested_at=?",(o["species_id"],self.now.isoformat()))
            c.execute("INSERT INTO cultivars VALUES(1,'测试','错色','单瓣','无香',0,NULL,NULL)")
        def deliver(ids):
            return self.tool("fulfill_rush_order",order_id=o["id"],flower_ids=ids)["ok"]
        self.assertFalse(deliver([1,2,3]))
        with db.connect() as c:
            c.execute("UPDATE cultivars SET color=?",(o["color"],))
        self.assertFalse(deliver([1,1,2]))
        self.now+=timedelta(hours=24)
        self.assertFalse(deliver([1,2,3]))
        self.now-=timedelta(hours=24)
        result=self.tool("fulfill_rush_order",order_id=o["id"],flower_ids=[1,2,3])
        self.assertTrue(result["ok"])
        self.assertEqual(result["receipt"]["flowers_delta"],-3)
        self.assertEqual(result["receipt"]["coins_delta"],result["reward"])
        self.assertFalse(deliver([1,2,3]))
        self.assertFalse(self.tool("get_season_board")["flowers"])

    def test_show_and_storage(self):
        while not any(e["theme"]=="solo" for e in shows(self.now)):
            self.now+=timedelta(days=1)
        self.cut()
        first=self.tool("get_season_board")["flowers"][0]
        self.now+=timedelta(days=1)
        self.assertAlmostEqual(self.tool("get_season_board")["flowers"][0]["score"],first["score"]-3)
        event_id=next(e["id"] for e in shows(self.now) if e["theme"]=="solo")
        def enter(i):
            return self.tool("enter_weekly_show",event_id=event_id,flower_ids=[i])["ok"]
        result=self.tool("enter_weekly_show",event_id=event_id,flower_ids=[1])
        self.assertTrue(result["ok"])
        self.assertEqual(result["receipt"]["coins_delta"],result["prize"]-result["fee"])
        self.assertEqual(result["receipt"]["flowers_delta"],0)
        self.assertFalse(enter(2))
        self.now+=timedelta(days=7)
        self.assertFalse(enter(1))
        self.now+=timedelta(days=30)
        self.assertFalse(s.make_bouquet([1],"single_statement")["ok"])
        self.assertEqual(len(self.tool("clear_wilted_flowers")["cleared"]),3)

    def test_regular_order_and_classic_show_receipts(self):
        self.cut()
        with db.connect() as c:
            c.execute("UPDATE flowers SET score=90")
        board=self.tool("get_season_board")
        order=board["orders"][0]
        receipt=self.tool("deliver_order",order_id=order["id"],flower_id=1)["receipt"]
        self.assertEqual(receipt["flower_ids"],[1])
        self.assertEqual(receipt["flowers_delta"],-1)
        self.assertEqual(receipt["bonus"],order["bonus"])
        classic=s.enter_flower_exhibition(2)
        self.assertEqual(classic["receipt"]["coins_delta"],-board["classic_show"]["fee"])
        self.assertEqual(classic["receipt"]["flowers_delta"],0)

    def test_final_bloom_notice_remains_after_harvest_and_stage_change(self):
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='flowering',flower_count=2,age_hours=240,bloom_started_at=?",
                      (self.now.isoformat(),))
        self.assertNotIn("final_bloom_note",s.harvest_flowers(1,1))
        result=s.harvest_flowers(1,1)
        self.assertIn("不会再开花",result["final_bloom_note"])
        def status():
            return next(item for item in s.inspect_plant(1)["warnings"] if item["id"]=="final_bloom")
        self.assertEqual(status()["phase"],"finished")
        with db.connect() as c:
            c.execute("UPDATE plants SET final_bloom_harvested=0")
        self.assertEqual(status()["message"],result["final_bloom_note"])
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='senescence',final_bloom_harvested=1")
        self.assertEqual(status()["message"],result["final_bloom_note"])

    def test_perennial_lifespans_and_rush_frequency(self):
        from flower_garden.lifecycle import LIFESPANS, phase_for_age
        from flower_garden.fair import rush_orders
        for species, days in LIFESPANS.items():
            self.assertNotEqual(phase_for_age(species,days-.01),"dead")
            self.assertEqual(phase_for_age(species,days),"dead")
        windows=set()
        for day in range(150):
            for order in rush_orders(self.now+timedelta(hours=day*24)):
                windows.add(order["id"])
        self.assertLessEqual(len(windows),31)
        self.assertGreater(len(windows),10)
