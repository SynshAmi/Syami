"""A resource limit on reprocessing never costs an unchanged file its valid content (D-054).

The limits are real (limits.py, registry.py), lowered so small test files reach them. Three cases:
- unchanged and already indexed: the earlier extraction stays live and searchable;
- content changed: the old rows describe old bytes, so the file becomes metadata-only with the reason;
- never indexed: metadata-only with the reason, never recorded as indexed.
"""
import pytest

from syami.application.consistency import find_inconsistencies
from syami.application.documents import processing
from syami.application.documents.lifecycle import MAX_ATTEMPTS
from syami.application.documents.processing import queue_outdated
from syami.application.documents.worker import DocumentProcessingWorker
from syami.domain.document import NoIndexableText
from syami.infrastructure.documents import limits, registry
from syami.infrastructure.documents.isolation import ExtractionTimeout
from tests.integration.test_index_versions import active, env  # noqa: F401  (fixture)

LIMITS = {
    "text_limit": lambda mp: mp.setattr(registry, "MAX_EXTRACTED_CHARS", 10),
    "too_large": lambda mp: mp.setitem(limits.MAX_FILE_BYTES, "text", 10),
}


def bump_text_extractor(monkeypatch, by=1):
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", processing.EXTRACTOR_VERSIONS["text"] + by)


@pytest.mark.parametrize("limit", sorted(LIMITS))
def test_unchanged_file_keeps_its_content_when_reprocessing_hits_a_limit(env, monkeypatch, limit):
    before = env.documents()["notes.txt"]
    bump_text_extractor(monkeypatch)
    LIMITS[limit](monkeypatch)
    assert queue_outdated(env.db) == 2
    env.process()

    row = env.documents()["notes.txt"]
    assert (row["processing_status"], row["content_state"], row["content_state_reason"]) == (
        "completed", "content_indexed", limit)
    # The earlier rows are still the live ones, and still admitted by search.
    assert (row["indexed_chunk_version"], row["indexed_filename_version"], row["indexed_pipeline"]) == (
        before["indexed_chunk_version"], before["indexed_filename_version"], before["indexed_pipeline"])
    assert row["attempted_pipeline"] == processing.pipeline_version(".txt") != row["indexed_pipeline"]
    assert env.admitted("alphaword") and env.admitted("betaword")
    assert find_inconsistencies(env.db, active(env.db)) == []
    # Same bytes, same pipeline, same outcome: not queued again.
    assert queue_outdated(env.db) == 0


def test_next_extractor_version_tries_again_and_replaces_the_kept_content(env, monkeypatch):
    bump_text_extractor(monkeypatch)
    LIMITS["text_limit"](monkeypatch)
    queue_outdated(env.db)
    env.process()
    kept = env.documents()["notes.txt"]
    monkeypatch.undo()  # limit raised again
    bump_text_extractor(monkeypatch, by=2)
    assert queue_outdated(env.db) == 2
    env.process()
    row = env.documents()["notes.txt"]
    assert (row["content_state"], row["content_state_reason"]) == ("content_indexed", None)
    assert row["indexed_pipeline"] == processing.pipeline_version(".txt")
    assert row["indexed_chunk_version"] != kept["indexed_chunk_version"]
    assert env.admitted("alphaword") and find_inconsistencies(env.db, active(env.db)) == []


def test_changed_file_over_a_limit_is_metadata_only_with_its_reason(env, monkeypatch):
    (env.root / "notes.txt").write_text("rewritten gammaword text", encoding="utf-8")
    env.scan()
    assert env.documents()["notes.txt"]["content_state"] == "stale_content"
    LIMITS["text_limit"](monkeypatch)
    env.process()
    row = env.documents()["notes.txt"]
    assert (row["processing_status"], row["content_state"], row["content_state_reason"]) == (
        "completed", "metadata_only", "text_limit")
    assert row["indexed_chunk_version"] is None and row["indexed_filename_version"] is not None
    assert not env.admitted("alphaword") and not env.admitted("gammaword")
    assert find_inconsistencies(env.db, active(env.db)) == []


def test_new_file_over_a_limit_is_never_recorded_as_indexed(env, monkeypatch):
    (env.root / "fresh.txt").write_text("deltaword in a new file", encoding="utf-8")
    LIMITS["too_large"](monkeypatch)
    env.scan()
    env.process()
    row = env.documents()["fresh.txt"]
    assert (row["content_state"], row["content_state_reason"], row["indexed_chunk_version"]) == (
        "metadata_only", "too_large", None)
    assert not env.admitted("deltaword")


def test_decompression_limit_on_an_unchanged_word_file_keeps_its_content(env, monkeypatch):
    from docx import Document

    word = Document()
    word.add_paragraph("epsilonword in a word document")
    word.save(str(env.root / "report.docx"))
    env.scan()
    env.process()
    before = env.documents()["report.docx"]
    assert before["content_state"] == "content_indexed" and env.admitted("epsilonword")
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "docx", processing.EXTRACTOR_VERSIONS["docx"] + 1)
    monkeypatch.setattr(limits, "MAX_ZIP_MEMBERS", 1)
    queue_outdated(env.db)
    env.process()
    row = env.documents()["report.docx"]
    assert (row["content_state"], row["content_state_reason"]) == ("content_indexed", "decompression_limit")
    assert row["indexed_chunk_version"] == before["indexed_chunk_version"] and env.admitted("epsilonword")


def test_a_newer_extractors_content_verdict_replaces_the_earlier_rows(env, monkeypatch):
    """Not a limit: the newer extractor judges the same bytes to hold no indexable text (e.g. binary
    data an older extractor indexed as text). Its verdict is the better description of the file."""
    bump_text_extractor(monkeypatch)
    queue_outdated(env.db)
    service = env.service()

    def verdict(document_id, source_path):
        raise NoIndexableText("undecodable")

    monkeypatch.setattr(service._processors[".txt"], "process", verdict)
    DocumentProcessingWorker(processing_service=service, db_path=env.db).run(batch_size=10)
    row = env.documents()["notes.txt"]
    assert (row["content_state"], row["content_state_reason"], row["indexed_chunk_version"]) == (
        "metadata_only", "undecodable", None)
    assert not env.admitted("alphaword") and find_inconsistencies(env.db, active(env.db)) == []


def test_timeouts_on_an_unchanged_file_keep_its_content_through_every_retry(env, monkeypatch):
    bump_text_extractor(monkeypatch)
    queue_outdated(env.db)
    service = env.service()

    def hangs(document_id, source_path):
        raise ExtractionTimeout("extraction took longer than 120 s")

    service._isolated_extractor = hangs
    for _ in range(MAX_ATTEMPTS):
        DocumentProcessingWorker(processing_service=service, db_path=env.db).run(batch_size=10)
        env.set("UPDATE documents SET next_attempt_at = 0 WHERE processing_status = 'failed'")
    row = env.documents()["notes.txt"]
    assert (row["processing_status"], row["attempt_count"]) == ("failed", MAX_ATTEMPTS)
    assert row["content_state"] == "content_indexed" and env.admitted("alphaword")
    assert queue_outdated(env.db) == 0  # the current pipeline was tried: left to the retry policy
