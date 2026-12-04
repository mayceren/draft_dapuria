"""V4 synthetic tests: multi-recipe gain, context priors, no hidden-state selection."""
import pytest
from dapuria.cfac import PantryState
from dapuria.cfac_v4 import Cooccurrence,expected_gain,choose_multi,evaluate
from dapuria.cfac_experiment import Scenario
from test_cfac_v3 import TinyIndex

def test_capped_expected_gain():
    groups={frozenset({"a"}):[1,2],frozenset({"b"}):[3,4],frozenset({"a","b"}):[5]}
    assert expected_gain(("a","b"),groups,{"a":.5,"b":.5},5)==pytest.approx(2.25)
    assert expected_gain(("a","b"),groups,{"a":.5,"b":.5},1)==pytest.approx(.75)
    assert expected_gain(("a",),groups,{"a":.8},5)==pytest.approx(1.6)

def test_context_prior_uses_only_confirmed_context():
    names=[{"nasi","telur"}]*30+[{"ayam","garam"}]*30
    co=Cooccurrence(names)
    a=PantryState({"nasi"},set(),{"telur","garam"})
    b=PantryState({"ayam"},set(),{"telur","garam"})
    pa=co.probabilities(a,["telur","garam"])
    pb=co.probabilities(b,["telur","garam"])
    assert pa["telur"]>pa["garam"]
    assert pb["garam"]>pb["telur"]
    assert all(.05<=p<=.95 for p in list(pa.values())+list(pb.values()))

def test_multi_policies_preserve_budget_and_truth():
    a=Scenario("a",("nasi",),("nasi","wortel"))
    b=Scenario("b",("nasi",),("nasi","garam","minyak goreng"))
    for method in ("frequency_multi","prior_multi","cfac_multi_uniform","cfac_multi_context"):
        ra=evaluate(TinyIndex(),a,method,item_budget=3)
        rb=evaluate(TinyIndex(),b,method,item_budget=3)
        assert [q["ingredient"] for q in ra["trace"][0]]==[q["ingredient"] for q in rb["trace"][0]]
        for r,s in ((ra,a),(rb,b)):
            qs=[q for batch in r["trace"] for q in batch]
            assert len(qs)==len({q["ingredient"] for q in qs})<=3
            assert all(q["available"]==(q["ingredient"] in s.actual) for q in qs)
            assert r["confirmed_success5"]<=r["actual_success5"]
