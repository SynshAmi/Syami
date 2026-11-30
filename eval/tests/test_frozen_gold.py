"""The frozen gold set: gated loading excludes provisional and deferred records but keeps their drafts."""
from datetime import date
import json
from pathlib import Path
import shutil

import pytest

from syami_eval.frozen_gold import MANIFEST, FrozenGoldError, freeze, is_gated, load_gold

EVAL = Path(__file__).resolve().parents[1]


@pytest.fixture
def eval_copy(tmp_path):
    """A copy of the inputs and gold drafts, frozen fresh, so tests never depend on the committed manifest."""
    for sub in ("generation_pack", "data/generated_queries"):
        shutil.copytree(EVAL / sub, tmp_path / sub)
    (tmp_path / "data" / "gold").mkdir(parents=True)
    for name in ("gold_drafts.jsonl", "review_verdicts.json"):
        shutil.copy(EVAL / "data" / "gold" / name, tmp_path / "data" / "gold" / name)
    freeze(tmp_path, date(2026, 12, 1))
    return tmp_path


def test_gated_load_excludes_provisional_deferred_and_duplicates(eval_copy):
    everything = load_gold(eval_copy, gated_only=False)
    gated = load_gold(eval_copy)
    gated_ids = {r["query_id"] for r in gated}
    assert all(not r["provisional"] and r["duplicate_of"] is None for r in gated)
    deferred = next(r for r in everything if r["query_id"] == "claude-R0255")
    assert deferred["query_id"] not in gated_ids and deferred["provisional"]  # draft and reason kept
    assert any("last-opened" in reason for reason in deferred["provisional"])
    manifest = json.loads((eval_copy / "data" / "gold" / MANIFEST).read_text(encoding="utf-8"))
    excluded = {e["query_id"] for e in manifest["excluded_from_gated"]}
    assert excluded == {r["query_id"] for r in everything if r["duplicate_of"] is None and not is_gated(r)}
    assert len(gated) + len(excluded) == manifest["counts"]["kept"]


def test_owner_decided_clarifications_stay_gated(eval_copy):
    gated = {r["query_id"]: r for r in load_gold(eval_copy)}
    for query_id in ("chatgpt-R0256", "claude-R0253", "chatgpt-R0254", "claude-R0259"):
        assert gated[query_id]["clarification_expected"]


def test_any_change_after_freezing_is_refused(eval_copy):
    with pytest.raises(FrozenGoldError, match="already"):
        freeze(eval_copy, date(2026, 12, 2))
    drafts = eval_copy / "data" / "gold" / "gold_drafts.jsonl"
    drafts.write_text(drafts.read_text(encoding="utf-8").replace('"split": "test"', '"split": "dev"', 1),
                      encoding="utf-8")
    with pytest.raises(FrozenGoldError, match="gold_drafts.jsonl"):
        load_gold(eval_copy)
