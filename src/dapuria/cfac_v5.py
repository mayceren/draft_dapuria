"""V5 hybrid inventory elicitation: controlled sensitivity to incomplete replies.

Open-ended responses are simulated, not a calibrated behavioral model.
The policy sees only the names actually volunteered, never hidden inventory.
Budget charges one unit for an open prompt plus one per volunteered name,
and one per closed-question name. The complete-inventory oracle is separate.
"""
from __future__ import annotations
import hashlib
from time import perf_counter
from .cfac import PantryState
from .cfac_experiment import feasible,missing
from .cfac_v3 import full_session,fixed_select
from .cfac_v4 import Cooccurrence,shortlist,choose_multi,evaluate as v4_evaluate

RATES=(25,50,75)
SEED=20261204
OPEN_CAP=4
CONTROLS=("none","frequency_multi","cfac_multi_uniform","full_disclosure")
METHODS=CONTROLS+tuple(f"{mode}_{rate}" for mode in
    ("open_only","hybrid_frequency","hybrid_cfac") for rate in RATES)

def uniform(scenario_id,name,seed=SEED,stream="recall"):
    raw=f"{seed}|{stream}|{scenario_id}|{name}".encode()
    return int.from_bytes(hashlib.sha256(raw).digest()[:8],"big")/2**64

def simulate_open_reply(scenario_id,actual,available,rate,cap,seed=SEED):
    """Environment only. Nested sensitivity draws shared across policies/rates.

    A truthful hidden name is volunteered with probability rate/100,
    independently before a cap; no false positives or implicit negatives.
    """
    if rate not in RATES or cap<0:
        raise ValueError("Invalid response parameters")
    hidden=set(actual)-set(available)
    recalled=[n for n in hidden if uniform(scenario_id,n,seed)<rate/100]
    return tuple(sorted(recalled,key=lambda n:(uniform(scenario_id,n,seed,"order"),n))[:cap])

def accept_open_reply(state,names):
    """Accept positive names only; unmentioned ingredients remain unknown."""
    supplied=frozenset(names)
    if supplied & state.unavailable:
        raise ValueError("Contradictory response")
    return PantryState(state.available|supplied,state.unavailable,state.unknown-supplied)

def evaluate(index,scenario,method,*,item_budget,batch_width=4,prior=.5):
    if method not in METHODS or item_budget<0:
        raise ValueError("Unknown method or budget")
    if method in CONTROLS:
        r=v4_evaluate(index,scenario,method,item_budget=item_budget,batch_width=batch_width,prior=prior)
        r.update(open_prompts=0,volunteered_count=0,open_reply=[],effort_units=r["items_asked"],response_rate=None)
        return r
    mode,rate_text=method.rsplit("_",1)
    rate=int(rate_text)
    start=perf_counter()
    session=full_session(index,scenario.initial)
    state=session.state()
    actual=frozenset(scenario.actual)
    trace=[]
    used=0
    opened=0
    reply=()
    # One open prompt if fewer than five distinct confirmed recipes exist.
    # Policy chooses to ask based on observable state only.
    if item_budget>0 and len(session.select(state,adaptive=True))<5:
        opened=1
        reply=simulate_open_reply(scenario.scenario_id,actual,state.available,rate,
                                  min(OPEN_CAP,item_budget-1))
        state=accept_open_reply(state,reply)
        used=1+len(reply)
        session._rank_cache.clear()
    if mode!="open_only":
        if not hasattr(index,"cooccurrence"):
            index.cooccurrence=Cooccurrence(index.names)
        policy="frequency_multi" if mode=="hybrid_frequency" else "cfac_multi_uniform"
        while used<item_budget:
            confirmed,groups=shortlist(session,state)
            if confirmed>=5 or not groups:
                break
            batch=choose_multi(session,state,policy,min(batch_width,item_budget-used),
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
            if previous!=state.available:
                session._rank_cache.clear()
    fixed=fixed_select(session,state)
    af=[feasible(r,actual) for r in fixed]
    cf=[feasible(r,state.available) for r in fixed]
    if not state.available<=actual or any(c and not a for c,a in zip(cf,af)):
        raise AssertionError("Feasibility invariant")
    asked=sum(len(b) for b in trace)
    return {"scenario_id":scenario.scenario_id,"method":method,"item_budget":item_budget,
            "actual_success5":int(any(af)),"confirmed_success5":int(any(cf)),
            "actual_precision5":sum(af)/5,"adaptive_coverage":int(any(cf)),
            "adaptive_returned":sum(cf),"adaptive_correct":sum(cf),
            "returned_count":len(fixed),"no_result":int(not fixed),
            "min_missing":min((len(missing(r["ingredient_names"],actual)) for r in fixed),default=None),
            "turns":opened+len(trace),"items_asked":asked,"disclosed_count":0,
            "open_prompts":opened,"volunteered_count":len(reply),"open_reply":list(reply),
            "effort_units":used,"response_rate":rate,
            "seconds":perf_counter()-start,"state_evaluations":session.state_evaluations,
            "recipe_ids":[r["id"] for r in fixed],"trace":trace}
