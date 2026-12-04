"""Freeze new simulated pantry manifests, without running any recommendation policy.
The sampling unit is a source corpus recipe; this is recipe-conditioned simulation,
not a representative survey of real households. No APJITM manifests are read.
"""
import argparse
import csv
import hashlib
import json
import random
from pathlib import Path

from dapuria.config import Settings
from dapuria.main_ingredients import has_main_ingredient
from dapuria.preprocessing import parse_user_ingredients
from dapuria.recipe_data import recipe_ingredients
from dapuria.recipe_service import COMMON_STAPLES

LEVELS = (0, 25, 50, 75)

def canonical(name):
    # Dapuria explicitly treats these two names as equivalent.
    return "gula" if name == "gula pasir" else name

def generate(corpus, *, seed, dev_per_level, test_per_level):
    if min(dev_per_level, test_per_level) < 1:
        raise ValueError("Positive split sizes required")
    rng = random.Random(seed)
    with corpus.open(encoding="utf-8-sig", newline="") as f:
        rows = list(enumerate(csv.DictReader(f)))
    rng.shuffle(rows)
    seen_actual, seen_initial = set(), set()
    result = {"dev": [], "test": []}
    slots = [(split, level, j) for split, n in
             (("dev", dev_per_level), ("test", test_per_level))
             for level in LEVELS for j in range(n)]
    rng.shuffle(slots)
    for split, level, j in slots:
        for source_index, row in rows:
            try:
                raw = json.loads(row.get("ingredient_names") or "[]")
            except (ValueError, TypeError):
                continue
            if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
                continue
            names = sorted(set(map(canonical, recipe_ingredients(raw))))
            if not 4 <= len(names) <= 12 or {"bawang", "kecap"} & set(names):
                continue
            if set(parse_user_ingredients(", ".join(names))) != set(names):
                continue
            anchors = [x for x in names if has_main_ingredient([x])]
            if not anchors:
                continue
            anchor = rng.choice(anchors)
            # Half of each level use complete recipe-based pantries. The
            # remainder omit one non-anchor requirement before adding staples.
            complete = j % 2 == 0
            actual = set(names)
            omitted = None
            if not complete:
                omitted = rng.choice([x for x in names if x != anchor])
                actual.remove(omitted)
            extra_options = [x for x in COMMON_STAPLES
                             if x not in actual and x != omitted
                             and parse_user_ingredients(x) == [x]]
            actual.update(rng.sample(extra_options, min(len(extra_options), rng.randrange(3))))
            if set(parse_user_ingredients(", ".join(sorted(actual)))) != actual:
                continue
            hide = min(len(actual)-1, (len(actual)*level+50)//100)
            initial = actual - set(rng.sample(sorted(actual-{anchor}), hide))
            if not has_main_ingredient(sorted(initial)) or set(parse_user_ingredients(", ".join(sorted(initial)))) != initial:
                continue
            akey, ikey = tuple(sorted(actual)), tuple(sorted(initial))
            if akey in seen_actual or ikey in seen_initial:
                continue
            seen_actual.add(akey)
            seen_initial.add(ikey)
            result[split].append({"scenario_id": f"{split}-{level:02d}-{j:03d}",
                "initial": list(ikey), "actual": list(akey),
                "target_mask_pct": level, "actual_mask_fraction": hide/len(actual),
                "source_complete": complete,
                "source_requirements": names,
                "source_recipe_id": f"recipe_{source_index:05d}",
                "source_title": row.get("title_clean", "")})
            # Remove the source row across both splits. Similar recipes may
            # remain in the corpus; this is not a recipe generalization test.
            rows.remove((source_index, row))
            break
        else:
            raise RuntimeError(f"Insufficient eligible rows for {split}/{level}/{j}")
    return {k: sorted(v, key=lambda x:x["scenario_id"]) for k,v in result.items()}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("output_dir", type=Path)
    p.add_argument("--seed", type=int, default=20261204)
    p.add_argument("--dev-per-level", type=int, default=10)
    p.add_argument("--test-per-level", type=int, default=50)
    args = p.parse_args()
    corpus = Settings().corpus_path
    data = generate(corpus, seed=args.seed, dev_per_level=args.dev_per_level,
                    test_per_level=args.test_per_level)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    meta = {"seed": args.seed, "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
            "design": "recipe-conditioned simulated pantry; mixed complete/partial source",
            "splits": {}}
    for split, rows in data.items():
        raw = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True)+"\n" for row in rows).encode()
        (args.output_dir/f"{split}.jsonl").write_bytes(raw)
        meta["splits"][split] = {"n":len(rows),"sha256":hashlib.sha256(raw).hexdigest()}
    (args.output_dir/"manifest_metadata.json").write_text(json.dumps(meta, indent=2)+"\n",encoding="utf-8")
    print(json.dumps(meta, indent=2))

if __name__ == "__main__":
    main()
