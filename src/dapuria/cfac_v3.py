"""Exploratory v3: recipe-oriented batch questions with item-budget accounting.

All deployable policies receive only initial inventory and truthful answers
to questions they ask. Full disclosure is a separately labeled diagnostic.
"""
from __future__ import annotations
from collections import Counter
from itertools import product
from time import perf_counter
from .cfac import PantryState
from .cfac_v2 import Session, canonical, match
from .cfac_experiment import feasible, missing
from .selection import _same_dish

METHODS=("none","frequency_single","frequency_batch","recipe_batch","voi_batch","full_disclosure")

def full_session(index, initial):
    # v2 computes the semantic score over the entire index once.
    anchored=index.session(initial)
    # Remove the initial-main-anchor restriction. Relevance threshold is
    # still enforced at selection, and questions require current overlap.
    indices=[i for i,r in enumerate(index.names) if r]
    return Session(index,initial,indices,anchored.semantic,8)

def targets(session,state):
    """Return missing-name sets, prioritizing feasible-to-confirm recipes.

    At least one already matched ingredient is required. Negative answers
    exclude that exact question, not a dietary exclusion. No ground truth.
    """
    covered=frozenset().union(*(session.index.covered(a) for a in state.available))
    result={}
    for m,negscore,rid,i,absent,valid in session.rank(state.available):
        if not m or not session.index.names[i] & covered:
            continue
        q=frozenset(canonical(n) for n in absent)
        if not q or not q <= state.unknown:
            continue
        # The overlap threshold is at most two. Current overlap above
        # already proves one matching available name. Each missing name
        # maps to itself (or the explicit sugar alias), so one valid
        # direct match proves an all-positive answer supplies the second.
        # Avoid building a vocabulary-wide coverage set for every
        # hypothetical question. Fall back to the reference computation
        # only for unexpected normalization behavior.
        if not any(match(canonical(n), n) for n in absent):
            required=session.index.names[i]
            known=sum(bool(required & session.index.covered(a)) for a in state.available)
            positive=sum(bool(required & session.index.covered(a)) for a in q)
            if known+positive < min(2,len(state.available)+len(q)):
                continue
        key=(len(q),negscore,rid)
        if q not in result or key<result[q]:
            result[q]=key
    return sorted(result,key=lambda q:result[q])

def batch_value(batch, target_sets, prior):
    """Probability that at least one target's exact missing set is confirmed.

    Exact enumeration under an independent Bernoulli prior, not calibrated
    probability of actual feasibility. At most four questions per batch.
    """
    batch=tuple(batch)
    names=frozenset(batch)
    possible=[q for q in target_sets if q <= names]
    if not possible:
        return 0.0
    total=0.0
    for bits in product((False,True),repeat=len(batch)):
        yes=frozenset(n for n,b in zip(batch,bits) if b)
        if any(q <= yes for q in possible):
            k=sum(bits)
            total+=prior**k*(1-prior)**(len(batch)-k)
    return total

def choose_batch(session,state,method,width,prior=.5):
    sets=targets(session,state)
    if not sets or width<1:
        return ()
    counts=Counter(n for q in sets for n in q)
    nearest={}
    for q in sets:
        for n in q:
            nearest[n]=min(nearest.get(n,len(q)),len(q))
    freq=tuple(sorted(counts,key=lambda n:(-counts[n],nearest[n],n))[:width])
    if method in ("frequency_single","frequency_batch"):
        return freq
    candidates=[]
    for q in sets[:32]:
        # If the full target exceeds the batch width, ask the most reusable
        # requirements first, rather than stopping without information.
        b=tuple(sorted(sorted(q,key=lambda n:(-counts[n],n))[:width]))
        if b not in candidates:
            candidates.append(b)
    if method=="recipe_batch":
        return candidates[0]
    if method!="voi_batch":
        raise ValueError("Unknown policy")
    # Add unions of small targets so one checklist can test alternatives.
    for i,a in enumerate(candidates[:12]):
        for b in candidates[:12][i+1:]:
            u=tuple(sorted(set(a)|set(b)))
            if len(u)<=width and u not in candidates:
                candidates.append(u)
    # Positive probability per confirmed-name cost, with a secondary
    # expected-progress heuristic for target sets too large to complete.
    def score(b):
        bb=frozenset(b)
        chance=batch_value(b,sets,prior)
        progress=max((len(q&bb)/len(q) for q in sets),default=0)
        return (-chance/(1+.05*len(b)),-progress,len(b),b)
    return min(candidates,key=score)

def fixed_select(session,state):
    # Prioritize confirmed feasible recipes; in fallback, deprioritize
    # explicitly unavailable exact requirements. Preserve title diversity.
    ordered=sorted(session.rank(state.available),
        key=lambda r:(r[0]>0,len({canonical(n) for n in r[4]} & state.unavailable),*r[:3]))
    selected=[]
    for _,_,_,i,_,valid in ordered:
        if not valid or any(_same_dish(session.index.title_words[i],session.index.title_words[j]) for j in selected):
            continue
        selected.append(i)
        if len(selected)==5:
            break
    return [session.index.rows[i] for i in selected]

def evaluate(index, scenario, method, *, item_budget, batch_width=4, prior=.5):
    start=perf_counter()
    if method not in METHODS:
        raise ValueError("Unknown method")
    session=full_session(index,scenario.initial)
    state=session.state()
    trace=[]
    actual=frozenset(scenario.actual)
    disclosed_count=0
    if method=="full_disclosure":
        # Explicit oracle benchmark; not part of the equal-budget comparison.
        # Complete inventory includes names outside the askable vocabulary.
        disclosed_count=len(actual-state.available)
        state=PantryState(actual,frozenset(),state.unknown-actual)
    elif method!="none":
        while sum(len(t) for t in trace)<item_budget:
            if session.utility(state,"binary")==1:
                break
            width=min(1 if method=="frequency_single" else batch_width,
                      item_budget-sum(len(t) for t in trace))
            batch=choose_batch(session,state,method,width,prior)
            if not batch:
                break
            answers=[]
            for name in batch:
                answer=name in actual
                answers.append({"ingredient":name,"available":answer})
                state=state.resolve(name,answer)
            trace.append(answers)
    fixed=fixed_select(session,state)
    af=[feasible(r,actual) for r in fixed]
    cf=[feasible(r,state.available) for r in fixed]
    if not state.available<=actual or any(c and not a for c,a in zip(cf,af)):
        raise AssertionError("Feasibility invariant violated")
    asked=sum(len(t) for t in trace)
    # Do not classify abstention as proof of no feasible recipe. Full
    # disclosure is the reference for corpus existence under this matcher.
    return {"scenario_id":scenario.scenario_id,"method":method,"item_budget":item_budget,
            "actual_success5":int(any(af)),"confirmed_success5":int(any(cf)),
            "actual_precision5":sum(af)/5,"adaptive_coverage":int(any(cf)),
            "adaptive_returned":sum(cf),"adaptive_correct":sum(cf),
            "returned_count":len(fixed),"no_result":int(not fixed),
            "min_missing":min((len(missing(r["ingredient_names"],actual)) for r in fixed),default=None),
            "turns":len(trace),"items_asked":asked,"disclosed_count":disclosed_count,
            "seconds":perf_counter()-start,"state_evaluations":session.state_evaluations,
            "recipe_ids":[r["id"] for r in fixed],"trace":trace}
