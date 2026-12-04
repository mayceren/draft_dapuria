"""Ingredient-only corpus expansion diagnostic, development set only.

No recipe prose or expanded corpus is written to artifacts. Source revision,
file hash, cleaning counts and normalized requirement-set hashes are recorded.
"""
from __future__ import annotations
import argparse
import ast
import subprocess
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from importlib.metadata import version

from dapuria.config import Settings
from dapuria.recipe_data import recipe_ingredients
from dapuria.preprocessing import ingredient_matches, clean_name

SIZES=(5000,20000,50000,66394)
SOURCE="junwatu/indonesian-recipes"
FILE="data/raw/dataset_resep.parquet"

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def key(names):
    # Explicit matcher sugar equivalence; keep other names as normalized.
    return tuple(sorted({"gula" if n=="gula pasir" else n for n in names if n}))

def order_key(names):
    return hashlib.sha256(json.dumps(names,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def expand(original, external, sizes=SIZES):
    """Preserve all original records; reject identical requirement sets among additions.
    Hash-order sampling is independent of all pantry scenarios and results.
    """
    seen={key(x) for x in original}
    additions=set()
    counts=Counter()
    for raw in external:
        counts["rows_seen"]+=1
        if not isinstance(raw,list) or not raw or not all(isinstance(x,str) for x in raw):
            counts["invalid"]+=1
            continue
        names=key(recipe_ingredients(raw))
        if not 2<=len(names)<=40 or not all(len(n)<=100 and re.search(r"[a-zA-Z]",n) for n in names):
            counts["filtered"]+=1
            continue
        if names in seen or names in additions:
            counts["duplicate_requirements"]+=1
            continue
        additions.add(names)
        counts["accepted_unique"]+=1
    ordered=sorted(additions,key=lambda names:(order_key(names),names))
    return {size:list(original)+ordered[:max(0,size-len(original))] for size in sizes},dict(counts)

def tokens(name):
    # ingredient_matches first cleans names and aliases sugar; matches
    # require equality or whole-phrase containment, so a common token
    # is necessary. Punctuation-only names are handled conservatively.
    n=clean_name(name)
    n="gula pasir" if n=="gula" else n
    return set(re.findall(r"\w+",n))

class MatchIndex:
    def __init__(self,rows):
        self.vocab=set().union(*(set(r) for r in rows))
        self.postings=defaultdict(set)
        self.unusual=set()
        for n in self.vocab:
            t=tokens(n)
            if not t:
                self.unusual.add(n)
            for w in t:
                self.postings[w].add(n)
        self.cache={}
    def covered(self,name):
        if name not in self.cache:
            t=tokens(name)
            candidates=set(self.unusual)
            if not t:
                candidates=self.vocab
            else:
                for w in t:
                    candidates.update(self.postings[w])
            self.cache[name]=frozenset(n for n in candidates if ingredient_matches(name,n))
        return self.cache[name]

def counts(rows,available,index):
    coverage=[index.covered(n) for n in available]
    covered=frozenset().union(*coverage)
    raw=valid=0
    for names in rows:
        if not names or not set(names)<=covered:
            continue
        raw+=1
        if sum(bool(set(names)&c) for c in coverage)>=min(2,len(available)):
            valid+=1
    return raw,valid

def summarize(rows,field):
    vals=[r[field] for r in rows]
    return {"n":len(vals),"success5_upper":statistics.fmean(v>0 for v in vals),
            "precision5_upper":statistics.fmean(min(v,5)/5 for v in vals),
            "mean_feasible_count":statistics.fmean(vals),
            "zero_feasible":sum(v==0 for v in vals),
            "at_least_four":sum(v>=4 for v in vals),
            "at_least_five":sum(v>=5 for v in vals)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    frozen=json.loads((Path(__file__).parent/"FROZEN.json").read_text())
    if sha(a.manifest)!=frozen["dev_manifest_sha256"]:
        raise ValueError("Only frozen development manifest permitted")
    scenarios=[json.loads(l) for l in a.manifest.read_text().splitlines()]
    if len(scenarios)!=40 or len({s["scenario_id"] for s in scenarios})!=40 or any(not s["scenario_id"].startswith("dev-") for s in scenarios):
        raise ValueError("Expected original 40 dev scenarios")
    settings=Settings()
    if sha(settings.corpus_path)!=frozen["corpus_sha256"]:
        raise ValueError("Original corpus changed")
    import chromadb
    import pyarrow.parquet as pq
    client=chromadb.PersistentClient(path=str(settings.chroma_dir))
    collection=client.get_collection(settings.collection_name)
    docs=collection.get(include=["metadatas"])
    if len(docs["ids"])!=5000 or len(set(docs["ids"]))!=5000:
        raise ValueError("Original index must have 5000 recipes")
    original=[]
    for _,meta in sorted(zip(docs["ids"],docs["metadatas"])):
        names=meta["ingredient_names"]
        if isinstance(names,str):
            names=json.loads(names)
        # Match original oracle normalization, including original name labels.
        original.append(tuple(recipe_ingredients(names)))
    root=Path(__file__).resolve().parents[2]
    source=root/FILE
    revision=subprocess.check_output(["git","rev-parse",f"HEAD:{FILE}"],cwd=root,text=True).strip()
    if revision!="4c4acc4e095df6604b0e4182aa21ca2168b598dc":
        raise ValueError("Unexpected raw dataset blob")
    if not source.is_file():
        raise ValueError("Repository raw dataset missing")
    parquet=pq.ParquetFile(source)
    columns=parquet.schema_arrow.names
    print(json.dumps({"raw_schema":str(parquet.schema_arrow),"source_rows":parquet.metadata.num_rows}),flush=True)
    column=next((c for c in ("ingredients","ingredient_names","Ingredients","bahan") if c in columns),None)
    if column is None:
        raise ValueError(f"Missing recognized ingredients column: {columns}")
    def external():
        for batch in parquet.iter_batches(batch_size=1024,columns=[column]):
            for value in batch.column(0).to_pylist():
                if isinstance(value,str):
                    # Serialized lists only; never guess delimiter or split prose.
                    try:
                        value=json.loads(value)
                    except (ValueError,TypeError):
                        try:
                            value=ast.literal_eval(value)
                        except (ValueError,SyntaxError):
                            value=None
                yield value
    corpora,cleaning=expand(original,external())
    if cleaning.get("accepted_unique",0)==0:
        raise ValueError(f"No valid additional ingredient lists: {cleaning}")
    if len(corpora[max(SIZES)])!=66394:
        raise ValueError("Expected all 61,394 verified additions")
    index=MatchIndex(corpora[max(SIZES)])
    print(json.dumps({"revision":revision,"source_rows":parquet.metadata.num_rows,
                      "cleaning":cleaning,"actual_sizes":{s:len(r) for s,r in corpora.items()}},indent=2),flush=True)
    a.output.mkdir(parents=True,exist_ok=False)
    all_results={}
    for size,rows in corpora.items():
        results=[]
        for s in scenarios:
            raw,valid=counts(rows,s["actual"],index)
            initial_raw,initial_valid=counts(rows,s["initial"],index)
            results.append({"scenario_id":s["scenario_id"],"target_mask_pct":s["target_mask_pct"],
                            "actual_raw_count":raw,"actual_valid_count":valid,
                            "initial_raw_count":initial_raw,"initial_valid_count":initial_valid})
        overall={field:summarize(results,field) for field in ("actual_raw_count","actual_valid_count","initial_raw_count","initial_valid_count")}
        if size==5000 and (overall["actual_raw_count"]["success5_upper"]!=.75 or abs(overall["actual_raw_count"]["precision5_upper"]-.285)>1e-10):
            raise ValueError(f"Original oracle baseline mismatch: {overall}")
        all_results[str(size)]={"requested_size":size,"actual_size":len(rows),"overall":overall,
            "requirement_sequence_sha256":hashlib.sha256("".join(order_key(tuple(r)) for r in rows).encode()).hexdigest(),
            "by_mask":{str(k):{field:summarize([r for r in results if r["target_mask_pct"]==k],field)
                               for field in ("actual_raw_count","actual_valid_count","initial_raw_count","initial_valid_count")} for k in (0,25,50,75)}}
        (a.output/f"counts-{size}.jsonl").write_text("".join(json.dumps(r)+"\n" for r in results))
        print(json.dumps({"size":size,"actual_size":len(rows),"overall":overall},indent=2),flush=True)
    summary={"source":SOURCE,"source_revision":revision,"source_revision_kind":"git_blob","source_path":FILE,"ingredient_column":column,
             "source_sha256":sha(source),"source_rows":parquet.metadata.num_rows,
             "license_note":"research-use-as-is; underlying recipe rights not granted. Ingredient-name-only diagnostic, no recipe text redistributed.",
             "dev_manifest_sha256":frozen["dev_manifest_sha256"],"original_corpus_sha256":frozen["corpus_sha256"],
             "cleaning":cleaning,"results":all_results,
             "dependencies":{k:version(k) for k in ("chromadb","pyarrow")},
             "note":"Full-information upper bounds before title diversity; initial bounds use only supplied names. No retrieval or human relevance claims."}
    (a.output/"expansion_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print("Completed all corpus sizes.",flush=True)
if __name__=="__main__":
    main()
