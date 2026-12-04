"""Freeze utility selection using only complete development summaries."""
import argparse
import json
from pathlib import Path

DEV_HASH = "291f87c28167ab7d6dcc388fdd2505c68f0360ba9a6ebf50e30cc397d7b1b773"
TEST_HASH = "ffd37dde2a6f9c2be4c6fe2a57fd9122f6bcc44b09a8561b0a1784e10aefb8e8"
DEV_COMMIT = "9a606a09025836a86ebebb9bb845a03b77b8fbba"
CORPUS_HASH = "fd427cc3d8747d3001782c5f9e327ed43142071be324317e96f0ea975bb2c780"

def select(binary, reciprocal):
    summaries = {"binary": binary, "reciprocal": reciprocal}
    keys = ("manifest_sha256", "corpus_sha256", "git_commit", "budget", "cost",
            "prior", "seed", "healthcheck", "dependencies")
    for mode, data in summaries.items():
        cfg = data["configuration"]
        if (data["n"] != 40 or cfg["manifest_sha256"] != DEV_HASH
                or cfg["corpus_sha256"] != CORPUS_HASH
                or cfg["git_commit"] != DEV_COMMIT or cfg["utility"] != mode
                or (cfg["budget"], cfg["cost"], cfg["prior"], cfg["seed"]) != (2, .05, .5, 2026)):
            raise ValueError("Unexpected development configuration: " + mode)
    if any(binary["configuration"][k] != reciprocal["configuration"][k] for k in keys):
        raise ValueError("Development variants use different environments or parameters")
    metrics = {mode: {k: data["overall"]["cfac2"][k]
                      for k in ("actual_success5", "confirmed_success5", "turns", "backend_calls")}
               for mode, data in summaries.items()}
    winner = max(metrics, key=lambda mode: (metrics[mode]["actual_success5"],
                  -metrics[mode]["turns"], -metrics[mode]["backend_calls"], mode == "binary"))
    return {"utility": winner, "budget": 2, "cost": .05, "prior": .5, "seed": 2026,
            "dev_manifest_sha256": DEV_HASH, "test_manifest_sha256": TEST_HASH,
            "corpus_sha256": CORPUS_HASH, "development_commit": DEV_COMMIT,
            "development_run_id": 47262943203, "development_n": 40,
            "development_cfac2": metrics, "dependencies": binary["configuration"]["dependencies"],
            "selection_rule": "Max actual Success@5, then min turns, then min backend calls, then binary",
            "primary_contrast": "cfac2_minus_frequency / actual_success5",
            "final_test_n": 200}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("binary_summary", type=Path)
    p.add_argument("reciprocal_summary", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    decision = select(json.loads(a.binary_summary.read_text()), json.loads(a.reciprocal_summary.read_text()))
    with a.output.open("x", encoding="utf-8") as f:
        json.dump(decision,f,indent=2)
        f.write("\n")
    print(json.dumps(decision,indent=2))
if __name__ == "__main__":
    main()
