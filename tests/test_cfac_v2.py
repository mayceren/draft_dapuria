"""Synthetic tests of v2 retrieval, question selection and output accounting."""
from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v2 import Session, evaluate, match
from dapuria.selection import _title_words

class TinyIndex:
    rows=[
        {"id":"a","title":"Nasi goreng","ingredient_names":["nasi","garam"]},
        {"id":"b","title":"Nasi kukus","ingredient_names":["nasi","garam","minyak goreng"]},
        {"id":"c","title":"Nasi tumis","ingredient_names":["nasi","wortel"]},
    ]
    names=tuple(frozenset(row["ingredient_names"]) for row in rows)
    title_words=tuple(_title_words(row) for row in rows)
    vocabulary=frozenset().union(*names)

    def covered(self,name):
        return frozenset(n for n in self.vocabulary if match(name,n))

    def session(self,initial,*,candidate_cap=8):
        return Session(self,initial,range(len(self.rows)),[.8,.7,.6],candidate_cap)

def test_dynamic_question_does_not_require_staple_membership():
    session=TinyIndex().session(["nasi"])
    state=session.state()
    assert "wortel" in session.questions(state)
    assert "nasi" not in session.questions(state)
    assert "wortel" not in session.questions(state.resolve("wortel",False))

def test_feasible_first_and_adaptive_abstention():
    session=TinyIndex().session(["nasi"])
    state=session.state()
    assert session.select(state,adaptive=True)==[]
    state=state.resolve("garam",True)
    assert session.select(state)[0]["id"]=="a"
    assert [r["id"] for r in session.select(state,adaptive=True)]==["a"]

def test_evaluation_preserves_fixed_denominator_and_coverage():
    index=TinyIndex()
    scenario=Scenario("fixture",("nasi",),("nasi","garam"))
    baseline=evaluate(index,scenario,"none",budget=2)
    assert baseline["actual_success5"]==1
    assert baseline["actual_precision5"]==.2
    assert baseline["adaptive_coverage"]==0
    assert baseline["adaptive_precision_conditional"] is None
    proposed=evaluate(index,scenario,"frequency_stop",budget=2)
    assert proposed["turns"]==1
    assert proposed["adaptive_coverage"]==1
    assert proposed["adaptive_precision_conditional"]==1
    assert proposed["actual_precision5"]==.2

def test_policy_does_not_use_hidden_actual_for_first_action():
    index=TinyIndex()
    a=Scenario("yes",("nasi",),("nasi","garam"))
    b=Scenario("no",("nasi",),("nasi","wortel"))
    for method in ("frequency","cfac1_binary","cfac2_binary","cfac2_reciprocal"):
        first_a=evaluate(index,a,method,budget=2)["trace"][0]["ingredient"]
        first_b=evaluate(index,b,method,budget=2)["trace"][0]["ingredient"]
        assert first_a==first_b
