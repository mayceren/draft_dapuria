"""Synthetic tests; do not use test manifest."""
from dapuria.cfac_v2 import Session,match
from dapuria.cfac_v3 import batch_value,choose_batch,evaluate
from dapuria.cfac_experiment import Scenario
from dapuria.selection import _title_words

class TinyIndex:
    rows=[
        {"id":"a","title":"Nasi goreng","ingredient_names":["nasi","garam","minyak goreng"]},
        {"id":"b","title":"Nasi kukus","ingredient_names":["nasi","wortel"]},
        {"id":"c","title":"Telur rebus","ingredient_names":["telur","air"]},
    ]
    names=tuple(frozenset(r["ingredient_names"]) for r in rows)
    title_words=tuple(_title_words(r) for r in rows)
    vocabulary=frozenset().union(*names)
    def covered(self,name):
        return frozenset(n for n in self.vocabulary if match(name,n))
    def session(self,initial,*,candidate_cap=8):
        return Session(self,initial,range(len(self.rows)),[.8,.7,.6],candidate_cap)

def test_batch_probability_includes_overlap():
    assert batch_value(("a","b"),[frozenset({"a"}),frozenset({"b"})],.5)==.75
    assert batch_value(("a","b"),[frozenset({"a","b"})],.5)==.25
    assert batch_value(("a",),[frozenset({"a","b"})],.5)==0

def test_equal_item_budget_and_truthful_answers():
    scenario=Scenario("fixture",("nasi",),("nasi","wortel"))
    for method in ("frequency_single","frequency_batch","recipe_batch","voi_batch"):
        r=evaluate(TinyIndex(),scenario,method,item_budget=2)
        assert r["items_asked"]<=2
        assert r["turns"]<=r["items_asked"]
        assert all(q["available"]==(q["ingredient"] in scenario.actual) for b in r["trace"] for q in b)
        assert r["confirmed_success5"]<=r["actual_success5"]

def test_first_batch_is_independent_of_hidden_inventory():
    a=Scenario("a",("nasi",),("nasi","wortel"))
    b=Scenario("b",("nasi",),("nasi","garam"))
    for method in ("frequency_batch","recipe_batch","voi_batch"):
        ra=evaluate(TinyIndex(),a,method,item_budget=2)
        rb=evaluate(TinyIndex(),b,method,item_budget=2)
        assert [q["ingredient"] for q in ra["trace"][0]]==[q["ingredient"] for q in rb["trace"][0]]

def test_full_disclosure_recovers_new_main_ingredient():
    s=Scenario("fixture",("nasi",),("nasi","telur","air"))
    r=evaluate(TinyIndex(),s,"full_disclosure",item_budget=5)
    assert r["confirmed_success5"]==1
    assert r["disclosed_count"]==2
    assert r["items_asked"]==0 and r["turns"]==0


def test_optimized_targets_match_reference_and_avoid_hypothetical_scans():
    from dapuria.cfac_v3 import targets,canonical
    from dapuria.cfac import PantryState
    class CountingIndex(TinyIndex):
        def __init__(self):
            self.calls=[]
        def covered(self,name):
            self.calls.append(name)
            return super().covered(name)
    index=CountingIndex()
    session=index.session(["nasi"])
    states=[session.state(),session.state().resolve("garam",True),
            session.state().resolve("garam",False)]
    for state in states:
        covered=frozenset().union(*(index.covered(a) for a in state.available))
        reference={}
        for m,score,rid,i,absent,valid in session.rank(state.available):
            if not m or not index.names[i]&covered:
                continue
            q=frozenset(canonical(n) for n in absent)
            if not q or not q<=state.unknown:
                continue
            known=sum(bool(index.names[i]&index.covered(a)) for a in state.available)
            positive=sum(bool(index.names[i]&index.covered(a)) for a in q)
            if known+positive<min(2,len(state.available)+len(q)):
                continue
            key=(len(q),score,rid)
            if q not in reference or key<reference[q]:
                reference[q]=key
        index.calls.clear()
        assert targets(session,state)==sorted(reference,key=lambda q:reference[q])
        assert set(index.calls)<=state.available

def test_batch_value_matches_reference_on_overlapping_sets():
    from itertools import combinations,product
    names=("a","b","c","d")
    targets=[frozenset(q) for size in (1,2,3) for q in combinations(names,size)]
    for prior in (.1,.5,.9):
        for size in range(1,5):
            for batch in combinations(names,size):
                for subset in (targets,targets[4:],targets[-1:],[]):
                    expected=0.0
                    for bits in product((False,True),repeat=len(batch)):
                        yes={n for n,b in zip(batch,bits) if b}
                        if any(q<=yes for q in subset):
                            k=sum(bits)
                            expected+=prior**k*(1-prior)**(len(batch)-k)
                    assert abs(batch_value(batch,subset,prior)-expected)<1e-12
