"""Frozen v5 final holdout runner. Uses unchanged v5 policy and index helpers."""
from __future__ import annotations
import argparse,hashlib,json,subprocess
from pathlib import Path
from importlib.metadata import version
import numpy as np
from dapuria.cfac_experiment import Scenario
from dapuria.cfac_v5 import METHODS,evaluate,OPEN_CAP
from dapuria.recipe_data import recipe_ingredients,recipe_title
from run_v5_dev import build_rows,requirements_hash,ExpandedIndex,summarize
from corpus_expansion_oracle import FILE,sha,counts
from build_v5_holdout import load_config,CONFIG

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("metadata",type=Path)
    p.add_argument("--shard",type=int,required=True)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    import pyarrow.parquet as pq
    import chromadb
    from sentence_transformers import SentenceTransformer
    from dapuria.config import Settings
    frozen=load_config()
    holdout_meta=json.loads(a.metadata.read_text())
    if holdout_meta["holdout_sha256"]!="408e721bb65bb233b48f5103264c8eb6114678f35c15d94915ecaa6dce368423" or holdout_meta["model_revision"]!="ac1d8e6328f8167079ea3b2ba078583f77a2e40a":
        raise ValueError("Retry must preserve the original frozen holdout and model revision")
    if sha(a.manifest)!=holdout_meta["holdout_sha256"] or sha(CONFIG)!=holdout_meta["frozen_config_sha256"]:
        raise ValueError("Frozen holdout or config hash mismatch")
    data=[json.loads(l) for l in a.manifest.read_text().splitlines()]
    if len(data)!=frozen["holdout_n"] or len({s["scenario_id"] for s in data})!=len(data) or any(not s["scenario_id"].startswith("v5-final-") for s in data):
        raise ValueError("Unexpected final manifest")
    if tuple(frozen["methods"])!=METHODS or not 0<=a.shard<frozen["shards"]:
        raise ValueError("Method or shard mismatch")
    data=data[a.shard::frozen["shards"]]
    root=Path(__file__).resolve().parents[2]
    source=root/FILE
    if sha(source)!=frozen["source_sha256"]:
        raise ValueError("Raw dataset mismatch")
    settings=Settings()
    if sha(settings.corpus_path)!=frozen["original_corpus_sha256"] or settings.model_name!=frozen["embedding_model"]:
        raise ValueError("Original backend changed")
    if {k:version(k) for k in frozen["dependencies"]}!=frozen["dependencies"]:
        raise ValueError("Core dependencies changed")
    client=chromadb.PersistentClient(path=str(settings.chroma_dir))
    collection=client.get_collection(settings.collection_name)
    if collection.count()!=5000:
        raise ValueError("Original index count changed")
    raw_index=collection.get(include=["metadatas","embeddings"])
    docs=sorted(zip(raw_index["ids"],raw_index["metadatas"],raw_index["embeddings"]),key=lambda d:str(d[0]))
    original=[]
    for i,recipe_meta,_ in docs:
        names=recipe_meta["ingredient_names"]
        if isinstance(names,str):
            names=json.loads(names)
        original.append({"id":str(i),"title":recipe_title(recipe_meta.get("title","")),
                         "ingredient_names":recipe_ingredients(names)})
    original_vectors=np.asarray([v for _,_,v in docs],dtype=np.float32)
    parquet=pq.ParquetFile(source)
    def raw_rows():
        for batch in parquet.iter_batches(batch_size=1024,columns=["ingredients","title"]):
            yield from batch.to_pylist()
    rows=build_rows(original,raw_rows())
    if len(rows)!=66394 or len({r["id"] for r in rows})!=len(rows):
        raise ValueError("Unexpected expanded index count")
    if requirements_hash(rows)!=frozen["requirement_sequence_sha256"]:
        raise ValueError("Expanded requirement sequence differs from oracle")
    model=SentenceTransformer(frozen["embedding_model"],revision=holdout_meta["model_revision"])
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
    with (a.output/"v5_final_rows.jsonl").open("x") as out:
        for i,s in enumerate(data,1):
            raw_count,valid_count=counts(index.names,s["actual"],index.matcher)
            scenario=Scenario(s["scenario_id"],tuple(s["initial"]),tuple(s["actual"]))
            for m in METHODS:
                print(f"START {s['scenario_id']} {m}",flush=True)
                r=evaluate(index,scenario,m,item_budget=frozen["item_budget"],batch_width=frozen["batch_width"],prior=frozen["prior"])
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
                r["source_complete"]=s["source_complete"]
                r["oracle_raw_count"]=raw_count
                r["oracle_valid_count"]=valid_count
                if r["actual_success5"]>int(valid_count>0) or r["actual_precision5"]>min(valid_count,5)/5+1e-12:
                    # Actual scoring uses feasibility only; selected relevance
                    # uses confirmed pantry, not necessarily full pantry. The
                    # raw bound is always valid; valid bound is descriptive.
                    if r["actual_success5"]>int(raw_count>0) or r["actual_precision5"]>min(raw_count,5)/5+1e-12:
                        raise ValueError("Raw oracle bound violated")
                r["confirmed_precision5"]=r["adaptive_returned"]/5
                results.append(r)
                out.write(json.dumps(r,ensure_ascii=False)+"\n")
                out.flush()
                print(f"END {s['scenario_id']} {m}: {r['seconds']:.3f}s",flush=True)
            print(f"Completed {i}/{len(data)}",flush=True)
    if len(results)!=len(data)*len(METHODS) or len({(r["scenario_id"],r["method"]) for r in results})!=len(data)*len(METHODS):
        raise ValueError("Incomplete evaluation")
    summary={"n":len(data),"shard":a.shard,"shards":frozen["shards"],
        "manifest_sha256":holdout_meta["holdout_sha256"],"frozen_config_sha256":sha(CONFIG),
        "corpus_size":len(rows),"original_corpus_sha256":frozen["original_corpus_sha256"],
        "source_sha256":sha(source),"requirement_sequence_sha256":requirements_hash(rows),
        "embedding_sha256":hashlib.sha256(vectors.tobytes()).hexdigest(),
        "embedding_model":frozen["embedding_model"],"model_revision":holdout_meta["model_revision"],
        "dependencies":{k:version(k) for k in frozen["dependencies"]},
        "git_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "methods":METHODS,"item_budget":frozen["item_budget"],"overall":summarize(results)}
    (a.output/"shard_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
