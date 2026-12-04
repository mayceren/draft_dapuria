"""Development-only diagnostic: full-information backend and indexed-corpus bounds.

No final-test manifest is read. Counts use the production ingredient matcher,
not human judgments of cookability. The corpus bound ignores title diversity.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import statistics
import subprocess
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from importlib.metadata import version

from dapuria.cfac_experiment import Backend, feasible
from dapuria.preprocessing import ingredient_matches
from dapuria.recipe_data import normalize_recipe
from dapuria.recipe_service import RecipeService
from dapuria.reranking import coverage_stats
from dapuria.validation import is_relevant_enough
from dapuria.preferences import ingredient_is_excluded

def corpus_counts(rows, available, excluded=()):
    """Raw and relevance-filtered counts of fully covered indexed recipes."""
    available = tuple(available)
    @lru_cache(maxsize=None)
    def matches(user, required):
        return ingredient_matches(user, required)
    raw = valid = 0
    for row in rows:
        required = row["ingredient_names"]
        if not required or not all(any(matches(a, r) for a in available) for r in required):
            continue
        raw += 1
        if any(ingredient_is_excluded(n, excluded)
               for n in required + row.get("source_ingredient_names", [])):
            continue
        matched_user = [a for a in available if any(matches(a, r) for r in required)]
        if is_relevant_enough({"matched_user_items": matched_user}, list(available)):
            valid += 1
    return raw, valid

def evaluate(service, corpus, scenario):
    start = perf_counter()
    actual = frozenset(scenario["actual"])
    backend = Backend(service, scenario["initial"])
    result = backend.recommend(actual)
    parsed = result.get("user_ingredients", [])
    if set(parsed) != actual:
        raise ValueError(f"Oracle inventory was not preserved by parser: {scenario['scenario_id']}")
    excluded = result.get("excluded_ingredients", [])
    rows = result.get("results", [])
    selected_count = sum(feasible(r, actual) for r in rows)
    candidate_limit = service.settings.top_k_sbert + service.settings.max_keyword_extra
    ranked, ranked_parsed = service.rerank(", ".join(parsed), top_n=candidate_limit)
    if set(ranked_parsed) != actual:
        raise ValueError("Oracle pool parser changed inventory")
    pool_count, valid_pool_count = corpus_counts(ranked, parsed, excluded)
    raw_count, valid_count = corpus_counts(corpus, parsed, excluded)
    if not 0 <= selected_count <= valid_pool_count <= valid_count <= raw_count:
        raise ValueError(f"Inconsistent candidate counts: {scenario['scenario_id']}")
    return {
        "scenario_id": scenario["scenario_id"],
        "target_mask_pct": scenario["target_mask_pct"],
        "source_complete": scenario["source_complete"],
        "actual_count": len(actual),
        "hidden_count": len(actual-set(scenario["initial"])),
        "oracle_original_success5": int(selected_count > 0),
        "oracle_original_precision5": selected_count/5,
        "oracle_original_returned": len(rows),
        "oracle_original_feasible_count": selected_count,
        "pool_feasible_count": pool_count,
        "pool_valid_feasible_count": valid_pool_count,
        "pool_success_upper": int(valid_pool_count > 0),
        "pool_precision5_upper": min(valid_pool_count,5)/5,
        "corpus_feasible_count": raw_count,
        "corpus_valid_feasible_count": valid_count,
        "corpus_success_upper": int(raw_count > 0),
        "corpus_precision5_upper": min(raw_count,5)/5,
        "corpus_valid_success_upper": int(valid_count > 0),
        "corpus_valid_precision5_upper": min(valid_count,5)/5,
        "recipe_ids": [str(r["id"]) for r in rows],
        "seconds": perf_counter()-start,
    }

def summarize(rows):
    fields = ("oracle_original_success5","oracle_original_precision5",
              "pool_success_upper","pool_precision5_upper",
              "corpus_success_upper","corpus_precision5_upper",
              "corpus_valid_success_upper","corpus_valid_precision5_upper",
              "oracle_original_feasible_count","pool_valid_feasible_count",
              "corpus_feasible_count","corpus_valid_feasible_count","hidden_count")
    return {"n":len(rows), **{k:statistics.fmean(r[k] for r in rows) for k in fields},
            "corpus_zero":sum(r["corpus_feasible_count"]==0 for r in rows),
            "corpus_at_least_four":sum(r["corpus_feasible_count"]>=4 for r in rows),
            "corpus_at_least_five":sum(r["corpus_feasible_count"]>=5 for r in rows)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    raw=args.manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=frozen["dev_manifest_sha256"]:
        raise ValueError("Only original frozen development manifest is allowed")
    scenarios=[json.loads(l) for l in raw.decode("utf-8").splitlines()]
    if len(scenarios)!=40 or len({s["scenario_id"] for s in scenarios})!=40 or any(not s["scenario_id"].startswith("dev-") for s in scenarios):
        raise ValueError("Expected 40 unique development scenarios")
    service=RecipeService()
    h=service.healthcheck()
    expected={"top_k_sbert":50,"max_keyword_extra":20,"semantic_weight":.9,"ingredient_weight":.1,"top_n":5}
    if h["config"]!=expected or h["document_count"]!=5000 or h["model_name"]!="LazarusNLP/all-indo-e5-small-v4":
        raise ValueError(f"Unexpected backend: {h}")
    if hashlib.sha256(service.settings.corpus_path.read_bytes()).hexdigest()!=frozen["corpus_sha256"]:
        raise ValueError("Corpus changed")
    versions={k:version(k) for k in frozen["dependencies"]}
    if versions!=frozen["dependencies"]:
        raise ValueError(f"Core dependencies differ from final evaluation: {versions}")
    corpus=[normalize_recipe({"id":doc_id,**meta}) for doc_id,meta,_,_ in service.retriever._get_all_documents()]
    if len(corpus)!=5000 or len({r["id"] for r in corpus})!=5000:
        raise ValueError("Expected 5000 distinct indexed recipes")
    args.output.mkdir(parents=True,exist_ok=False)
    rows=[]
    with (args.output/"oracle_rows.jsonl").open("x",encoding="utf-8") as f:
        for s in scenarios:
            row=evaluate(service,corpus,s)
            rows.append(row)
            f.write(json.dumps(row,ensure_ascii=False)+"\n")
            f.flush()
            print(f"Completed {len(rows)}/40: {s['scenario_id']}",flush=True)
    summary={"overall":summarize(rows),
             "by_mask":{str(k):summarize([r for r in rows if r["target_mask_pct"]==k]) for k in (0,25,50,75)},
             "by_source_complete":{str(k):summarize([r for r in rows if r["source_complete"]==k]) for k in (True,False)},
             "manifest_sha256":hashlib.sha256(raw).hexdigest(),
             "corpus_sha256":frozen["corpus_sha256"],
             "git_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
             "healthcheck":h,"dependencies":versions,
             "note":"Full-information diagnostic, not deployable policy. Corpus bounds ignore title diversity and relevance unless explicitly labeled valid."}
    (args.output/"oracle_summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
