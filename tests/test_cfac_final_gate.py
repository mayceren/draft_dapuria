"""Synthetic checks for the final-test gate (no evaluation data)."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/"evaluation"/"icghit"/f"{name}.py")
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
freeze=load("freeze")
merge=load("merge_shards")

def summary(mode, success=.5, turns=1, calls=4):
    cfg={"manifest_sha256":freeze.DEV_HASH, "corpus_sha256":freeze.CORPUS_HASH,
         "git_commit":freeze.DEV_COMMIT, "budget":2,"cost":.05,"prior":.5,
         "seed":2026,"healthcheck":{},"dependencies":{},"utility":mode}
    return {"n":40,"configuration":cfg,"overall":{"cfac2":{"actual_success5":success,
         "confirmed_success5":.25,"turns":turns,"backend_calls":calls}}}

def test_selection_priorities():
    assert freeze.select(summary("binary"),summary("reciprocal",success=.55))["utility"]=="reciprocal"
    assert freeze.select(summary("binary",turns=.5),summary("reciprocal"))["utility"]=="binary"
    assert freeze.select(summary("binary"),summary("reciprocal",calls=3))["utility"]=="reciprocal"
    assert freeze.select(summary("binary"),summary("reciprocal"))["utility"]=="binary"

def test_reject_incomplete_or_mixed_development():
    s=summary("reciprocal");s["n"]=39
    with pytest.raises(ValueError): freeze.select(summary("binary"),s)
    s=summary("reciprocal");s["configuration"]["dependencies"]={"numpy":"different"}
    with pytest.raises(ValueError): freeze.select(summary("binary"),s)

def test_missing_shards_fail_closed(tmp_path):
    with pytest.raises(ValueError): merge.merge(tmp_path,tmp_path/"out")
