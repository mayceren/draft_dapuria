"""Research-only adapter and policy evaluation with unchanged Dapuria backend."""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from random import Random
from time import perf_counter
from .cfac import PantryState, choose_action
from .preprocessing import ingredient_matches
from .recipe_service import COMMON_STAPLES

METHODS = ("none", "original", "random", "frequency", "cfac1", "cfac2")

def missing(required, available):
    return [name for name in required
            if not any(ingredient_matches(item, name) for item in available)]

def feasible(row, available):
    return bool(row["ingredient_names"]) and not missing(row["ingredient_names"], available)

@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    initial: tuple[str, ...]
    actual: tuple[str, ...]

    def __post_init__(self):
        if not self.initial or not set(self.initial) <= set(self.actual):
            raise ValueError("Initial pantry must be a nonempty subset of actual pantry")

class Backend:
    """All methods share the same retrieval, WLC and final selection.
    Confirmed absence is not a dietary exclusion. Only confirmed positive
    ingredients are passed to the recommendation backend.
    """
    def __init__(self, service, initial, utility_mode="binary"):
        if utility_mode not in ("binary", "reciprocal"):
            raise ValueError("Unknown utility mode")
        self.utility_mode = utility_mode
        self.service = service
        self.initial = tuple(dict.fromkeys(initial))
        self.calls = 0
        self._cache = {}

    def recommend(self, available):
        if available in self._cache:
            return self._cache[available]
        self.calls += 1
        ordered = [x for x in self.initial if x in available]
        ordered += sorted(available - set(ordered))
        result = self.service.handle_user_input(", ".join(ordered), top_n=5)
        if result.get("status") == "error":
            raise RuntimeError("Backend error")
        self._cache[available] = result
        return result

    def utility(self, state):
        rows = self.recommend(state.available).get("results", [])
        if self.utility_mode == "binary":
            return float(any(feasible(r, state.available) for r in rows))
        # Reward reductions in the minimum number of unconfirmed requirements.
        # Actual pantry is never consulted here; only confirmed names count.
        return max((1.0 / (1 + len(missing(r["ingredient_names"], state.available)))
                    for r in rows if r["ingredient_names"]), default=0.0)

    def candidates(self, state):
        result = self.recommend(state.available)
        # Preserve original matching and frequency ordering.
        counts = Counter()
        for row in result.get("results", []):
            for name in row.get("missing_items", []):
                for staple in COMMON_STAPLES:
                    if staple in state.unknown and ingredient_matches(staple, name) and not any(
                        ingredient_matches(staple, item) for item in state.available
                    ):
                        counts[staple] += 1
        return tuple(name for name, _ in counts.most_common())

def evaluate(service, scenario, method, *, budget=2, cost=0.05, prior=0.5, seed=0, utility_mode="binary"):
    """Simulated truthful binary replies; no LLM or human participants.
    Original is the single-question policy, not a reproduction of all UI paths.
    Binary replies refer to exact normalized staple names in the manifest;
    backend matching may be broader. This keeps confirmed inventory a subset
    of actual inventory without assuming equivalence is transitive.
    """
    if method not in METHODS or budget < 0:
        raise ValueError("Invalid method or budget")
    start = perf_counter()
    backend = Backend(service, scenario.initial, utility_mode)
    actual = frozenset(scenario.actual)
    available = frozenset(scenario.initial)
    state = PantryState(available, frozenset(), frozenset(COMMON_STAPLES) - available)
    trace = []
    rng = Random(seed)
    limit = min(budget, 1) if method == "original" else budget
    if method != "none":
        for t in range(limit):
            candidates = backend.candidates(state)
            if not candidates:
                break
            if method in ("original", "frequency"):
                action = candidates[0]
            elif method == "random":
                action = rng.choice(candidates)
            else:
                action = choose_action(state, backend.utility, backend.candidates,
                    horizon=1 if method == "cfac1" else 2,
                    remaining_turns=limit-t, question_cost=cost,
                    probability=lambda _s, _i: prior).ingredient
            if action is None:
                break
            # Ground truth is accessed only after the question is chosen.
            answer = action in actual  # Exact identity oracle; no inferred ownership.
            trace.append({"ingredient": action, "available": answer})
            state = state.resolve(action, answer)
    rows = backend.recommend(state.available).get("results", [])
    actual_flags = [feasible(r, actual) for r in rows]
    confirmed_flags = [feasible(r, state.available) for r in rows]
    return {"scenario_id": scenario.scenario_id, "method": method, "budget": budget,
            "actual_success5": int(any(actual_flags)),
            "confirmed_success5": int(any(confirmed_flags)),
            "actual_precision5": sum(actual_flags)/5,
            "min_missing": min((len(missing(r["ingredient_names"], actual))
                                for r in rows if r["ingredient_names"]), default=None),
            "turns": len(trace), "backend_calls": backend.calls,
            "returned_count": len(rows), "no_result": int(not rows),
            "seconds": perf_counter()-start, "recipe_ids": [str(r["id"]) for r in rows],
            "trace": trace}
