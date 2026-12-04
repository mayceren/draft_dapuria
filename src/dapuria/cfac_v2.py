"""CFAC v2 development prototype: corpus-wide anchor retrieval and bounded VOI.

Semantic scores are fixed to the initial inventory, while coverage and
feasibility are recomputed at each hypothetical pantry state. No oracle
inventory or source-recipe ID is passed into the policy.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from time import perf_counter
import numpy as np

from .cfac import PantryState, choose_action
from .cfac_experiment import feasible, missing
from .main_ingredients import is_main_ingredient
from .preprocessing import ingredient_matches, parse_user_ingredients
from .recipe_data import normalize_recipe
from .reranking import minmax_normalize, weighted_linear_score, harmonic_efficiency
from .retrieval import add_query_prefix
from .selection import _same_dish, _title_words

def canonical(name):
    return "gula" if name == "gula pasir" else name

@lru_cache(maxsize=1000000)
def match(a, b):
    return ingredient_matches(a, b)

@lru_cache(maxsize=20000)
def askable(name):
    return name not in {"bawang", "kecap"} and parse_user_ingredients(name) == [name]

class CorpusIndex:
    """Read-only copy of indexed metadata and embeddings."""
    def __init__(self, service):
        docs = service.retriever._get_all_documents()
        self.rows = [normalize_recipe({"id":str(i), **meta}) for i,meta,_,_ in docs]
        self.embeddings = np.asarray([embedding for _,_,_,embedding in docs], dtype=np.float32)
        self.model = service.retriever.model
        self.names = tuple(frozenset(r["ingredient_names"]) for r in self.rows)
        self.title_words = tuple(_title_words(r) for r in self.rows)
        self.vocabulary = frozenset().union(*self.names)
        if len(self.rows)!=5000 or len({r["id"] for r in self.rows})!=5000:
            raise ValueError("Expected original 5000 indexed recipes")

    @lru_cache(maxsize=4096)
    def covered(self, name):
        return frozenset(r for r in self.vocabulary if match(name,r))

    def session(self, initial, *, candidate_cap=8):
        initial = tuple(dict.fromkeys(initial))
        main = [a for a in initial if is_main_ingredient(a)]
        if not main:
            raise ValueError("Initial pantry must include a recognized main ingredient")
        anchors = frozenset().union(*(self.covered(a) for a in main))
        indices = [i for i,required in enumerate(self.names) if required & anchors]
        query = self.model.encode([add_query_prefix(", ".join(initial))],
                                  normalize_embeddings=True,convert_to_numpy=True)[0]
        semantic = minmax_normalize(self.embeddings @ np.asarray(query,dtype=np.float32))
        return Session(self, initial, indices, semantic, candidate_cap)

class Session:
    def __init__(self,index,initial,indices,semantic,candidate_cap):
        self.index=index
        self.initial=frozenset(initial)
        self.indices=tuple(indices)
        self.semantic=semantic
        self.candidate_cap=candidate_cap
        self.unknown=frozenset(canonical(n) for i in self.indices
                               for n in index.names[i] if askable(canonical(n)))-self.initial
        self._rank_cache={}
        self._question_cache={}
        self._question_counts={}
        self.state_evaluations=0

    def state(self):
        return PantryState(self.initial,frozenset(),self.unknown)

    def rank(self, available):
        """All anchored recipes, sorted by missing count, then WLC and ID."""
        if available in self._rank_cache:
            return self._rank_cache[available]
        self.state_evaluations+=1
        index=self.index
        coverage={a:index.covered(a) for a in sorted(available)}
        covered=frozenset().union(*coverage.values())
        output=[]
        threshold=min(2,len(available))
        for i in self.indices:
            required=index.names[i]
            absent=required-covered
            matched=sum(bool(required & c) for c in coverage.values())
            # Initial main-ingredient anchor remains present in every state.
            valid=matched>=threshold
            cr=1-len(absent)/len(required)
            cu=matched/len(available)
            score=weighted_linear_score(float(self.semantic[i]),harmonic_efficiency(cr,cu),.9,.1)
            output.append((len(absent),-score,index.rows[i]["id"],i,absent,valid))
        output.sort(key=lambda row:row[:3])
        self._rank_cache[available]=output
        return output

    def select(self,state,*,adaptive=False):
        selected=[]
        for m,_,_,i,_,valid in self.rank(state.available):
            if not valid:
                continue
            if adaptive and m:
                break
            words=self.index.title_words[i]
            if any(_same_dish(words,self.index.title_words[j]) for j in selected):
                continue
            selected.append(i)
            if len(selected)==5:
                break
        return [self.index.rows[i] for i in selected]

    def utility(self,state,mode):
        ranked=self.rank(state.available)
        best=next((m for m,_,_,_,_,valid in ranked if valid),None)
        if best is None:
            return 0.0
        if mode=="binary":
            return float(best==0)
        if mode=="reciprocal":
            return 1/(1+best)
        raise ValueError("Unknown utility")

    def questions(self,state):
        """Prune to eight promising exact-name questions, without oracle data.

        Missing requirements on a recipe with a known negative exact-name
        answer are not treated as repairable by asking that same name again.
        This is a heuristic; another name could still satisfy a requirement
        under the existing fuzzy matcher.
        """
        if state in self._question_cache:
            return self._question_cache[state]
        counts=Counter()
        nearest={}
        for m,_,_,_,absent,_valid in self.rank(state.available):
            if not m:
                continue
            names={canonical(n) for n in absent}
            if names & state.unavailable:
                continue
            candidates=names & state.unknown
            if candidates != names:
                continue
            for n in candidates:
                counts[n]+=1
                nearest[n]=min(nearest.get(n,m),m)
        result=tuple(sorted(counts,key=lambda n:(nearest[n],-counts[n],n))[:self.candidate_cap])
        self._question_cache[state]=result
        self._question_counts[state]=counts
        return result

def evaluate(index, scenario, method, *, budget, candidate_cap=8, cost=.05, prior=.5):
    """Same session and output rules for every v2 policy; actual only for replies and scoring."""
    start=perf_counter()
    session=index.session(scenario.initial,candidate_cap=candidate_cap)
    state=session.state()
    trace=[]
    if method not in {"none","frequency","frequency_stop","cfac1_binary","cfac2_binary","cfac2_reciprocal"}:
        raise ValueError("Unknown method")
    if method!="none":
        for t in range(budget):
            if method=="frequency_stop" and session.utility(state,"binary")==1:
                break
            questions=session.questions(state)
            if not questions:
                break
            if method.startswith("frequency"):
                # Same pruned candidate set as CFAC; choose highest frequency.
                counts=session._question_counts[state]
                action=min(questions,key=lambda n:(-counts[n],n))
            else:
                mode="reciprocal" if method.endswith("reciprocal") else "binary"
                d=choose_action(state,lambda s:session.utility(s,mode),session.questions,
                                horizon=1 if method.startswith("cfac1") else 2,
                                remaining_turns=budget-t,question_cost=cost,
                                probability=lambda _s,_i:prior)
                action=d.ingredient
            if action is None:
                break
            answer=action in scenario.actual
            trace.append({"ingredient":action,"available":answer})
            state=state.resolve(action,answer)
    fixed=session.select(state)
    adaptive=session.select(state,adaptive=True)
    flags=[feasible(r,scenario.actual) for r in fixed]
    confirmed=[feasible(r,state.available) for r in fixed]
    adaptive_flags=[feasible(r,scenario.actual) for r in adaptive]
    if not all(adaptive_flags) or not state.available <= frozenset(scenario.actual):
        raise AssertionError("Confirmed pantry must be a subset of actual pantry")
    return {"scenario_id":scenario.scenario_id,"method":method,"budget":budget,
            "actual_success5":int(any(flags)),"confirmed_success5":int(any(confirmed)),
            "actual_precision5":sum(flags)/5,
            "min_missing":min((len(missing(r["ingredient_names"],scenario.actual)) for r in fixed),default=None),
            "turns":len(trace),"returned_count":len(fixed),"no_result":int(not fixed),
            "adaptive_coverage":int(bool(adaptive)),
            "adaptive_returned":len(adaptive),"adaptive_correct":sum(adaptive_flags),
            "adaptive_precision_conditional":sum(adaptive_flags)/len(adaptive) if adaptive else None,
            "state_evaluations":session.state_evaluations,"seconds":perf_counter()-start,
            "recipe_ids":[r["id"] for r in fixed],"adaptive_ids":[r["id"] for r in adaptive],
            "trace":trace}
