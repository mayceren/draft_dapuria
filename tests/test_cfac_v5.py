"""Synthetic tests for honest partial elicitation and total effort accounting."""
from dapuria.cfac import PantryState
from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v5 import METHODS,accept_open_reply,simulate_open_reply,evaluate
from test_cfac_v3 import TinyIndex

def test_recall_is_nested_capped_truthful_reproducible():
    initial={"nasi"}
    actual=initial|{"telur","garam","wortel","minyak goreng","air","gula"}
    for j in range(50):
        sid=f"fixture-{j}"
        low,mid,high=[simulate_open_reply(sid,actual,initial,r,4) for r in (25,50,75)]
        assert set(low)<=set(mid)<=set(high)<=actual-initial or (
            len(high)==4 and len(mid)<=4 and len(low)<=4)
        for r,reply in zip((25,50,75),(low,mid,high)):
            assert set(reply)<=actual-initial and len(reply)<=4
            assert reply==simulate_open_reply(sid,actual,initial,r,4)
        assert simulate_open_reply(sid,actual,initial,75,0)==()

def test_unmentioned_names_remain_unknown():
    s=PantryState({"nasi"},set(),{"telur","garam"})
    t=accept_open_reply(s,["telur","wortel"])
    assert t.available=={"nasi","telur","wortel"}
    assert t.unknown=={"garam"} and not t.unavailable

def test_budget_and_reply_are_shared_between_hybrids():
    s=Scenario("fixture",("nasi",),("nasi","wortel","garam","minyak goreng"))
    for rate in (25,50,75):
        group=[evaluate(TinyIndex(),s,f"{m}_{rate}",item_budget=4)
               for m in ("open_only","hybrid_frequency","hybrid_cfac")]
        assert all(r["open_reply"]==group[0]["open_reply"] for r in group)
        for r in group:
            qs=[q for b in r["trace"] for q in b]
            assert r["effort_units"]==r["open_prompts"]+len(r["open_reply"])+len(qs)<=4
            assert r["turns"]==r["open_prompts"]+len(r["trace"])
            assert not set(r["open_reply"])&{q["ingredient"] for q in qs}
            assert all(q["available"]==(q["ingredient"] in s.actual) for q in qs)
            assert r["confirmed_success5"]<=r["actual_success5"]

def test_zero_budget_no_elicitation():
    s=Scenario("fixture",("nasi",),("nasi","wortel"))
    r=evaluate(TinyIndex(),s,"hybrid_cfac_75",item_budget=0)
    assert r["effort_units"]==0 and not r["open_reply"] and not r["trace"]
