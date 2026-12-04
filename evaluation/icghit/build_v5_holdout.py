"""Generate the new held-out pantries before any final policy is executed."""
from __future__ import annotations
import argparse,csv,json,random,subprocess
from pathlib import Path
from collections import Counter
from dapuria.config import Settings
from dapuria.main_ingredients import has_main_ingredient
from dapuria.preprocessing import parse_user_ingredients
from dapuria.recipe_data import recipe_ingredients
from dapuria.recipe_service import COMMON_STAPLES
from build_manifest import canonical,generate
from corpus_expansion_oracle import sha

ROOT=Path(__file__).resolve().parents[2]
CONFIG=Path(__file__).with_name("V5_FINAL_FROZEN.json")

def load_config():
    f=json.loads(CONFIG.read_text())
    for p,expected in f["code_blobs"].items():
        actual=subprocess.check_output(["git","hash-object",p],cwd=ROOT,text=True).strip()
        if actual!=expected:
            raise ValueError(f"Frozen code changed: {p}")
    return f

def encode(rows):
    return "".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in rows).encode()

def create_holdout(corpus,old,seed,per_mask=50):
    rng=random.Random(seed)
    excluded_ids={r["source_recipe_id"] for r in old}
    excluded_req={tuple(sorted(r["source_requirements"])) for r in old}
    # Reject exact pantry collisions across either initial or actual sets.
    seen={tuple(sorted(r[k])) for r in old for k in ("actual","initial")}
    with corpus.open(encoding="utf-8-sig",newline="") as f:
        rows=list(enumerate(csv.DictReader(f)))
    rng.shuffle(rows)
    slots=[(level,j) for level in (0,25,50,75) for j in range(per_mask)]
    rng.shuffle(slots)
    result=[]
    for level,j in slots:
        for i,row in rows:
            rid=f"recipe_{i:05d}"
            if rid in excluded_ids:
                continue
            try:
                raw=json.loads(row.get("ingredient_names") or "[]")
            except (ValueError,TypeError):
                continue
            if not isinstance(raw,list) or not all(isinstance(x,str) for x in raw):
                continue
            names=sorted(set(map(canonical,recipe_ingredients(raw))))
            if tuple(names) in excluded_req or not 4<=len(names)<=12 or {"bawang","kecap"}&set(names):
                continue
            if set(parse_user_ingredients(", ".join(names)))!=set(names):
                continue
            anchors=[x for x in names if has_main_ingredient([x])]
            if not anchors:
                continue
            anchor=rng.choice(anchors)
            complete=j%2==0
            actual=set(names)
            omitted=None
            if not complete:
                omitted=rng.choice([x for x in names if x!=anchor])
                actual.remove(omitted)
            extras=[x for x in COMMON_STAPLES if x not in actual and x!=omitted and parse_user_ingredients(x)==[x]]
            actual.update(rng.sample(extras,min(len(extras),rng.randrange(3))))
            if set(parse_user_ingredients(", ".join(sorted(actual))))!=actual:
                continue
            hide=min(len(actual)-1,(len(actual)*level+50)//100)
            initial=actual-set(rng.sample(sorted(actual-{anchor}),hide))
            if not has_main_ingredient(sorted(initial)) or set(parse_user_ingredients(", ".join(sorted(initial))))!=initial:
                continue
            akey,ikey=tuple(sorted(actual)),tuple(sorted(initial))
            if akey in seen or ikey in seen:
                continue
            seen.update((akey,ikey))
            excluded_ids.add(rid)
            excluded_req.add(tuple(names))
            result.append({"scenario_id":f"v5-final-{level:02d}-{j:03d}","initial":list(ikey),"actual":list(akey),
                "target_mask_pct":level,"actual_mask_fraction":hide/len(actual),
                "source_complete":complete,"source_requirements":names,"source_recipe_id":rid})
            break
        else:
            raise RuntimeError(f"Insufficient new scenarios for {level}/{j}")
    return sorted(result,key=lambda x:x["scenario_id"])

def validate(rows,old,config):
    if len(rows)!=config["holdout_n"] or len({r["scenario_id"] for r in rows})!=len(rows):
        raise ValueError("Invalid holdout count")
    for k in ("source_recipe_id","source_requirements"):
        def key(r):
            return tuple(r[k]) if isinstance(r[k],list) else r[k]
        new={key(r) for r in rows}
        if len(new)!=len(rows) or new & {key(r) for r in old}:
            raise ValueError(f"Source overlap: {k}")
    old_pantry={tuple(sorted(r[k])) for r in old for k in ("initial","actual")}
    used=set()
    for r in rows:
        a,i=tuple(r["actual"]),tuple(r["initial"])
        if not i or not set(i)<=set(a) or {a,i}&(old_pantry|used):
            raise ValueError("Pantry overlap or invalid state")
        used.update((a,i))
    counts=Counter((r["target_mask_pct"],r["source_complete"]) for r in rows)
    if counts!={(m,b):25 for m in config["masks"] for b in (False,True)}:
        raise ValueError("Stratum mismatch")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    a=p.parse_args()
    import hashlib
    from huggingface_hub import HfApi
    f=load_config()
    corpus=Settings().corpus_path
    if sha(corpus)!=f["original_corpus_sha256"]:
        raise ValueError("Original corpus changed")
    prior=generate(corpus,seed=f["prior_manifest_seed"],dev_per_level=10,test_per_level=50)
    for split in ("dev","test"):
        if hashlib.sha256(encode(prior[split])).hexdigest()!=f[f"prior_{split}_sha256"]:
            raise ValueError("Prior split hash mismatch")
    old=prior["dev"]+prior["test"]
    rows=create_holdout(corpus,old,f["holdout_seed"],f["per_mask"])
    validate(rows,old,f)
    a.output.mkdir(parents=True,exist_ok=False)
    manifest=a.output/"holdout.jsonl"
    manifest.write_bytes(encode(rows))
    revision=HfApi().model_info(f["embedding_model"]).sha
    if not revision or len(revision)!=40:
        raise ValueError("Could not resolve immutable model revision")
    meta={"holdout_sha256":sha(manifest),"frozen_config_sha256":sha(CONFIG),"n":len(rows),
          "excluded_prior_n":len(old),"model_revision":revision,"seed":f["holdout_seed"],
          "by_mask":{str(m):sum(r["target_mask_pct"]==m for r in rows) for m in f["masks"]},
          "source_complete":sum(r["source_complete"] for r in rows)}
    (a.output/"holdout_metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    print(json.dumps(meta,indent=2))
if __name__=="__main__":
    main()
