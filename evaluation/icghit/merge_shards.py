"""Combine ten complete shards from one frozen final-test workflow."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

METHODS = ("none","original","random","frequency","cfac1","cfac2")
def merge(root, output):
    dirs = sorted(root.glob("icghit-final-shard-*"))
    if {p.name for p in dirs} != {f"icghit-final-shard-{i}" for i in range(10)}:
        raise ValueError("Expected exactly ten shard artifacts")
    shared = ("test.jsonl","FROZEN.json","index_hashes_before.txt","dependencies.txt")
    baseline = {name:(dirs[0]/name).read_bytes() for name in shared}
    f = json.loads(baseline["FROZEN.json"])
    manifest = baseline["test.jsonl"]
    if hashlib.sha256(manifest).hexdigest() != f["test_manifest_sha256"]:
        raise ValueError("Unexpected test manifest")
    ids = [json.loads(line)["scenario_id"] for line in manifest.decode().splitlines()]
    if len(ids) != 200 or len(set(ids)) != 200:
        raise ValueError("Expected 200 distinct test scenarios")
    index = {}
    for i in range(10):
        folder = root/f"icghit-final-shard-{i}"
        if any((folder/name).read_bytes() != baseline[name] for name in shared):
            raise ValueError("Shards differ in frozen inputs or installed dependencies")
        rows = [json.loads(line) for line in (folder/"results.jsonl").read_text().splitlines()]
        expected = {(sid,m) for sid in ids[i::10] for m in METHODS}
        observed = {(r["scenario_id"],r["method"]) for r in rows}
        if observed != expected or len(rows) != len(expected):
            raise ValueError(f"Missing, unexpected, or duplicate rows in shard {i}")
        for r in rows:
            if r["shard_index"] != i or r["shard_count"] != 10:
                raise ValueError("Incorrect shard metadata")
            for k in ("utility","budget","cost","prior","seed","corpus_sha256","dependencies"):
                if r[k] != f[k]:
                    raise ValueError(f"Unexpected frozen setting: {k}")
            index[(r["scenario_id"],r["method"])] = r
    output.mkdir(parents=True,exist_ok=False)
    for name in shared:
        (output/name).write_bytes(baseline[name])
    with (output/"results.jsonl").open("x",encoding="utf-8") as out:
        for sid in ids:
            for m in METHODS:
                out.write(json.dumps(index[(sid,m)],ensure_ascii=False)+"\n")
    print(f"Combined {len(index)} records over {len(ids)} scenarios")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    merge(a.root,a.output)
if __name__=="__main__":
    main()
