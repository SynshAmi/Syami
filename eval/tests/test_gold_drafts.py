"""Regression tests for the gold-drafting aid (S3a milestone 4)."""
import pytest

from syami_eval.corpus import plan_corpus
from syami_eval.gold_drafts import draft

DOCS = {d.doc_id: d for d in plan_corpus()}


def doc(topic, fmt=None, profile=None):
    return next(d for d in DOCS.values() if d.topic == topic and d.copy_of is None
                and (fmt is None or d.format == fmt) and (profile is None or d.date_profile == profile))


def plan(query, stratum, target):
    return draft(query, {"request_id": "R9999", "stratum": stratum}, target, "m", target.split)


def types(record):
    return [(c["value"], c["enforcement"]) for c in record.constraints if c["field"] == "type"]


def test_restrictive_wording_before_or_after_is_hard():
    assert types(plan("only Word documents about raft", "explicit_restrictive", doc("raft_consensus", "docx"))) == \
        [([".docx", ".doc"], "hard")]
    assert types(plan("kalman noise covariances, docx only", "explicit_restrictive", doc("kalman_filters", "docx"))) == \
        [([".docx", ".doc"], "hard")]


def test_same_type_mentioned_twice_is_one_constraint():
    record = plan("PowerPoint presentation on sourdough", "plain_explicit", doc("baking", "pptx"))
    assert types(record) == [([".pptx", ".ppt"], "strict_preferred")]


def test_topic_name_type_words_are_ambiguities_not_constraints():
    record = plan("word embeddings fastText misspelled words", "ambiguous", doc("word_embeddings"))
    assert types(record) == [] and [a["span"] for a in record.ambiguities] == ["word"]
    record = plan("text classification presentation on spam", "descriptive", doc("text_classification", "pptx"))
    assert types(record) == [([".pptx", ".ppt"], "strict_preferred")]
    assert [a["span"] for a in record.ambiguities] == ["text"]


def test_topic_format_word_is_topical_unless_framed_as_the_file():
    record = plan("slides about PDF table extraction and OCR", "descriptive", doc("pdf_parsing", "pptx"))
    assert types(record) == [([".pptx", ".ppt"], "strict_preferred")] and [a["span"] for a in record.ambiguities] == ["pdf"]
    record = plan("PDF parsing tables, saved as a pdf", "plain_explicit", doc("pdf_parsing", "pdf"))
    assert ([".pdf"], "strict_preferred") in types(record)


def test_singular_slide_is_content():
    record = plan("rehearsing aloud one idea per slide", "paraphrase", doc("presentation_skills"))
    assert types(record) == [] and "slide" in record.topic_tokens


def test_hedged_type_is_soft():
    assert types(plan("tax checklist, I think it was a PDF", "hedged", doc("taxes", "pdf"))) == [([".pdf"], "soft")]


def test_negated_and_unsupported_operator_types_stay_text():
    record = plan("rrf hybrid fusion, not the pdf", "out_of_scope", doc("rank_fusion"))
    assert types(record) == [] and record.out_of_scope and "pdf" in record.topic_tokens
    record = plan("positional encodings filetype:pdf", "explicit_restrictive", doc("transformers", "pdf"))
    assert types(record) == [] and record.stratum == "out_of_scope" and "filetype" in record.topic_tokens


def test_last_week_and_clarification():
    divergent = doc("raft_consensus", profile="modified_previous_week_created_long_ago")
    record = plan("raft notes from last week", "clarification_needed", divergent)
    [date] = [c for c in record.constraints if c["field"] == "created"]
    assert date["value"] == ["2026-11-16", "2026-11-22"] and record.clarification_expected
    same_period = doc("raft_consensus", profile="created_previous_week")
    assert not plan("raft notes from last week", "clarification_needed", same_period).clarification_expected


def test_stated_field_is_not_a_clarification():
    record = plan("raft notes edited last week", "clarification_needed",
                  doc("raft_consensus", profile="modified_previous_week_created_long_ago"))
    assert [c["field"] for c in record.constraints] == ["modified"] and not record.clarification_expected
    assert record.stratum == "temporal"


def test_least_recently_used_is_topic_not_time():
    record = plan("evicting least recently used pages", "paraphrase", doc("paging"))
    assert "recently" in record.topic_tokens and not any("vague" in r for r in record.review_reasons)


def test_folder_and_quotes():
    target = doc("taxes")
    record = plan(f'tax refund checklist in {target.folder.split("/")[-1]} folder', "folder", target)
    assert [c["field"] for c in record.constraints] == ["folder"]
    record = plan(f'"{target.phrase}"', "quotes_identity", target)
    assert record.quoted_phrases == [target.phrase] and record.topic_tokens == []
