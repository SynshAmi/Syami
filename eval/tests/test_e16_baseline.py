from types import SimpleNamespace

from syami_eval.corpus import plan_corpus
from syami_eval.e16_baseline import choose_answer, doc_id_for, path_index, ranked_ids, retrieval_records


def _option(label, answer):
    return SimpleNamespace(label=label, answer=answer)


def _response(paths=(), questions=None):
    results = tuple(SimpleNamespace(document=SimpleNamespace(path=p) if p else None) for p in paths)
    clarification = SimpleNamespace(questions=tuple(questions)) if questions is not None else None
    return SimpleNamespace(results=results, clarification=clarification)


def test_paths_map_to_corpus_ids_case_and_separator_insensitively():
    docs = plan_corpus()
    index = path_index(r"C:\corpus", docs)
    first = docs[0]
    path = "c:/CORPUS/" + first.relpath.upper()
    assert doc_id_for(path, index) == first.doc_id
    assert doc_id_for(r"C:\elsewhere\x.pdf", index) is None


def test_ranked_ids_keep_display_order_and_drop_unknown_and_repeated():
    docs = plan_corpus()
    index = path_index(r"C:\corpus", docs)
    a, b = (r"C:\corpus" + "\\" + d.relpath.replace("/", "\\") for d in docs[:2])
    response = _response([b, r"C:\other.txt", a, b, None])
    assert ranked_ids(response, index) == [docs[1].doc_id, docs[0].doc_id]


def test_clarification_answer_follows_the_gold_date_field():
    record = {"gold_constraints": [{"field": "modified", "value": ["2026-11-01", "2026-11-07"]}]}
    question = SimpleNamespace(options=(_option("created", {7: "created"}), _option("modified", {7: "modified"})))
    assert choose_answer(_response(questions=[question]), record) == {7: "modified"}


def test_clarification_without_a_gold_match_takes_the_first_option():
    question = SimpleNamespace(options=(_option("a", {3: "created"}), _option("b", {3: "modified"})))
    assert choose_answer(_response(questions=[question]), {"gold_constraints": []}) == {3: "created"}


def test_a_question_without_options_is_unanswerable_and_no_clarification_is_none():
    assert choose_answer(_response(questions=[SimpleNamespace(options=())]), {}) is None
    assert choose_answer(_response(), {}) is None


def test_retrieval_records_derive_relevance_by_construction():
    docs = plan_corpus()
    target = docs[0]
    gold = [{"query_id": "q1", "query": "x", "stratum": "pure_topical", "target": target.doc_id,
             "reference_time": "2026-11-26T12:00:00+05:30", "constraints": []}]
    record = retrieval_records(gold, docs)[0]
    assert record["relevance"][target.doc_id] == 2
    assert all(grade in (1, 2) for grade in record["relevance"].values())
