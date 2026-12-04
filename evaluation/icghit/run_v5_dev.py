"""Development-only expanded-corpus SBERT + CFAC v5 comparison.

The original index is read-only. All additions have deterministic raw-row
provenance and exactly the requirement sets from the expansion oracle.
Only metrics, IDs, traces and hashes are exported; no recipe prose.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import statistics
import subprocess
from pathlib import Path
from functools import lru_cache
from importlib.metadata import version

import numpy as np
from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v2 import Session
from dapuria.cfac_v5 import METHODS,evaluate,RATES,SEED,OPEN_CAP
from dapuria.recipe_service import RecipeService
from dapuria.recipe_data import recipe_ingredients,recipe_title
from dapuria.retrieval import add_query_prefix
from dapuria.reranking import minmax_normalize
from dapuria.selection import _title_words
from corpus_expansion_oracle import FILE,MatchIndex,key,order_key,sha

def build_rows(original,raw_rows):
    """Pick the first source row per eligible requirement set."""
    seen={key(r["ingredient_names"]) for r in original}
    additions={}
    for i,raw in enumerate(raw_rows):
        names=raw["ingredients"]
        if not isinstance(names,list) or not names or not all(isinstance(x,str) for x in names):
            continue
        names=key(recipe_ingredients(names))
        if not 2<=len(names)<=40 or not all(len(n)<=100 and re.search(r"[a-zA-Z]",n) for n in names):
            continue
        if names in seen or names in additions:
            continue
        title=recipe_title(raw.get("title") or "")
        additions[names]={"id":f"raw_{i:06d}","title":title,"ingredient_names":list(names)}
    ordered=sorted(additions,key=lambda names:(order_key(names),names))
    return original+[additions[n] for n in ordered]

def requirements_hash(rows):
    return hashlib.sha256("".join(order_key(tuple(r["ingredient_names"])) for r in rows).encode()).hexdigest()

class ExpandedIndex:
    def __init__(self,rows,embeddings,model):
        self.rows=rows
        self.embeddings=embeddings
        self.model=model
        self.names=tuple(frozenset(r["ingredient_names"]) for r in rows)
        self.title_words=tuple(_title_words(r) for r in rows)
        self.matcher=MatchIndex(self.names)
    def covered(self,name):
        return self.matcher.covered(name)
    @lru_cache(maxsize=128)
    def semantic(self,initial):
        query=self.model.encode([add_query_prefix(", ".join(initial))],
                                normalize_embeddings=True,convert_to_numpy=True)[0]
        return minmax_normalize(self.embeddings @ np.asarray(query,dtype=np.float32))
    def session(self,initial,*,candidate_cap=8):
        initial=tuple(dict.fromkeys(initial))
        # v3 searches all rows; the session passed to full_session only
        # supplies the initial semantic scores.
        return Session(self,initial,(),self.semantic(initial),candidate_cap)

def summarize(rows):
    fields=("actual_success5","confirmed_success5","actual_precision5","confirmed_precision5","adaptive_coverage",
            "adaptive_returned","turns","items_asked","disclosed_count","seconds","state_evaluations",
            "open_prompts","volunteered_count","effort_units",
            "returned_count","no_result")
    result={}
    for m in METHODS:
        group=[r for r in rows if r["method"]==m]
        if not group:
            raise ValueError("Missing method")
        d={k:statistics.fmean(r[k] for r in group) for k in fields}
        total=sum(r["adaptive_returned"] for r in group)
        d["adaptive_precision_conditional"]=sum(r["adaptive_correct"] for r in group)/total if total else None
        result[m]=d
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("oracle_summary",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    import pyarrow.parquet as pq
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    if sha(a.manifest)!=frozen["dev_manifest_sha256"]:
        raise ValueError("Only frozen development scenarios permitted")
    data=[json.loads(l) for l in a.manifest.read_text().splitlines()]
    if len(data)!=40 or len({s["scenario_id"] for s in data})!=40 or any(not s["scenario_id"].startswith("dev-") for s in data):
        raise ValueError("Unexpected development manifest")
    oracle=json.loads(a.oracle_summary.read_text())
    if oracle["dev_manifest_sha256"]!=frozen["dev_manifest_sha256"] or oracle["original_corpus_sha256"]!=frozen["corpus_sha256"]:
        raise ValueError("Oracle input mismatch")
    root=Path(__file__).resolve().parents[2]
    source=root/FILE
    if sha(source)!=oracle["source_sha256"]:
        raise ValueError("Raw dataset mismatch")
    service=RecipeService()
    h=service.healthcheck()
    if h["document_count"]!=5000 or h["model_name"]!="LazarusNLP/all-indo-e5-small-v4" or sha(service.settings.corpus_path)!=frozen["corpus_sha256"]:
        raise ValueError("Original backend changed")
    if {k:version(k) for k in frozen["dependencies"]}!=frozen["dependencies"]:
        raise ValueError("Core dependencies changed")
    raw_index=service.retriever.collection.get(include=["metadatas","embeddings"])
    docs=sorted(zip(raw_index["ids"],raw_index["metadatas"],raw_index["embeddings"]),key=lambda d:str(d[0]))
    original=[]
    for i,meta,_ in docs:
        names=meta["ingredient_names"]
        if isinstance(names,str):
            names=json.loads(names)
        original.append({"id":str(i),"title":recipe_title(meta.get("title","")),
                         "ingredient_names":recipe_ingredients(names)})
    original_vectors=np.asarray([v for _,_,v in docs],dtype=np.float32)
    parquet=pq.ParquetFile(source)
    def raw_rows():
        for batch in parquet.iter_batches(batch_size=1024,columns=["ingredients","title"]):
            yield from batch.to_pylist()
    rows=build_rows(original,raw_rows())
    if len(rows)!=66394 or len({r["id"] for r in rows})!=len(rows):
        raise ValueError("Unexpected expanded index count")
    if requirements_hash(rows)!=oracle["results"]["66394"]["requirement_sequence_sha256"]:
        raise ValueError("Expanded requirement sequence differs from oracle")
    model=service.retriever.model
    print(f"Encoding {len(rows)-len(original)} additional recipes",flush=True)
    vectors=np.empty((len(rows),original_vectors.shape[1]),dtype=np.float32)
    vectors[:len(original)]=original_vectors
    for start in range(len(original),len(rows),512):
        end=min(start+512,len(rows))
        texts=["passage: "+r["title"]+". "+", ".join(r["ingredient_names"]) for r in rows[start:end]]
        vectors[start:end]=model.encode(texts,batch_size=64,normalize_embeddings=True,
                                       convert_to_numpy=True,show_progress_bar=False)
        if (start-len(original))%5120==0 or end==len(rows):
            print(f"Encoded {end}/{len(rows)}",flush=True)
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors,axis=1),1,atol=.005):
        raise ValueError("Invalid embeddings")
    index=ExpandedIndex(rows,vectors,model)
    a.output.mkdir(parents=True,exist_ok=False)
    results=[]
    with (a.output/"v5_rows.jsonl").open("x") as out:
        for i,s in enumerate(data,1):
            scenario=Scenario(s["scenario_id"],tuple(s["initial"]),tuple(s["actual"]))
            for m in METHODS:
                print(f"START {s['scenario_id']} {m}",flush=True)
                r=evaluate(index,scenario,m,item_budget=15)
                asked=[q["ingredient"] for batch in r["trace"] for q in batch]
                if len(asked)!=len(set(asked)) or len(asked)!=r["items_asked"] or len(asked)>15 or any(len(b)>4 for b in r["trace"]):
                    raise ValueError("Budget invariant")
                reply=r["open_reply"]
                if len(reply)!=len(set(reply)) or set(reply)&set(asked) or not set(reply)<=set(s["actual"])-set(s["initial"]):
                    raise ValueError("Invalid volunteered names")
                if r["volunteered_count"]!=len(reply) or len(reply)>OPEN_CAP or r["open_prompts"] not in (0,1):
                    raise ValueError("Open reply invariant")
                if r["effort_units"]!=len(asked)+r["open_prompts"]+len(reply) or r["effort_units"]>15:
                    raise ValueError("Total effort invariant")
                if r["turns"]!=len(r["trace"])+r["open_prompts"]:
                    raise ValueError("Turn accounting invariant")
                if not 0<=r["confirmed_success5"]<=r["actual_success5"]<=1:
                    raise ValueError("Feasibility invariant")
                r["target_mask_pct"]=s["target_mask_pct"]
                r["confirmed_precision5"]=r["adaptive_returned"]/5
                results.append(r)
                out.write(json.dumps(r,ensure_ascii=False)+"\n")
                out.flush()
                print(f"END {s['scenario_id']} {m}: {r['seconds']:.3f}s",flush=True)
            print(f"Completed {i}/40",flush=True)
    if len(results)!=40*len(METHODS) or len({(r["scenario_id"],r["method"]) for r in results})!=40*len(METHODS):
        raise ValueError("Incomplete evaluation")
    summary={"n":40,"corpus_size":len(rows),"item_budget":15,"batch_width":4,"prior":.5,
        "manifest_sha256":frozen["dev_manifest_sha256"],"original_corpus_sha256":frozen["corpus_sha256"],
        "source_sha256":oracle["source_sha256"],"requirement_sequence_sha256":requirements_hash(rows),
        "embedding_sha256":hashlib.sha256(vectors.tobytes()).hexdigest(),
        "embedding_model":h["model_name"],"git_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "methods":METHODS,"target_shortlist":128,"open_reply_rates_pct":RATES,"open_reply_seed":SEED,"open_reply_cap":OPEN_CAP,
        "effort_rule":"closed names + open prompts + volunteered names; full disclosure excluded from budget comparison",
        "oracle_valid_bounds":oracle["results"]["66394"]["overall"]["actual_valid_count"],
        "overall":summarize(results),"by_mask":{str(k):summarize([r for r in results if r["target_mask_pct"]==k]) for k in (0,25,50,75)},
        "note":"Exploratory v5 development, not final test. Open replies are simulated independent recall at 25/50/75%, capped at four names; no human behavior calibration. All active methods use the same maximum effort budget. Full disclosure is oracle only. No human relevance or cookability labels."}
    (a.output/"v5_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="by_mask"},indent=2))
if __name__=="__main__":
    main()
