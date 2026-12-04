"""Development-only v3 evaluation with explicit full-disclosure reference."""
import argparse
import faulthandler
import hashlib
import json
import statistics
import subprocess
from pathlib import Path
from importlib.metadata import version
from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v2 import CorpusIndex
from dapuria.cfac_v3 import METHODS,evaluate
from dapuria.recipe_service import RecipeService

METRICS=("actual_success5","confirmed_success5","actual_precision5","adaptive_coverage",
         "adaptive_returned","returned_count","no_result","turns","items_asked",
         "disclosed_count","seconds","state_evaluations")

def summarize(rows):
    oracle={r["scenario_id"]:r for r in rows if r["method"]=="full_disclosure"}
    out={}
    for m in METHODS:
        group=[r for r in rows if r["method"]==m]
        if len(group)!=len(oracle) or {r["scenario_id"] for r in group}!=set(oracle):
            raise ValueError("Unpaired method group")
        d={k:statistics.fmean(r[k] for r in group) for k in METRICS}
        total=sum(r["adaptive_returned"] for r in group)
        d["adaptive_precision_conditional"]=sum(r["adaptive_correct"] for r in group)/total if total else None
        possible=[r for r in group if oracle[r["scenario_id"]]["actual_success5"]]
        d["oracle_feasible_n"]=len(possible)
        d["confirmed_recall_given_oracle_feasible"]=statistics.fmean(r["confirmed_success5"] for r in possible) if possible else None
        d["unresolved_oracle_feasible_n"]=sum(not r["confirmed_success5"] for r in possible)
        d["unresolved_oracle_infeasible_n"]=sum(not r["confirmed_success5"] for r in group if not oracle[r["scenario_id"]]["actual_success5"])
        out[m]=d
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--item-budget",type=int,choices=(5,10,15),required=True)
    p.add_argument("--shard-count",type=int,default=1)
    p.add_argument("--shard-index",type=int,default=0)
    a=p.parse_args()
    if not 1<=a.shard_count<=10 or not 0<=a.shard_index<a.shard_count:
        raise ValueError("Invalid shard")
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    raw=a.manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=frozen["dev_manifest_sha256"]:
        raise ValueError("Only frozen v1 development set may be used")
    data=[json.loads(l) for l in raw.decode("utf-8").splitlines()]
    if len(data)!=40 or len({s["scenario_id"] for s in data})!=40 or any(not s["scenario_id"].startswith("dev-") for s in data):
        raise ValueError("Expected 40 unique development scenarios")
    data=data[a.shard_index::a.shard_count]
    service=RecipeService()
    h=service.healthcheck()
    expected={"top_k_sbert":50,"max_keyword_extra":20,"semantic_weight":.9,"ingredient_weight":.1,"top_n":5}
    if h["config"]!=expected or h["document_count"]!=5000 or h["model_name"]!="LazarusNLP/all-indo-e5-small-v4":
        raise ValueError("Unexpected backend")
    if hashlib.sha256(service.settings.corpus_path.read_bytes()).hexdigest()!=frozen["corpus_sha256"]:
        raise ValueError("Corpus changed")
    deps={k:version(k) for k in frozen["dependencies"]}
    if deps!=frozen["dependencies"]:
        raise ValueError("Core dependencies changed")
    index=CorpusIndex(service)
    a.output.mkdir(parents=True,exist_ok=False)
    rows=[]
    with (a.output/"v3_rows.jsonl").open("x",encoding="utf-8") as out:
        for i,s in enumerate(data,1):
            scenario=Scenario(s["scenario_id"],tuple(s["initial"]),tuple(s["actual"]))
            for m in METHODS:
                print(f"START {scenario.scenario_id} {m}",flush=True)
                faulthandler.dump_traceback_later(120,repeat=True)
                try:
                    r=evaluate(index,scenario,m,item_budget=a.item_budget)
                finally:
                    faulthandler.cancel_dump_traceback_later()
                print(f"END {scenario.scenario_id} {m}: {r['seconds']:.3f}s",flush=True)
                asked=[q["ingredient"] for batch in r["trace"] for q in batch]
                if len(asked)!=len(set(asked)) or len(asked)!=r["items_asked"] or len(asked)>a.item_budget:
                    raise ValueError("Repeated question or item-budget violation")
                if any(len(b)>4 for b in r["trace"]) or not 0<=r["confirmed_success5"]<=r["actual_success5"]<=1:
                    raise ValueError("Batch or feasibility invariant")
                r["target_mask_pct"]=s["target_mask_pct"]
                r["shard_index"]=a.shard_index
                r["shard_count"]=a.shard_count
                rows.append(r)
                out.write(json.dumps(r,ensure_ascii=False)+"\n")
                out.flush()
            print(f"Completed {i}/{len(data)}: {scenario.scenario_id}",flush=True)
    expected_count=len(data)*len(METHODS)
    if len(rows)!=expected_count or len({(r["scenario_id"],r["method"]) for r in rows})!=expected_count:
        raise ValueError("Incomplete development run")
    result={"n":len(data),"shard_count":a.shard_count,"shard_index":a.shard_index,"item_budget":a.item_budget,"batch_width":4,"prior":.5,
            "manifest_sha256":frozen["dev_manifest_sha256"],"corpus_sha256":frozen["corpus_sha256"],
            "git_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "dependencies":deps,"healthcheck":h,"overall":summarize(rows),
            "by_mask":{str(k):summarize([r for r in rows if r["target_mask_pct"]==k]) for k in (0,25,50,75)},
            "note":"Development only. Full disclosure supplies actual inventory directly and is not a deployable equal-budget policy. Unresolved means abstention, not proof of infeasibility."}
    (a.output/"v3_summary.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
if __name__=="__main__":
    main()
