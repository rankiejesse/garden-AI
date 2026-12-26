from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree

from flower_garden import db, server as s
from flower_garden.growth import illustration, snapshot


class Growth(TestCase):
    def test_views_and_svg(self):
        with TemporaryDirectory() as d, patch.object(db,"DB_PATH",Path(d)/"g.db"):
            db.init_db()
            s.create_pot("pot_small")
            s.fill_pot(1,2)
            s.plant_seed("marigold",1)
            with db.connect() as c:
                p=dict(c.execute("SELECT * FROM plants").fetchone())
                now=datetime.now(timezone.utc)
                self.assertTrue(snapshot(c,p,"金黄",now)["first_view"])
                p["leaf_count"]+=2
                self.assertIn("叶片 增加 2片",snapshot(c,p,"金黄",now)["changes"])
                for species in ("marigold","lavender","hydrangea","mini_rose"):
                    p.update(species_id=species,stage="flowering",flower_count=3)
                    ElementTree.fromstring(illustration(p,"金黄"))

    def test_organ_limits(self):
        from flower_garden.growth import organ_limits
        from flower_garden.catalog import SPECIES
        for species in SPECIES:
            branches, leaves, interval = organ_limits(species)
            self.assertGreater(branches, 0)
            self.assertGreater(leaves, branches)
            self.assertGreaterEqual(interval, 5)
