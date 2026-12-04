"""Run only the frozen development set for the v2 prototype."""
import argparse
import hashlib
import json
import statistics
import subprocess
from pathlib import Path
from importlib.metadata import version

from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v2 import CorpusIndex, evaluate
from dapuria.recipe_service import RecipeService

METHODS=("none","frequency","frequency_stop","cfac1_binary","cfac2_binary","cfac2_reciprocal")
METRICS=("actual_success5","confirmed_success5","actual_precision5","turns","returned_count",
         "no_result","adaptive_coverage","adaptive_returned","state_evaluations","seconds")

def summarize(rows):
    output={}
    for method in METHODS:
        group=[r for r in rows if r["method"]==method]
        if not group:
            raise ValueError("Empty method group")
        result={k:statistics.fmean(r[k] for r in group) for k in METRICS}
        returned=sum(r["adaptive_returned"] for r in group)
        correct=sum(r["adaptive_correct"] for r in group)
        result["adaptive_precision_micro"]=correct/returned if returned else None
        result["adaptive_total_recipes"]=returned
        result["adaptive_success_count"]=sum(r["adaptive_coverage"] for r in group)
        missing=[r["min_missing"] for r in group if r["min_missing"] is not None]
        result["mean_min_missing_given_nonempty"]=statistics.fmean(missing) if missing else None
        output[method]=result
    return output

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--budget",type=int,choices=(2,5),required=True)
    args=p.parse_args()
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    raw=args.manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=frozen["dev_manifest_sha256"]:
        raise ValueError("Only original development manifest allowed")
    data=[json.loads(l) for l in raw.decode("utf-8").splitlines()]
    if len(data)!=40 or len({s["scenario_id"] for s in data})!=40 or any(not s["scenario_id"].startswith("dev-") for s in data):
        raise ValueError("Expected 40 unique development scenarios")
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
    args.output.mkdir(parents=True,exist_ok=False)
    rows=[]
    with (args.output/"v2_rows.jsonl").open("x",encoding="utf-8") as out:
        for i,s in enumerate(data,1):
            scenario=Scenario(s["scenario_id"],tuple(s["initial"]),tuple(s["actual"]))
            for method in METHODS:
                row=evaluate(index,scenario,method,budget=args.budget)
                if not 0<=row["confirmed_success5"]<=row["actual_success5"]<=1:
                    raise ValueError("Feasibility inconsistency")
                if row["adaptive_coverage"]!=row["confirmed_success5"]:
                    raise ValueError("Coverage inconsistency")
                if row["turns"]>args.budget or len({q["ingredient"] for q in row["trace"]})!=row["turns"]:
                    raise ValueError("Question budget or repeat violation")
                row["target_mask_pct"]=s["target_mask_pct"]
                rows.append(row)
                out.write(json.dumps(row,ensure_ascii=False)+"\n")
                out.flush()
            print(f"Completed {i}/40: {scenario.scenario_id}",flush=True)
    if len(rows)!=240 or len({(r["scenario_id"],r["method"]) for r in rows})!=240:
        raise ValueError("Incomplete development run")
    result={"n":40,"budget":args.budget,"candidate_cap":8,"cost":.05,"prior":.5,
            "manifest_sha256":frozen["dev_manifest_sha256"],"corpus_sha256":frozen["corpus_sha256"],
            "git_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "dependencies":deps,"healthcheck":h,"overall":summarize(rows),
            "by_mask":{str(k):summarize([r for r in rows if r["target_mask_pct"]==k]) for k in (0,25,50,75)},
            "note":"Exploratory development only. Adaptive precision is conditional on output; coverage is reported separately. State evaluations are not comparable to v1 SBERT backend calls."}
    (args.output/"v2_summary.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
if __name__=="__main__":
    main()
