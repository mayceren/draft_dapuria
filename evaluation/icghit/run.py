"""Run a frozen JSONL manifest against the actual Dapuria backend.
Usage: python evaluation/icghit/run.py manifest.jsonl output.jsonl --budget 2
"""
import argparse
import hashlib
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from dapuria.cfac_experiment import METHODS, Scenario, evaluate
from dapuria.recipe_service import RecipeService

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--budget", type=int, default=2)
    parser.add_argument("--cost", type=float, default=0.05)
    parser.add_argument("--prior", type=float, default=0.5)
    parser.add_argument("--utility", choices=("binary","reciprocal"), default="binary")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    args = parser.parse_args()
    raw = args.manifest.read_bytes()
    scenarios = [Scenario(r["scenario_id"], tuple(r["initial"]), tuple(r["actual"]))
                 for r in map(json.loads, raw.decode("utf-8").splitlines())]
    if not scenarios or len({s.scenario_id for s in scenarios}) != len(scenarios):
        raise ValueError("Manifest must contain unique nonempty scenario IDs")
    if args.budget < 0 or not 0 <= args.prior <= 1 or not 0 <= args.cost <= 1:
        raise ValueError("Invalid budget, prior or cost")
    if args.shard_count < 1 or not 0 <= args.shard_index < args.shard_count:
        raise ValueError("Invalid shard configuration")
    scenarios = scenarios[args.shard_index::args.shard_count]
    if not scenarios:
        raise ValueError("Empty shard")
    service = RecipeService()
    config = service.healthcheck()
    expected = {"top_k_sbert": 50, "max_keyword_extra": 20,
                "semantic_weight": 0.9, "ingredient_weight": 0.1, "top_n": 5}
    if config["config"] != expected or config["document_count"] != 5000 or config["model_name"] != "LazarusNLP/all-indo-e5-small-v4":
        raise RuntimeError(f"Backend differs from frozen configuration: {config}")
    corpus_hash = hashlib.sha256(service.settings.corpus_path.read_bytes()).hexdigest()
    commit = subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip()
    metadata = {"manifest_sha256": hashlib.sha256(raw).hexdigest(),
                "healthcheck": config, "budget": args.budget,
                "corpus_sha256": corpus_hash, "git_commit": commit,
                "python": sys.version, "dependencies": {n:version(n) for n in ("numpy","chromadb","sentence-transformers")},
                "cost": args.cost, "prior": args.prior, "seed": args.seed,
                "utility": args.utility, "shard_count": args.shard_count,
                "shard_index": args.shard_index}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        for index, s in enumerate(scenarios, 1):
            scenario_seed = int.from_bytes(hashlib.sha256(f"{args.seed}:{s.scenario_id}".encode()).digest()[:8], "big")
            for method in METHODS:
                result = evaluate(service, s, method, budget=args.budget, cost=args.cost,
                                  prior=args.prior, seed=scenario_seed, utility_mode=args.utility)
                stream.write(json.dumps({**metadata, **result, "scenario_seed": scenario_seed}, ensure_ascii=False)+"\n")
                stream.flush()
            print(f"Completed {index}/{len(scenarios)}: {s.scenario_id}", flush=True)

if __name__ == "__main__":
    main()
