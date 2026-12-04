"""Synthetic fixtures; these tests are not empirical research results."""
import math
import pytest
from dapuria.cfac import FixedRecipePool, PantryState, choose_action

def state(a=(), n=(), u=()):
    return PantryState(frozenset(a), frozenset(n), frozenset(u))

def pool(*recipes):
    requirements = tuple(frozenset(r) for r in recipes)
    return FixedRecipePool(requirements, frozenset().union(*requirements))

def decide(s, r, depth=1, budget=2, cost=0.05, **kwargs):
    return choose_action(s, r.utility, r.questions, horizon=depth,
                         remaining_turns=budget, question_cost=cost, **kwargs)

def test_state_resolution():
    s = state(["rice"], [], ["oil"])
    assert s.resolve("oil", True).available == {"rice", "oil"}
    assert s.resolve("oil", False).unavailable == {"oil"}
    assert s.unknown == {"oil"}
    with pytest.raises(ValueError):
        s.resolve("rice", False)
    with pytest.raises(ValueError):
        state(["oil"], ["oil"])

def test_one_step():
    s = state(["rice"], [], ["salt", "oil", "soy", "carrot"])
    r = pool(["rice", "salt", "soy"], ["rice", "salt", "carrot"], ["rice", "oil"])
    d = decide(s, r)
    assert d.ingredient == "oil"
    assert d.expected_utility == pytest.approx(0.45)

def test_two_step():
    s = state(["rice"], [], ["oil", "salt"])
    r = pool(["rice", "oil", "salt"])
    assert decide(s, r, depth=1).ingredient is None
    d = decide(s, r, depth=2)
    assert d.ingredient == "oil"
    assert d.expected_utility == pytest.approx(0.175)
    assert decide(s, r, depth=2, budget=1).ingredient is None

def test_stop():
    s = state(["rice"], [], ["oil"])
    assert decide(s, pool(["rice"], ["rice", "oil"])).ingredient is None
    assert decide(s, pool(["rice", "oil"]), cost=0.5).ingredient is None
    assert decide(s, pool(["rice", "oil"]), budget=0).ingredient is None

def test_unavailable_and_empty():
    s = state(["rice"], ["soy"], ["oil"])
    assert decide(s, pool(["rice", "soy", "oil"])).ingredient is None
    assert decide(s, pool()).ingredient is None

def test_prior():
    s = state(["rice"], [], ["oil", "salt"])
    r = pool(["rice", "oil"], ["rice", "salt"])
    d = decide(s, r, probability=lambda _s, i: 0.8 if i == "salt" else 0.2)
    assert d.ingredient == "salt"
    assert d.expected_utility == pytest.approx(0.75)

def test_invalid_parameters():
    s = state(["rice"], [], ["oil"])
    r = pool(["rice", "oil"])
    for cost in (-0.1, math.inf, math.nan):
        with pytest.raises(ValueError):
            decide(s, r, cost=cost)
    with pytest.raises(ValueError):
        decide(s, r, probability=lambda _s, _i: 1.1)
