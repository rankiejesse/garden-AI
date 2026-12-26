import asyncio
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

from flower_garden import db, server as s, engine


class Garden(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(tmp)/"test.db"))
        self.now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        for mod in [s, engine]:
            self.enterContext(patch.object(mod, "now_utc", lambda:self.now))
        db.init_db()

    def tool(self, tool_name, **args):
        return asyncio.run(s.mcp._tool_manager.call_tool(tool_name, args))

    def pot(self):
        self.assertTrue(s.buy_item("pot_large")["ok"])
        self.assertTrue(s.buy_item("soil_basic", 11)["ok"])
        s.create_pot("pot_large")
        self.assertTrue(s.fill_pot(1,15)["ok"])

    def test_upgrade(self):
        s.create_pot("pot_small")
        with db.connect() as c:
            c.execute("DROP TABLE cultivars")
            c.execute("DROP TABLE fulfilled_orders")
        db.init_db()
        db.init_db()
        self.assertEqual(len(s.get_garden_status()["pots"]),1)
        self.assertEqual(self.tool("get_season_board")["cultivars"],[])

    def test_canopy_and_soil(self):
        self.pot()
        for i in range(2):
            self.assertTrue(s.plant_seed("marigold",1)["ok"])
        with db.connect() as c:
            c.execute("UPDATE plants SET canopy_cm=40,height_cm=id*20")
            cover=engine.shared_pot_canopy_status(c,1)
            self.assertTrue(cover["overcrowded"])
            self.assertLess(cover["plants"][0]["light_factor"], cover["plants"][1]["light_factor"])
            n=c.execute("SELECT nitrogen FROM soil_batches").fetchone()[0]
            for p in c.execute("SELECT * FROM plants").fetchall():
                engine.simulate_plant(c,p,self.now+timedelta(days=1))
                after=c.execute("SELECT nitrogen FROM soil_batches").fetchone()[0]
                self.assertLess(after,n)
                n=after
        self.assertFalse(s.purchase_soil_sanitation(1)["ok"])

    def test_seasons(self):
        self.pot()
        s.buy_item("seed_calendula")
        self.assertTrue(self.tool("plant_seasonal",pot_id=1)["ok"])
        self.assertTrue(s.buy_item("seed_calendula")["ok"])
        self.assertTrue(s.plant_seed("calendula",1)["ok"])
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='flowering',flower_count=4")
        for i in [1,2]:
            self.assertTrue(s.harvest_flowers(i,4)["ok"])
        self.assertFalse(self.tool("cross_flowers",first_id=1,second_id=2,pot_id=1,name="花")["ok"])
        self.assertTrue(self.tool("cross_flowers",first_id=1,second_id=5,pot_id=1,name="雪柒")["ok"])
        db.init_db()
        board=self.tool("get_season_board")
        self.assertEqual(len(board["cultivars"]),2)
        from flower_garden.dashboard import render
        with db.connect() as c:
            c.execute("PRAGMA query_only=ON")
            self.assertIn("雪柒",render(c))
        order=board["orders"][1]["id"]
        self.assertTrue(self.tool("deliver_order",order_id=order,flower_id=4)["ok"])
        self.assertFalse(self.tool("deliver_order",order_id=order,flower_id=3)["ok"])
        self.assertFalse(s.make_bouquet([1],"single_statement")["ok"])
        b=s.make_bouquet([2],"single_statement")
        self.assertTrue(s.purchase_garden_extra("packaging","丝带",1)["ok"])
        self.assertFalse(s.purchase_garden_extra("packaging","丝带",1)["ok"])
        self.assertEqual(s.sell_bouquet(1)["revenue"],round(b["actual_price"]*1.05,2))
        self.assertFalse(s.sell_bouquet(1)["ok"])

    def test_pricing(self):
        s.create_pot("pot_small")
        s.fill_pot(1,2)
        s.plant_seed("marigold",1)
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='flowering', flower_count=6")
            c.execute("INSERT INTO cultivars VALUES(1,'桃','淡粉','单瓣','淡香',5,NULL,NULL)")
        s.harvest_flowers(1,6)
        with db.connect() as c:
            c.execute("UPDATE flowers SET species_id='mini_rose',score=100")
            before=s.balance(c)
        single=s.quote_bouquet([1],"single_statement")
        group=s.quote_bouquet([1,2,3],"single_statement")
        self.assertAlmostEqual(single["actual_price"]*3,group["actual_price"])
        self.assertTrue(s.quote_bouquet([1,2,3],"rose_classic")["ok"])
        self.assertTrue(s.quote_bouquet([1,2,3],"pink_cloud")["ok"])
        with db.connect() as c:
            c.execute("UPDATE cultivars SET color='乳白'")
            self.assertEqual(s.balance(c),before)
        self.assertFalse(s.make_bouquet([1,2,3],"pink_cloud")["ok"])
        with db.connect() as c:
            c.execute("UPDATE flowers SET species_id='daisy',score=60 WHERE id=3")
        mixed=s.quote_bouquet([1,2,3],"rose_classic")
        self.assertEqual(mixed["diversity_bonus"],.03)
        self.assertEqual(mixed["actual_price"],round((2*24.5+9.75*.6)*1.25*1.03,2))
        b=s.make_bouquet([1,2,3],"rose_classic")
        self.assertEqual(b["balance"],before-4)
        self.assertEqual(s.sell_bouquet(b["bouquet_id"])["revenue"],mixed["actual_price"])
        with db.connect() as c:
            c.execute("UPDATE account SET coins=0")
        self.assertFalse(s.make_bouquet([4,5,6],"rose_classic")["ok"])
        self.assertTrue(s.quote_bouquet([4,5,6],"rose_classic")["ok"])

    def test_90_days(self):
        self.assertGreater(self.simulate_sales(True),self.simulate_sales(False))

    def simulate_sales(self, grouped):
        self.enterContext(patch.object(db, "DB_PATH", db.DB_PATH.with_name(str(grouped)+".db")))
        db.init_db()
        self.now=datetime(2026,6,1,tzinfo=timezone.utc)
        for i in range(4):
            if i:
                s.buy_item("pot_small")
            if i>=2:
                s.buy_item("soil_basic",2)
            self.assertTrue(s.create_pot("pot_small",40*i,0)["ok"])
            s.fill_pot(i+1,2)
        sold=0
        for day in range(90):
            if day in (0,30,60):
                for i in range(4):
                    if day:
                        self.assertTrue(s.uproot_plant(i+4*(day//30-1)+1)["ok"])
                    if day or i>=2:
                        self.assertTrue(s.buy_item("seed_marigold")["ok"])
                    self.assertTrue(s.plant_seed("marigold",i+1)["ok"])
            self.now+=timedelta(days=1)
            for p in s.get_garden_status()["plants"]:
                if not p["alive"]:
                    continue
                s.water_plant(p["id"],150)
                if p["stage"]=="flowering" and p["flower_count"]:
                    ids=s.harvest_flowers(p["id"],p["flower_count"])["flower_ids"]
                    for batch in ([ids] if grouped else [[fid] for fid in ids]):
                        b=s.make_bouquet(batch,"single_statement")
                        self.assertTrue(b["ok"],b)
                        sold+=s.sell_bouquet(b["bouquet_id"])["revenue"]
        with db.connect() as c:
            net=c.execute("SELECT SUM(amount) FROM transactions").fetchone()[0]
            self.assertAlmostEqual(s.balance(c),200+net)
            self.assertGreater(sold,0)
            print("90d 4 pots",grouped,round(sold,2),round(net,2))
            return net
