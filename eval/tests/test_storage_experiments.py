"""Smoke tests for the S3b engines: same rows, same phrase candidates, filtered vector search exact."""
from syami_eval.storage_experiments import Fts5Lexical, LanceLexical, e7_scale, folded, tokens
from syami_eval.scale_data import generate_chunks_table

ROWS = [(0, 1, "The crimson bridge principle holds."), (1, 1, "Bridges are crimson at dusk."),
        (2, 2, "Running the CRIMSON-BRIDGE principle again"), (3, 3, "nothing relevant here")]


def test_both_engines_find_the_same_phrase_candidates_and_terms(tmp_path):
    lance, fts5 = LanceLexical(tmp_path / "l", ROWS), Fts5Lexical(tmp_path / "f.sqlite", ROWS)
    assert sorted(lance.phrase("crimson bridge principle", 10)) == sorted(fts5.phrase("crimson bridge principle", 10)) == [0, 2]
    assert set(lance.search(tokens("crimson bridge"), 10)) == set(fts5.search(tokens("crimson bridge"), 10)) == {1, 2}
    fts5.close()
    assert folded("Crimson-Bridge!") == "crimson bridge"


def test_e7_filters_are_exact_on_a_small_table(tmp_path):
    generate_chunks_table(tmp_path / "scale_2000", 2000)
    result = e7_scale(tmp_path, 2000, queries=3, k=10)
    for cell in result["selectivity"].values():
        assert cell["copied_columns"]["hard_satisfaction"] and cell["id_set"]["hard_satisfaction"]
        assert cell["id_set"]["recall"] == 1.0
