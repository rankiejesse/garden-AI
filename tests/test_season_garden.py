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
        self.enterContext(patch("flower_garden.storage.randint",return_value=2))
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
        self.assertFalse(self.tool("cross_flowers",first_id=1,second_id=5,pot_id=1,name="雪柒")["ok"])
        legacy=s.plant_seed("marigold",1)["plant_id"]
        with db.connect() as c:
            c.execute("INSERT INTO cultivars VALUES(?, '雪柒', '黄色', '单瓣', '淡香', 2, 1, 2)",(legacy,))
            c.execute("UPDATE plants SET stage='flowering',flower_count=1 WHERE id=?",(legacy,))
        db.init_db()
        board=self.tool("get_season_board")
        self.assertEqual(len(board["cultivars"]),2)
        self.assertTrue(next(c for c in board["cultivars"] if c["name"]=="雪柒")["sterile"])
        from flower_garden.dashboard import render
        with db.connect() as c:
            c.execute("PRAGMA query_only=ON")
            self.assertIn("雪柒",render(c))
        order=board["orders"][1]["id"]
        self.assertTrue(self.tool("deliver_order",order_id=order,flower_id=4)["ok"])
        self.assertFalse(self.tool("deliver_order",order_id=order,flower_id=3)["ok"])
        self.assertFalse(s.make_bouquet([4],"single_statement")["ok"])
        b=s.make_bouquet([2],"single_statement")
        self.assertTrue(s.purchase_garden_extra("packaging","丝带",1)["ok"])
        self.assertFalse(s.purchase_garden_extra("packaging","丝带",1)["ok"])
        self.assertIsNone(s.sell_bouquet(1)["revenue"])
        self.now+=timedelta(days=5)
        sale=self.tool("get_warehouse")["sales"][0]
        self.assertEqual(sale["revenue"],round(b["actual_price"]*(b["score"]-6)/b["score"]*1.05,2))
        self.assertEqual(self.tool("get_warehouse")["sales"],[])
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
        self.assertLess(group["actual_price"],single["actual_price"]*3)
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
        from flower_garden.catalog import SPECIES
        from flower_garden.market import demand, quote
        rose=quote(SPECIES["mini_rose"]["base_flower_price"],0,demand("flower:mini_rose",1),2)
        daisy=quote(SPECIES["daisy"]["base_flower_price"],0,demand("flower:daisy",1))
        self.assertEqual(mixed["actual_price"],round((rose+daisy*.6)*1.25*1.03,2))
        b=s.make_bouquet([1,2,3],"rose_classic")
        self.assertEqual(b["balance"],before-4)
        self.assertTrue(s.sell_bouquet(b["bouquet_id"])["ok"])
        self.now+=timedelta(days=2)
        self.assertEqual(self.tool("get_warehouse")["sales"][0]["score"],round(mixed["score"]-6,2))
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
                        self.assertTrue(s.sell_bouquet(b["bouquet_id"])["ok"])
        with db.connect() as c:
            sold=c.execute("SELECT SUM(revenue) FROM consignments").fetchone()[0]
            net=c.execute("SELECT SUM(amount) FROM transactions").fetchone()[0]
            self.assertAlmostEqual(s.balance(c),200+net)
            self.assertGreater(sold,0)
            print("90d 4 pots",grouped,round(sold,2),round(net,2))
            return net
    def test_capacity_and_cottage(self):
        s.create_pot("pot_small")
        s.fill_pot(1,2)
        s.plant_seed("marigold",1)
        with db.connect() as c:
            c.execute("UPDATE plants SET stage='flowering',flower_count=23")
        self.assertTrue(s.harvest_flowers(1,20)["ok"])
        self.assertFalse(s.harvest_flowers(1,3)["ok"])
        self.assertEqual(self.tool("rent_warehouse",capacity=60)["cost"],20)
        self.assertTrue(s.harvest_flowers(1,3)["ok"])
        self.now+=timedelta(days=30)
        w=self.tool("get_warehouse")
        self.assertEqual((w["used"],w["capacity"],w["available"]),(23,20,0))
        self.assertFalse(self.tool("buy_cottage")["ok"])
        for i in [1,2]:
            self.assertTrue(s.preserve_flower(i,"小院")["ok"])
        k=self.tool("make_dried_bouquet",dried_ids=[1,2],name="春天")
        self.assertFalse(self.tool("make_dried_bouquet",dried_ids=[1,2],name="重用")["ok"])
        self.assertFalse(self.tool("display_keepsake",keepsake_id=k["keepsake_id"])["ok"])
        with db.connect() as c:
            c.execute("UPDATE account SET coins=3500")
        self.assertTrue(self.tool("buy_cottage")["ok"])
        self.assertFalse(self.tool("buy_cottage")["ok"])
        self.assertTrue(self.tool("display_keepsake",keepsake_id=k["keepsake_id"])["ok"])
        self.now+=timedelta(days=3650)
        db.init_db()
        w=self.tool("get_warehouse")
        self.assertEqual(w["capacity"],80)
        self.assertTrue(self.tool("rent_warehouse",capacity=60)["ok"])
        self.assertEqual(self.tool("get_warehouse")["capacity"],120)
        self.assertEqual(w["gallery"][0]["stems"][0]["dedication"],"小院")
        self.assertEqual(w["balance"],500)

    def test_spoilage(self):
        with db.connect() as c:
            for score in [5,100]:
                c.execute("INSERT INTO bouquets(created_at,score,market_price,actual_price) VALUES(?,?,10,10)",
                          (self.now.isoformat(),score))
        self.assertTrue(s.sell_bouquet(1)["ok"])
        self.now+=timedelta(hours=23)
        self.assertEqual(self.tool("get_warehouse")["bouquets"][1]["score"],100)
        self.now+=timedelta(hours=25)
        w=self.tool("get_warehouse")
        self.assertEqual((w["balance"],w["used"],w["bouquets"][0]["score"]),(200,1,94))
        self.now+=timedelta(days=33)
        self.assertEqual(self.tool("get_warehouse")["used"],0)
        self.assertFalse(s.sell_bouquet(2)["ok"])

