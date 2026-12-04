"""Ensure deterministic source-row mapping reproduces expansion requirements."""
import sys
from pathlib import Path
from dapuria.recipe_data import recipe_ingredients

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"evaluation/icghit"))
from run_expanded_cfac_dev import build_rows,requirements_hash
from corpus_expansion_oracle import expand,order_key
import hashlib

def test_expanded_rows_preserve_oracle_order_and_provenance():
    original=[{"id":"recipe_00000","title":"Nasi","ingredient_names":["nasi","garam"]}]
    raw=[{"title":"Nasi lain","ingredients":["nasi","garam"]},
         {"title":"Telur gula","ingredients":["telur","gula pasir"]},
         {"title":"Duplikat","ingredients":["gula","telur"]},
         {"title":"Tahu rebus","ingredients":["tahu","air"]},
         {"title":"Tidak valid","ingredients":None}]
    result=build_rows(original,raw)
    expected,_=expand([tuple(original[0]["ingredient_names"])],[r["ingredients"] for r in raw],sizes=(3,))
    assert [tuple(r["ingredient_names"]) for r in result]==expected[3]
    assert {r["id"] for r in result}=={"recipe_00000","raw_000001","raw_000003"}
    assert requirements_hash(result)==hashlib.sha256("".join(order_key(r) for r in expected[3]).encode()).hexdigest()
