from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from flower_garden import db, medicines, server


class Medicines(TestCase):
    def test_bottle_uses_and_expiry(self):
        with TemporaryDirectory() as d, patch.object(db,"DB_PATH",Path(d)/"test.db"):
            db.init_db()
            t=datetime(2026,1,1,tzinfo=timezone.utc)
            with patch.object(server,"now_utc",lambda:t):
                self.assertTrue(server.buy_item("insecticidal_soap",2)["ok"])
                with db.connect() as c:
                    first=medicines.consume(c,"insecticidal_soap",t)
                    second=medicines.consume(c,"insecticidal_soap",t+timedelta(days=1))
                    third=medicines.consume(c,"insecticidal_soap",t+timedelta(days=2))
                    self.assertEqual([first["uses_left"],second["uses_left"],third["uses_left"]],[2,1,0])
                    self.assertEqual(first["bottle_id"],third["bottle_id"])
                    opened=medicines.consume(c,"insecticidal_soap",t+timedelta(days=3))
                    self.assertEqual(opened["uses_left"],2)
                    self.assertIsNone(medicines.consume(c,"insecticidal_soap",t+timedelta(days=17)))
                    self.assertEqual(c.execute("SELECT quantity FROM inventory WHERE item_id='insecticidal_soap'").fetchone()[0],0)

    def test_sealed_expiry_and_fractional_purchase(self):
        with TemporaryDirectory() as d, patch.object(db,"DB_PATH",Path(d)/"test.db"):
            db.init_db()
            t=datetime(2026,1,1,tzinfo=timezone.utc)
            with patch.object(server,"now_utc",lambda:t):
                self.assertFalse(server.buy_item("miticide_soap",.5)["ok"])
                self.assertTrue(server.buy_item("miticide_soap",1)["ok"])
                with db.connect() as c:
                    self.assertIsNone(medicines.consume(c,"miticide_soap",t+timedelta(days=90)))
                    self.assertEqual(c.execute("SELECT quantity FROM inventory WHERE item_id='miticide_soap'").fetchone()[0],0)
