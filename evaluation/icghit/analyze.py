"""Paired analysis of a complete, frozen run. No external statistical dependencies."""
import argparse
import hashlib
import json
import math
import random
import statistics
from pathlib import Path

METHODS = ("none","original","random","frequency","cfac1","cfac2")
METRICS = ("actual_success5","confirmed_success5","actual_precision5",
           "turns","backend_calls","seconds","no_result")

def mean(values):
    return statistics.fmean(values) if values else None

def percentile(values, q):
    values = sorted(values)
    pos = (len(values)-1)*q
    lo = int(pos)
    hi = min(lo+1,len(values)-1)
    return values[lo]+(values[hi]-values[lo])*(pos-lo)

def paired_bootstrap(differences, seed=617, repetitions=5000):
    rng = random.Random(seed)
    n = len(differences)
    samples = [sum(rng.choices(differences,k=n))/n for _ in range(repetitions)]
    return [percentile(samples,.025),percentile(samples,.975)]

def mcnemar_exact(a,b):
    wins = sum(x==1 and y==0 for x,y in zip(a,b))
    losses = sum(x==0 and y==1 for x,y in zip(a,b))
    n = wins+losses
    p = min(1.0,2*sum(math.comb(n,k)/2**n for k in range(min(wins,losses)+1))) if n else 1.0
    return {"wins":wins,"losses":losses,"p_two_sided":p}

def analyze(rows, scenarios, manifest_hash):
    ids = [s["scenario_id"] for s in scenarios]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Nonempty manifest with unique IDs required")
    index = {}
    fields = ("manifest_sha256","corpus_sha256","git_commit","budget","cost","prior","seed","healthcheck","dependencies","utility")
    if not rows:
        raise ValueError("No results")
    expected = {k: rows[0].get(k,"binary") if k=="utility" else rows[0][k] for k in fields}
    if expected["manifest_sha256"] != manifest_hash:
        raise ValueError("Manifest hash mismatch")
    for r in rows:
        if any((r.get(k,"binary") if k=="utility" else r[k]) != expected[k] for k in fields):
            raise ValueError("Mixed run configurations")
        key = (r["scenario_id"],r["method"])
        if key in index:
            raise ValueError(f"Duplicate result: {key}")
        if not (0 <= r["confirmed_success5"] <= r["actual_success5"] <= 1):
            raise ValueError(f"Inconsistent feasibility: {key}")
        if not 0 <= r["turns"] <= r["budget"]:
            raise ValueError(f"Budget violation: {key}")
        index[key] = r
    if set(index) != {(i,m) for i in ids for m in METHODS}:
        raise ValueError("Run incomplete or contains unexpected scenarios/methods")
    def group(subset):
        result = {}
        for m in METHODS:
            records = [index[(i,m)] for i in subset]
            summary = {k:mean([r[k] for r in records]) for k in METRICS}
            observed = [r["min_missing"] for r in records if r["min_missing"] is not None]
            summary["mean_min_missing_given_nonempty"] = mean(observed)
            summary["nonempty_n"] = len(observed)
            result[m] = summary
        return result
    comparisons = {}
    for a,b in (("cfac2","frequency"),("cfac2","cfac1"),("cfac2","original"),("cfac2","random"),("cfac2","none")):
        contrast = {}
        for metric in ("actual_success5","confirmed_success5","turns","actual_precision5","backend_calls"):
            xs = [index[(i,a)][metric] for i in ids]
            ys = [index[(i,b)][metric] for i in ids]
            d = [x-y for x,y in zip(xs,ys)]
            contrast[metric] = {"difference":mean(d),"paired_bootstrap_ci95":paired_bootstrap(d)}
            if metric in ("actual_success5","confirmed_success5"):
                contrast[metric].update(mcnemar_exact(xs,ys))
        comparisons[f"{a}_minus_{b}"] = contrast
    strata = {}
    for level in sorted({s["target_mask_pct"] for s in scenarios}):
        strata[str(level)] = group([s["scenario_id"] for s in scenarios if s["target_mask_pct"]==level])
    return {"n":len(ids),"configuration":expected,"overall":group(ids),"by_target_mask_pct":strata,
            "primary_contrast":"cfac2_minus_frequency / actual_success5",
            "comparisons":comparisons,
            "note":"Other contrasts and metrics are exploratory; CIs are marginal. Min missing excludes empty results; no_result is reported separately."}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("results",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    raw = args.manifest.read_bytes()
    data = analyze([json.loads(x) for x in args.results.read_text(encoding="utf-8").splitlines()],
                   [json.loads(x) for x in raw.decode("utf-8").splitlines()],hashlib.sha256(raw).hexdigest())
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(data,f,indent=2)
    print(json.dumps(data["overall"],indent=2))
if __name__=="__main__":
    main()
