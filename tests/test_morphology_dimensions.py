from flower_garden.catalog import SPECIES
from flower_garden.engine import MATURE_SIZE, advance_dimensions


def test_all_species_develop_dimensions_before_budding():
    assert set(MATURE_SIZE) == set(SPECIES)
    for species_id, sp in SPECIES.items():
        h = c = 0
        for hour in range(1, int(sp["days_to_maturity"] * .75 * 24) + 1):
            h, c = advance_dimensions(species_id, hour / 24, h, c, .8, 90)
        assert h > MATURE_SIZE[species_id][0] * .3
        assert c > MATURE_SIZE[species_id][1] * .3


def test_legacy_zero_height_recovers_without_unbounded_growth():
    h = c = 0
    for hour in range(24 * 30):
        h, c = advance_dimensions("zinnia", 12 + hour / 24, h, c, .8, 90)
    assert 20 <= h <= 30
    assert 15 <= c <= 25
    assert advance_dimensions("zinnia", 30, h, c, 0, 90) == (h, c)
