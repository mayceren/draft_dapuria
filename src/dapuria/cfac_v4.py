"""V4 multi-recipe batch clarification; research only.

Uses corpus-derived co-occurrence as an uncalibrated pantry prior.
Neither the source recipe ID nor unobserved inventory enters selection.
The bounded counterfactual objective is a proxy for distinct feasible
recommendations, not an exact full-corpus value of information.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from itertools import combinations, product
from math import prod
from time import perf_counter
from .cfac_v2 import canonical, match
from .cfac_v3 import full_session, fixed_select, choose_batch as v3_choose, evaluate as v3_evaluate
from .cfac_experiment import feasible, missing
from .selection import _same_dish

METHODS=("none","frequency_batch","voi_batch","frequency_multi","prior_multi","cfac_multi_uniform","cfac_multi_context","full_disclosure")

class Cooccurrence:
    """Exact canonical ingredient postings over recipes, not pantry labels."""
    def __init__(self,names):
        self.postings=defaultdict(set)
        self.n=len(names)
        for i,required in enumerate(names):
            for name in {canonical(x) for x in required}:
                self.postings[name].add(i)
    def probabilities(self,state,names):
        # Weight the intersection with each confirmed ingredient inversely
        # by its corpus frequency; a rare context is more informative.
        context=[self.postings[a] for a in sorted({canonical(a) for a in state.available})
                 if a in self.postings and self.postings[a]]
        # Use intersection of the most specific context ingredients first;
        # back off to individual conditional probabilities if too sparse.
        context.sort(key=len)
        joint=set(context[0]) if context else set()
        for c in context[1:]:
            proposed=joint & c
            if len(proposed)>=20:
                joint=proposed
        out={}
        for name in names:
            postings=self.postings.get(name,set())
            marginal=(len(postings)+1)/(self.n+2)
            conditional=(len(postings & joint)+10*marginal)/(len(joint)+10) if joint else marginal
            out[name]=min(.95,max(.05,conditional))
        return out

def shortlist(session,state,limit=128):
    """Nearest repairable requirements, retaining distinct recipe identities.

    Group equal missing sets but keep multiplicity of different titles.
    A bounded prefix keeps scoring tractable for 66k recipes.
    """
    ranked=session.rank(state.available)
    known=[r["id"] for r in session.select(state,adaptive=True)]
    # Only compare with currently confirmed top-five dishes, not fallback.
    id_to_index={r[2]:r[3] for r in ranked if r[0]==0 and r[5]}
    known_idx=[id_to_index[r] for r in known]
    covered=frozenset().union(*(session.index.covered(a) for a in state.available))
    groups=defaultdict(list)
    n=0
    for m,_,_,i,absent,_valid in ranked:
        if not m or not session.index.names[i]&covered:
            continue
        q=frozenset(canonical(x) for x in absent)
        if not q or not q<=state.unknown:
            continue
        if not any(match(canonical(x),x) for x in absent):
            continue
        title=session.index.title_words[i]
        if any(_same_dish(title,session.index.title_words[j]) for j in known_idx+groups[q]):
            continue
        groups[q].append(i)
        n+=1
        if n>=limit:
            break
    return len(known_idx),dict(groups)

def expected_gain(batch,groups,probabilities,remaining):
    """Enumerate all binary answers; cap additional recipe count at slots.

    Groups are distinct within each missing set, not across sets. This
    bounded surrogate can overcount cross-set title similarity; final
    output always uses the original diversity rule.
    """
    batch=tuple(batch)
    names=frozenset(batch)
    possible=[(q,len(ids)) for q,ids in groups.items() if q<=names]
    gain=0.
    for bits in product((False,True),repeat=len(batch)):
        yes=frozenset(x for x,b in zip(batch,bits) if b)
        p=prod(probabilities[x] if b else 1-probabilities[x] for x,b in zip(batch,bits))
        gain+=p*min(remaining,sum(n for q,n in possible if q<=yes))
    return gain

def choose_multi(session,state,method,width,cooccurrence,groups,remaining):
    if not groups or width<1 or remaining<1:
        return ()
    names=set().union(*groups)
    counts=Counter()
    for q,ids in groups.items():
        for x in q:
            counts[x]+=len(ids)
    if method=="frequency_multi":
        return tuple(sorted(names,key=lambda x:(-counts[x],x))[:width])
    p={x:.5 for x in names} if method=="cfac_multi_uniform" else cooccurrence.probabilities(state,names)
    if method=="prior_multi":
        return tuple(sorted(names,key=lambda x:(-p[x],-counts[x],x))[:width])
    if method not in ("cfac_multi_uniform","cfac_multi_context"):
        raise ValueError("Unknown multi-recipe method")
    # Benefit of a partial completion is secondary to exact one-batch gain.
    priority=Counter()
    for q,ids in groups.items():
        weight=min(remaining,len(ids))*prod(p[x] for x in q)
        for x in q:
            priority[x]+=weight/len(q)
    best_names=sorted(names,key=lambda x:(-priority[x],-p[x],x))[:16]
    candidates={tuple(sorted(best_names[:width]))}
    # Small combinations of the highest-priority ingredients, plus recipe
    # checklists and unions of nearby missing sets.
    for k in range(1,min(2,width)+1):
        candidates.update(tuple(sorted(b)) for b in combinations(best_names[:8],k))
    recipes=[tuple(sorted(q)) for q in list(groups)[:24] if len(q)<=width]
    candidates.update(recipes)
    for a,b in combinations(recipes[:12],2):
        u=tuple(sorted(set(a)|set(b)))
        if len(u)<=width:
            candidates.add(u)
    def score(b):
        gain=expected_gain(b,groups,p,remaining)
        # A small partial-progress bonus also allows questions whose
        # required conjunction cannot be completed in this batch.
        partial=sum(priority[x] for x in b)
        return (-(gain+.1*partial)/(1+.05*len(b)),len(b),b)
    return min(candidates,key=score)

def evaluate(index,scenario,method,*,item_budget,batch_width=4,prior=.5):
    if method in ("none","frequency_batch","voi_batch","full_disclosure"):
        return v3_evaluate(index,scenario,method,item_budget=item_budget,batch_width=batch_width,prior=prior)
    if method not in METHODS:
        raise ValueError("Unknown method")
    start=perf_counter()
    session=full_session(index,scenario.initial)
    state=session.state()
    if not hasattr(index,"cooccurrence"):
        index.cooccurrence=Cooccurrence(index.names)
    trace=[]
    used=0
    actual=frozenset(scenario.actual)
    while used<item_budget:
        confirmed,groups=shortlist(session,state)
        if confirmed>=5 or not groups:
            break
        batch=choose_multi(session,state,method,min(batch_width,item_budget-used),
                           index.cooccurrence,groups,5-confirmed)
        if not batch:
            break
        answers=[]
        previous=state.available
        for name in batch:
            answer=name in actual
            state=state.resolve(name,answer)
            answers.append({"ingredient":name,"available":answer})
        trace.append(answers)
        used+=len(batch)
        # Retain only the current rank in memory when confirmed names change.
        if previous!=state.available:
            session._rank_cache.clear()
    fixed=fixed_select(session,state)
    af=[feasible(r,actual) for r in fixed]
    cf=[feasible(r,state.available) for r in fixed]
    if not state.available<=actual or any(c and not a for c,a in zip(cf,af)):
        raise AssertionError("Feasibility invariant")
    return {"scenario_id":scenario.scenario_id,"method":method,"item_budget":item_budget,
            "actual_success5":int(any(af)),"confirmed_success5":int(any(cf)),
            "actual_precision5":sum(af)/5,"adaptive_coverage":int(any(cf)),
            "adaptive_returned":sum(cf),"adaptive_correct":sum(cf),
            "returned_count":len(fixed),"no_result":int(not fixed),
            "min_missing":min((len(missing(r["ingredient_names"],actual)) for r in fixed),default=None),
            "turns":len(trace),"items_asked":used,"disclosed_count":0,
            "seconds":perf_counter()-start,"state_evaluations":session.state_evaluations,
            "recipe_ids":[r["id"] for r in fixed],"trace":trace}
