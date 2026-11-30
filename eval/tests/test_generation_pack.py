import json
from collections import Counter
from math import ceil

from syami_eval.corpus import plan_corpus
from syami_eval.generation_pack import (
    ALLOCATION,
    MODELS,
    OVERGENERATION,
    build_requests,
    validate_generated,
    word_overlap,
    write_pack,
)


def test_requests_cover_the_allocation_with_overgeneration():
    requests, index = build_requests()
    counts = Counter((i["stratum"], i["split"]) for i in index)
    for stratum, (dev, test) in ALLOCATION.items():
        assert counts[(stratum, "dev")] == ceil(dev * OVERGENERATION / MODELS)
        assert counts[(stratum, "test")] == ceil(test * OVERGENERATION / MODELS)
    # Every stratum minimum is reachable after review removals.
    for stratum, (dev, test) in ALLOCATION.items():
        assert counts[(stratum, "test")] * MODELS >= test
    assert len(requests) == len(index) == len({r["request_id"] for r in requests})


def test_requests_never_reveal_targets_or_splits():
    requests, _ = build_requests()
    import re

    for request in requests:
        assert set(request) == {"request_id", "stratum", "guidance", "file"}
        assert not {"doc_id", "split", "target"} & set(request["file"])
        assert not re.search(r"\bt\d{2}_d\d{2}\b", json.dumps(request))  # no document ids


def test_targets_respect_the_split_and_eligibility():
    docs = {d.doc_id: d for d in plan_corpus()}
    _, index = build_requests()
    for item in index:
        doc = docs[item["target"]]
        assert doc.split == item["split"] and doc.copy_of is None
        if item["stratum"] == "descriptive":
            assert doc.format == "pptx"
        if item["stratum"] == "quotes_identity":
            assert doc.content_twin_of is None


def test_pure_topical_requests_carry_no_metadata():
    requests, _ = build_requests()
    for request in requests:
        if request["stratum"] == "pure_topical":
            assert set(request["file"]) == {"about"}


def test_pack_and_validator_round_trip(tmp_path):
    summary = write_pack(tmp_path / "pack")
    assert summary["requests"] > 0
    requests, _ = build_requests()
    generated = tmp_path / "generated"
    generated.mkdir()
    for model in ("modela", "modelb"):
        lines = [json.dumps({"request_id": r["request_id"], "query": f"query for {r['request_id']}"})
                 for r in requests]
        (generated / f"{model}_batch_01.jsonl").write_text("\n".join(lines), encoding="utf-8")
    assert validate_generated(tmp_path / "pack", generated)["problems"] == []

    (generated / "modelb_batch_01.jsonl").write_text(lines[0] + "\n" + lines[0], encoding="utf-8")
    problems = validate_generated(tmp_path / "pack", generated)["problems"]
    assert any("duplicate" in p for p in problems) and any("unanswered" in p for p in problems)


def test_word_overlap():
    assert word_overlap("kalman filter notes", "The Kalman filter estimates state.") == 2 / 3
    assert word_overlap("a b", "anything") == 0.0
