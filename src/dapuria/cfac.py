"""Research-only finite-horizon clarification policy, independent of retrieval."""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from typing import Callable, Iterable

@dataclass(frozen=True)
class PantryState:
    available: frozenset[str]
    unavailable: frozenset[str]
    unknown: frozenset[str]

    def __post_init__(self):
        for field in ("available", "unavailable", "unknown"):
            object.__setattr__(self, field, frozenset(getattr(self, field)))
        if self.available & self.unavailable or self.available & self.unknown or self.unavailable & self.unknown:
            raise ValueError("Pantry states must be disjoint")

    def resolve(self, ingredient: str, available: bool) -> PantryState:
        if ingredient not in self.unknown:
            raise ValueError("Only unknown ingredients can be resolved")
        return PantryState(self.available | ({ingredient} if available else set()),
                           self.unavailable | (set() if available else {ingredient}),
                           self.unknown - {ingredient})

@dataclass(frozen=True)
class Decision:
    ingredient: str | None
    expected_utility: float
    stop_utility: float

Utility = Callable[[PantryState], float]
Questions = Callable[[PantryState], Iterable[str]]
Probability = Callable[[PantryState, str], float]

def choose_action(state: PantryState, terminal_utility: Utility, questions: Questions,
                  *, horizon: int, remaining_turns: int, question_cost: float,
                  probability: Probability | None = None) -> Decision:
    """STOP is available at every node. Ties prefer STOP, then lexical order.
    Callbacks must be deterministic; p=0.5 is an illustrative default prior.
    """
    if not isinstance(horizon, int) or not isinstance(remaining_turns, int):
        raise ValueError("Horizon and remaining turns must be integers")
    if horizon < 0 or remaining_turns < 0:
        raise ValueError("Horizon and remaining turns must be non-negative")
    if not isfinite(question_cost) or question_cost < 0:
        raise ValueError("Question cost must be finite and non-negative")
    prior = probability if probability is not None else lambda _s, _i: 0.5

    @lru_cache(maxsize=None)
    def stop_value(s):
        value = float(terminal_utility(s))
        if not isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("Terminal utility must lie in [0, 1]")
        return value

    @lru_cache(maxsize=None)
    def solve(s, depth):
        stop = stop_value(s)
        best = Decision(None, stop, stop)
        if depth == 0:
            return best
        for ingredient in sorted(set(questions(s)) & s.unknown):
            p = float(prior(s, ingredient))
            if not isfinite(p) or not 0 <= p <= 1:
                raise ValueError("Availability probability must lie in [0, 1]")
            yes = solve(s.resolve(ingredient, True), depth - 1).expected_utility if p > 0 else 0
            no = solve(s.resolve(ingredient, False), depth - 1).expected_utility if p < 1 else 0
            score = p * yes + (1 - p) * no - question_cost
            if score > best.expected_utility + 1e-12:
                best = Decision(ingredient, score, stop)
        return best

    return solve(state, min(horizon, remaining_turns))

@dataclass(frozen=True)
class FixedRecipePool:
    """Controlled unit-test prototype: exact name matching, fixed recipes."""
    requirements: tuple[frozenset[str], ...]
    askable: frozenset[str]

    def __post_init__(self):
        object.__setattr__(self, "requirements", tuple(frozenset(r) for r in self.requirements))
        object.__setattr__(self, "askable", frozenset(self.askable))

    def utility(self, state):
        return float(any(r and r <= state.available for r in self.requirements))

    def questions(self, state):
        candidates = set()
        for required in self.requirements:
            if required and not required & state.unavailable:
                candidates.update(required & state.unknown & self.askable)
        return tuple(sorted(candidates))
