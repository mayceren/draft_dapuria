"""Validate and aggregate the 12 v3 development artifacts, without model imports."""
import argparse
import hashlib
import json
import statistics
from pathlib import Path

METHODS=("none","frequency_single","frequency_batch","recipe_batch","voi_batch","full_disclosure")
BUDGETS=(5,10,15)
SHARDS=4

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


def only(root,name):
    paths=list(root.rglob(name))
    if len(paths)!=1:
        raise ValueError(f"Expected exactly one {name} in {root}, got {len(paths)}")
    return paths[0]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("artifacts",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    expected={f"icghit-v3-dev-items-{b}-shard-{s}" for b in BUDGETS for s in range(SHARDS)}
    actual={x.name for x in a.artifacts.iterdir() if x.is_dir()}
    if actual!=expected:
        raise ValueError(f"Missing or unexpected shards: {expected^actual}")
    a.output.mkdir(parents=True,exist_ok=False)
    common=None
    index_hash=None
    dependency_hashes={}
    baseline_ids=None
    all_results={}
    for budget in BUDGETS:
        rows=[]
        shard_ids=[]
        for shard in range(SHARDS):
            name=f"icghit-v3-dev-items-{budget}-shard-{shard}"
            root=a.artifacts/name
            cfg=json.loads(only(root,"v3_summary.json").read_text())
            if (cfg["n"],cfg["shard_count"],cfg["shard_index"],cfg["item_budget"])!=(10,SHARDS,shard,budget):
                raise ValueError(f"Unexpected configuration: {name}")
            if cfg["manifest_sha256"]!=frozen["dev_manifest_sha256"] or cfg["corpus_sha256"]!=frozen["corpus_sha256"] or cfg["dependencies"]!=frozen["dependencies"]:
                raise ValueError("Frozen inputs or core dependencies changed")
            env={k:cfg[k] for k in ("manifest_sha256","corpus_sha256","git_commit","dependencies","healthcheck","batch_width","prior")}
            if common is None:
                common=env
            if env!=common:
                raise ValueError("Shards use inconsistent configuration")
            h=hashlib.sha256(only(root,"index_hashes_before.txt").read_bytes()).hexdigest()
            if index_hash is None:
                index_hash=h
            if h!=index_hash:
                raise ValueError("Index hashes differ")
            dependency_hashes[name]=hashlib.sha256(only(root,"dependencies.txt").read_bytes()).hexdigest()
            part=[json.loads(l) for l in only(root,"v3_rows.jsonl").read_text().splitlines()]
            ids={r["scenario_id"] for r in part}
            if len(ids)!=10 or len(part)!=60 or {(r["scenario_id"],r["method"]) for r in part}!={(i,m) for i in ids for m in METHODS}:
                raise ValueError("Incomplete or duplicate shard")
            for r in part:
                if not r["scenario_id"].startswith("dev-") or (r["shard_count"],r["shard_index"],r["item_budget"])!=(SHARDS,shard,budget):
                    raise ValueError("Invalid row metadata")
                names=[q["ingredient"] for batch in r["trace"] for q in batch]
                if len(names)!=len(set(names)) or len(names)!=r["items_asked"] or len(names)>budget or any(len(batch)>4 for batch in r["trace"]):
                    raise ValueError("Question-budget violation")
                if not 0<=r["confirmed_success5"]<=r["actual_success5"]<=1:
                    raise ValueError("Feasibility invariant")
            rows.extend(part)
            shard_ids.append(ids)
        ids=sorted({r["scenario_id"] for r in rows})
        if len(ids)!=40 or len(rows)!=240 or any(shard_ids[s]!=set(ids[s::SHARDS]) for s in range(SHARDS)):
            raise ValueError("Incomplete or overlapping development shards")
        if baseline_ids is None:
            baseline_ids=ids
        if ids!=baseline_ids:
            raise ValueError("Budgets evaluated different scenarios")
        for level in (0,25,50,75):
            if len({r["scenario_id"] for r in rows if r["target_mask_pct"]==level})!=10:
                raise ValueError("Unexpected mask strata")
        rows.sort(key=lambda r:(r["scenario_id"],METHODS.index(r["method"])))
        (a.output/f"budget-{budget}.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        summary={"n":40,"item_budget":budget,"overall":summarize(rows),
                 "by_mask":{str(k):summarize([r for r in rows if r["target_mask_pct"]==k]) for k in (0,25,50,75)}}
        all_results[str(budget)]=summary
    result={"configuration":common,"index_manifest_sha256":index_hash,
            "dependency_list_sha256_by_shard":dependency_hashes,
            "dependency_lists_identical":len(set(dependency_hashes.values()))==1,
            "n_scenarios":40,"n_records":720,"budgets":all_results,
            "note":"Development only; full disclosure is a diagnostic, not an equal-budget policy. Conditional adaptive precision must be paired with coverage. Wall times are descriptive."}
    (a.output/"v3_summary.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"n_records":720,"dependency_lists_identical":result["dependency_lists_identical"],"overall":{b:s["overall"] for b,s in all_results.items()}},indent=2))
if __name__=="__main__":
    main()
