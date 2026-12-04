"""Synthetic integration checks; no claims about the real corpus."""
from dapuria.cfac_experiment import Scenario, evaluate, METHODS
from dapuria.preprocessing import ingredient_matches

class MockService:
    recipes = [
        {"id":"a","ingredient_names":["nasi","garam","kecap manis"]},
        {"id":"b","ingredient_names":["nasi","garam","wortel"]},
        {"id":"c","ingredient_names":["nasi","minyak goreng"]},
    ]
    def handle_user_input(self, query, top_n=5):
        available = query.split(", ")
        rows = []
        for row in self.recipes:
            missing = [r for r in row["ingredient_names"]
                       if not any(ingredient_matches(a,r) for a in available)]
            rows.append({**row,"missing_items":missing})
        return {"status":"ok","results":rows[:top_n]}

def test_all_methods_return_valid_metrics():
    s = Scenario("synthetic", ("nasi",), ("nasi","minyak goreng"))
    for method in METHODS:
        result = evaluate(MockService(),s,method,budget=2)
        assert 0 <= result["turns"] <= 2
        assert result["actual_success5"] == 1
        assert result["confirmed_success5"] <= result["actual_success5"]
        names = [item["ingredient"] for item in result["trace"]]
        assert len(names) == len(set(names))
        assert result["backend_calls"] >= 1

def test_frequency_and_cfac_choose_differently():
    s = Scenario("synthetic", ("nasi",), ("nasi","minyak goreng"))
    original = evaluate(MockService(),s,"original")
    cfac = evaluate(MockService(),s,"cfac2")
    assert original["trace"] == [{"ingredient":"garam","available":False}]
    assert cfac["trace"] == [{"ingredient":"minyak goreng","available":True}]
    assert original["confirmed_success5"] == 0
    assert cfac["confirmed_success5"] == 1
    assert original["actual_success5"] == cfac["actual_success5"] == 1

def test_no_questions_without_budget():
    s = Scenario("synthetic", ("nasi",), ("nasi","minyak goreng"))
    for method in METHODS:
        assert evaluate(MockService(),s,method,budget=0)["turns"] == 0

def test_graded_utility_rewards_partial_progress_without_actual_pantry():
    from dapuria.cfac import PantryState
    from dapuria.cfac_experiment import Backend
    class TwoMissing(MockService):
        recipes = [{"id":"x","ingredient_names":["nasi","garam","minyak goreng"]}]
    state = PantryState({"nasi"},set(),{"garam","minyak goreng"})
    binary = Backend(TwoMissing(),("nasi",),"binary")
    graded = Backend(TwoMissing(),("nasi",),"reciprocal")
    assert binary.utility(state) == binary.utility(state.resolve("garam",True)) == 0
    assert graded.utility(state) == 1/3
    assert graded.utility(state.resolve("garam",True)) == 1/2
    assert graded.utility(state.resolve("garam",False)) == 1/3
    s = Scenario("graded",("nasi",),("nasi","garam"))
    assert evaluate(TwoMissing(),s,"cfac1",utility_mode="binary")["turns"] == 0
    assert evaluate(TwoMissing(),s,"cfac1",utility_mode="reciprocal")["turns"] > 0
