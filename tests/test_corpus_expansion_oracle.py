"""Unit tests for expansion sampling and exact matcher prefilter."""
import importlib.util
from pathlib import Path
from dapuria.preprocessing import ingredient_matches

path=Path(__file__).resolve().parents[1]/"evaluation/icghit/corpus_expansion_oracle.py"
spec=importlib.util.spec_from_file_location("corpus_expansion_oracle",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def test_expansion_dedup_and_order_independent():
    original=[("nasi","garam"),("nasi","garam")]
    extra=[["nasi","garam"],["telur","gula"],["gula pasir","telur"],["tahu","air"]]
    a,stats=mod.expand(original,extra,(2,3,4))
    b,_=mod.expand(original,list(reversed(extra)),(2,3,4))
    assert a==b
    assert a[2]==original
    assert len(a[4])==4
    assert a[3]==a[4][:3]
    assert stats["duplicate_requirements"]==2

def test_match_index_matches_brute_force():
    rows=[("ayam","garam"),("dada ayam","gula pasir"),
          ("kaldu ayam","tepung terigu"),("ikan teri","gula"),("merica bubuk","air")]
    index=mod.MatchIndex(rows)
    for name in ["ayam","dada ayam","kaldu","teri","terigu","gula","gula pasir","merica","merica bubuk","air"]:
        assert index.covered(name)==frozenset(n for n in index.vocab if ingredient_matches(name,n))
    for available in [("ayam","garam"),("ayam","gula"),("gula",),("air","merica bubuk")]:
        feasible=[r for r in rows if all(any(ingredient_matches(a,n) for a in available) for n in r)]
        valid=[r for r in feasible if sum(any(ingredient_matches(a,n) for n in r) for a in available)>=min(2,len(available))]
        assert mod.counts(rows,available,index)==(len(feasible),len(valid))
