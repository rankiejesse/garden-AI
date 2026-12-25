from flower_garden.engine import harvest_score
from flower_garden.catalog import SPECIES

def test_score_is_bounded():
    score=harvest_score("marigold",100,damage=0,openness=100,form=100,color=100,size=100)
    assert 0 <= score <= 100

def test_species_score_weights_sum_to_one():
    for species in SPECIES.values():
        assert abs(sum(species["score_weights"].values())-1.0)<1e-9
