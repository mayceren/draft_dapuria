"""Validate all frozen v5 final shards; report paired inference."""
from __future__ import annotations
import argparse,hashlib,json,math,random,statistics
from collections import Counter
from pathlib import Path

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def wilson(k,n,z=1.959963984540054):
    p=k/n
    d=1+z*z/n
    c=(p+z*z/(2*n))/d
    h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [max(0,c-h),min(1,c+h)]

def paired(a,b,field,replicates,seed):
    ds=[x[field]-y[field] for x,y in zip(a,b)]
    n=len(ds)
    rng=random.Random(seed)
    samples=sorted(sum(ds[rng.randrange(n)] for _ in range(n))/n for _ in range(replicates))
    out={"difference":statistics.fmean(ds),"bootstrap_ci95":[samples[int(.025*(replicates-1))],samples[int(.975*(replicates-1))]]}
    if field in ("actual_success5","confirmed_success5"):
        w=sum(d>0 for d in ds)
        l=sum(d<0 for d in ds)
        discordant=w+l
        p=min(1.,2*sum(math.comb(discordant,k) for k in range(min(w,l)+1))/2**discordant)
        out.update(wins=w,losses=l,ties=n-discordant,mcnemar_exact_p=p)
    return out

FIELDS=("actual_success5","confirmed_success5","actual_precision5","confirmed_precision5",
        "adaptive_coverage","adaptive_returned","turns","items_asked","disclosed_count","seconds",
        "state_evaluations","open_prompts","volunteered_count","effort_units","returned_count","no_result")
def summarize(rows,methods):
    output={}
    for method in methods:
        rr=[r for r in rows if r["method"]==method]
        d={"n":len(rr),**{k:statistics.fmean(r[k] for r in rr) for k in FIELDS}}
        for k in ("actual_success5","confirmed_success5"):
            count=sum(r[k] for r in rr)
            d[k+"_count"]=count
            d[k+"_wilson95"]=wilson(count,len(rr))
        total=sum(r["adaptive_returned"] for r in rr)
        d["adaptive_precision_conditional"]=sum(r["adaptive_correct"] for r in rr)/total if total else None
        output[method]=d
    return output

def main():
    p=argparse.ArgumentParser()
    p.add_argument("artifacts",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    root=Path(__file__).parent
    config_path=root/"V5_FINAL_FROZEN.json"
    f=json.loads(config_path.read_text())
    manifest=a.artifacts/"v5-holdout"/"holdout.jsonl"
    meta=json.loads((manifest.parent/"holdout_metadata.json").read_text())
    if sha(manifest)!=meta["holdout_sha256"] or sha(config_path)!=meta["frozen_config_sha256"]:
        raise ValueError("Holdout/config hash mismatch")
    cases=[json.loads(l) for l in manifest.read_text().splitlines()]
    if len(cases)!=f["holdout_n"] or len({s["scenario_id"] for s in cases})!=len(cases):
        raise ValueError("Invalid holdout")
    if Counter((s["target_mask_pct"],s["source_complete"]) for s in cases)!={(m,b):25 for m in f["masks"] for b in (False,True)}:
        raise ValueError("Strata mismatch")
    methods=f["methods"]
    allrows=[]
    summaries=[]
    for shard in range(f["shards"]):
        path=a.artifacts/f"v5-final-shard-{shard}"
        summary_paths=list(path.rglob("shard_summary.json"))
        row_paths=list(path.rglob("v5_final_rows.jsonl"))
        if len(summary_paths)!=1 or len(row_paths)!=1:
            raise ValueError(f"Missing shard {shard}")
        s=json.loads(summary_paths[0].read_text())
        rr=[json.loads(l) for l in row_paths[0].read_text().splitlines()]
        expected={(c["scenario_id"],m) for c in cases[shard::f["shards"]] for m in methods}
        if len(rr)!=len(expected) or {(r["scenario_id"],r["method"]) for r in rr}!=expected:
            raise ValueError(f"Incomplete paired shard {shard}")
        if s["shard"]!=shard or s["shards"]!=f["shards"] or s["n"]!=len(expected)//len(methods):
            raise ValueError("Shard metadata mismatch")
        for k,v in {"manifest_sha256":meta["holdout_sha256"],"frozen_config_sha256":sha(config_path),
                    "corpus_size":f["corpus_size"],"source_sha256":f["source_sha256"],
                    "requirement_sequence_sha256":f["requirement_sequence_sha256"],"original_corpus_sha256":f["original_corpus_sha256"],
                    "model_revision":meta["model_revision"],"embedding_model":f["embedding_model"],"dependencies":f["dependencies"],
                    "methods":methods,"item_budget":f["item_budget"]}.items():
            if s[k]!=v:
                raise ValueError(f"Shard {shard} mismatch {k}")
        summaries.append(s)
        allrows.extend(rr)
    if len({s["git_commit"] for s in summaries})!=1:
        raise ValueError("Mixed code commits")
    byid={c["scenario_id"]:c for c in cases}
    for r in allrows:
        c=byid[r["scenario_id"]]
        if r["target_mask_pct"]!=c["target_mask_pct"] or r["source_complete"]!=c["source_complete"]:
            raise ValueError("Row stratum mismatch")
        asked=[q for b in r["trace"] for q in b]
        names=[q["ingredient"] for q in asked]
        reply=r["open_reply"]
        if len(names)!=len(set(names)) or set(names)&set(reply) or not set(reply)<=set(c["actual"])-set(c["initial"]):
            raise ValueError("Reply mismatch")
        if any(q["available"]!=(q["ingredient"] in c["actual"]) for q in asked):
            raise ValueError("Untruthful simulated reply")
        if r["effort_units"]!=len(names)+r["open_prompts"]+len(reply) or r["effort_units"]>f["item_budget"]:
            raise ValueError("Effort invariant")
        if not 0<=r["confirmed_success5"]<=r["actual_success5"]<=1 or not 0<=r["confirmed_precision5"]<=r["actual_precision5"]<=1:
            raise ValueError("Metric invariant")
    grouped={m:sorted([r for r in allrows if r["method"]==m],key=lambda r:r["scenario_id"]) for m in methods}
    contrasts=[(f["primary_method"],f["primary_comparator"])]+[tuple(x.split(" vs ")) for x in f["secondary_contrasts"]]
    stats={}
    for first,second in contrasts:
        stats[first+"_minus_"+second]={k:paired(grouped[first],grouped[second],k,f["bootstrap_replicates"],f["bootstrap_seed"]) for k in ("actual_success5","confirmed_success5","actual_precision5","confirmed_precision5","turns","effort_units")}
    oracle=grouped["full_disclosure"]
    bounds={}
    for k in ("oracle_raw_count","oracle_valid_count"):
        bounds[k]={"success5_upper":statistics.fmean(r[k]>0 for r in oracle),"precision5_upper":statistics.fmean(min(r[k],5)/5 for r in oracle)}
    result={"n":len(cases),"n_records":len(allrows),"holdout_sha256":meta["holdout_sha256"],
            "frozen_config_sha256":sha(config_path),"model_revision":meta["model_revision"],"code_commit":summaries[0]["git_commit"],
            "embedding_hashes":[s["embedding_sha256"] for s in summaries],"embedding_hashes_identical":len({s["embedding_sha256"] for s in summaries})==1,
            "primary_contrast":contrasts[0],"primary_metric":f["primary_metric"],"overall":summarize(allrows,methods),
            "by_mask":{str(k):summarize([r for r in allrows if r["target_mask_pct"]==k],methods) for k in f["masks"]},
            "by_source_complete":{str(k):summarize([r for r in allrows if r["source_complete"]==k],methods) for k in (False,True)},
            "contrasts":stats,"oracle_bounds":bounds,
            "note":"Only primary contrast/metric is confirmatory; other contrasts and sensitivity descriptive. Valid oracle bound applies to full-information relevance, raw bound to feasibility alone. Model revision fixed; independently rebuilt float32 embeddings may differ in bytes across runners. No human behavior or relevance claims."}
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"v5_final_summary.json").write_text(json.dumps(result,indent=2)+"\n")
    (a.output/"v5_final_rows.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in sorted(allrows,key=lambda r:(r["scenario_id"],r["method"]))))
    (a.output/"holdout_metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    (a.output/"V5_FINAL_FROZEN.json").write_bytes(config_path.read_bytes())
    print(json.dumps({k:v for k,v in result.items() if k not in ("by_mask","by_source_complete")},indent=2))
if __name__=="__main__":
    main()
