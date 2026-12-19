import random

from app.transforms import apply_recipe, flip_descending_runs
from app.vitals import compute_vitals, count_inversions, diagnose


def brute_inversions(a):
    return sum(1 for i in range(len(a)) for j in range(i + 1, len(a)) if a[i] > a[j])


def test_inversions_match_brute_force():
    rng = random.Random(1)
    for _ in range(50):
        a = [rng.randrange(20) for _ in range(rng.randrange(0, 600))]
        assert count_inversions(a) == brute_inversions(a)


def primary(a):
    return diagnose(compute_vitals(a))[0]["code"]


def test_diagnoses():
    assert primary([]) == "healthy"
    assert primary([5]) == "healthy"
    assert primary(list(range(100))) == "healthy"
    assert primary([3] * 50) == "healthy"
    assert primary(list(range(100, 0, -1))) == "inverted"
    outlier = list(range(200))
    outlier[10] = 999
    assert primary(outlier) == "outliers"
    assert primary(list(range(100)) + list(range(100, 0, -1))) == "fractured"
    assert primary([0, 1] * 100) == "low_entropy"
    assert primary(random.Random(2).sample(range(10_000), 500)) == "chaotic"


def test_health_scale():
    assert compute_vitals(list(range(50)))["health"] == 100
    assert compute_vitals(list(range(50, 0, -1)))["health"] == 0
    assert 40 < compute_vitals(random.Random(3).sample(range(1000), 400))["health"] < 60


def test_repair_makes_reversed_blocks_healthier():
    blocks = [x for start in range(0, 100, 10) for x in range(start + 9, start - 1, -1)]
    assert compute_vitals(flip_descending_runs(blocks))["inversions"] == 0


def test_recipes_are_reproducible():
    base = list(range(100))
    steps = [{"op": "shuffle", "seed": 4}, {"op": "swap_pairs", "count": 3, "seed": 1}]
    assert apply_recipe(base, steps) == apply_recipe(base, steps)
    assert sorted(apply_recipe(base, steps)) == base
