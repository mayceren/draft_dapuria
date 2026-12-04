"""Synthetic checks for the oracle diagnostic, not empirical results."""
import importlib.util
from pathlib import Path

def load():
    path=Path(__file__).resolve().parents[1]/"evaluation/icghit/oracle_diagnostic.py"
    spec=importlib.util.spec_from_file_location("oracle_diagnostic",path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

oracle=load()

def test_corpus_bound_excludes_empty_and_missing_recipes():
    rows=[
        {"ingredient_names":["nasi","garam"]},
        {"ingredient_names":["nasi"]},
        {"ingredient_names":["nasi","minyak goreng"]},
        {"ingredient_names":[]},
    ]
    assert oracle.corpus_counts(rows,["nasi","garam"])==(2,1)

def test_corpus_bound_respects_exclusions():
    rows=[{"ingredient_names":["nasi","garam"]}]
    assert oracle.corpus_counts(rows,["nasi","garam"],["garam"])==(1,0)
