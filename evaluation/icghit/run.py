"""Run a frozen JSONL manifest against the actual Dapuria backend.
Usage: python evaluation/icghit/run.py manifest.jsonl output.jsonl --budget 2
"""
import argparse
import hashlib
import json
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
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    raw = args.manifest.read_bytes()
    scenarios = [Scenario(r["scenario_id"], tuple(r["initial"]), tuple(r["actual"]))
                 for r in map(json.loads, raw.decode("utf-8").splitlines())]
    if not scenarios or len({s.scenario_id for s in scenarios}) != len(scenarios):
        raise ValueError("Manifest must contain unique nonempty scenario IDs")
    service = RecipeService()
    metadata = {"manifest_sha256": hashlib.sha256(raw).hexdigest(),
                "healthcheck": service.healthcheck(), "budget": args.budget,
                "cost": args.cost, "prior": args.prior, "seed": args.seed}
    with args.output.open("x", encoding="utf-8") as stream:
        for s in scenarios:
            for method in METHODS:
                result = evaluate(service, s, method, budget=args.budget, cost=args.cost,
                                  prior=args.prior, seed=args.seed)
                stream.write(json.dumps({**metadata, **result}, ensure_ascii=False)+"\n")
                stream.flush()

if __name__ == "__main__":
    main()
