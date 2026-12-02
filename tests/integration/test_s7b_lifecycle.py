"""The S7b formats (D-058) through the existing lifecycle: scan, processing, failures and limits on
reprocessing (D-050, D-054), newly supported types (D-051), rebuilds, reconciliation, isolated
extraction, Office lock-file exclusion, and offline operation."""
import pytest

from syami.application import indexing
from syami.application.consistency import find_inconsistencies
from syami.application.documents import processing
from syami.application.documents.processing import queue_outdated
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.exclusion.policy import set_default_rule_enabled
from syami.application.index_rebuild import maintain_indexes
from syami.application.index_registry import ensure_registry
from syami.application.indexing import index_directory
from syami.application.reconciliation import reconcile
from syami.domain.document import CONTENT_INDEXED_EXTENSIONS
from syami.infrastructure.documents import spreadsheets
from syami.infrastructure.documents.isolation import IsolatedExtractor
from tests import format_fixtures as F
from tests.integration.test_index_versions import Env, active, new_model  # noqa: F401  (fixture)
from tests.integration.test_offline_model import no_network  # noqa: F401  (fixture)

# One file per new format, each with a word no other file contains.
TOKENS = {
    "budget.xlsx": "xlsxtoken", "macro.xlsm": "xlsmtoken", "legacy.xls": "xlstoken", "data.csv": "csvtoken",
    "data.tsv": "tsvtoken", "sheet.ods": "odstoken", "notes.odt": "narwhalgain", "talk.odp": "quolltimeout",
    "book.epub": "tawnyquill", "word.docm": "docmtoken", "show.ppsx": "ppsxtoken", "subtitles.srt": "srttoken",
}
LOCK_FILES = ("~$dget.xlsx", "~$tes.docx", ".~lock.notes.odt#")


def write_formats(root, tmp_path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    F.write_xlsx(root / "budget.xlsx", {"S": [["header"], ["xlsxtoken row"]]})
    F.retype(F.write_xlsx(tmp_path / "base.xlsx", {"S": [["header"], ["xlsmtoken row"]]}), root / "macro.xlsm")
    F.write_xls(root / "legacy.xls", {"S": [["header"], ["xlstoken row"]]})
    F.write_csv(root / "data.csv", [["header", "value"], ["csvtoken", "1"]])
    F.write_csv(root / "data.tsv", [["header", "value"], ["tsvtoken", "2"]], delimiter="\t")
    F.write_ods(root / "sheet.ods", {"S": [["header"], ["odstoken row"]]})
    F.write_odt(root / "notes.odt")
    F.write_odp(root / "talk.odp")
    F.write_epub(root / "book.epub")
    F.retype(F.write_docx(tmp_path / "base.docx", "docmtoken body"), root / "word.docm")
    F.retype(F.write_pptx(tmp_path / "base.pptx", "ppsxtoken slide"), root / "show.ppsx")
    (root / "subtitles.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nsrttoken line\n", encoding="utf-8")
    for name in LOCK_FILES:  # Office owner files: a byte count, then the editing user's name
        (root / name).write_bytes(b"\x08Somebody" + b"\x00" * 150)


@pytest.fixture
def env(tmp_path):
    environment = Env(tmp_path / "files", tmp_path / "syami.db")
    write_formats(environment.root, tmp_path)
    ensure_registry(environment.db)
    environment.scan()
    environment.process()
    return environment


def admitted_ids(env, token, store=None) -> set[int]:
    return {int(row["document_id"]) for row in env.admitted(token, store)}


def test_every_new_format_is_indexed_and_searchable_by_its_content(env):
    documents = env.documents()
    for name, token in TOKENS.items():
        row = documents[name]
        assert (row["processing_status"], row["content_state"]) == ("completed", "content_indexed"), name
        assert row["indexed_pipeline"] == processing.pipeline_version(row["extension"])
        assert admitted_ids(env, token) == {row["id"]}, name
    assert find_inconsistencies(env.db, active(env.db)) == []


def test_office_lock_files_are_excluded_and_counted(env, tmp_path):
    assert not set(LOCK_FILES) & set(env.documents())
    report = index_directory(str(env.root), db_path=env.db, vector_store=active(env.db))
    assert report.excluded.get("office_lock_files") == len(LOCK_FILES)


def test_lock_files_indexed_while_the_rule_was_off_are_removed_when_it_is_on(env):
    set_default_rule_enabled(env.db, "office_lock_files", False)
    env.scan()
    env.process()
    documents = env.documents()
    # Before this rule an owner file was queued as a document, failed extraction and used attempts.
    lock = documents["~$tes.docx"]
    assert lock["processing_status"] == "failed" and lock["content_state"] == "metadata_only"
    assert lock["attempt_count"] == 1
    set_default_rule_enabled(env.db, "office_lock_files", True)
    env.scan()
    live = {name for name, row in env.documents().items() if row["deleted_at"] is None}
    assert not set(LOCK_FILES) & live and set(TOKENS) <= live


def test_a_real_file_named_like_a_lock_file_but_not_an_office_type_is_kept(env):
    (env.root / "~$notes.txt").write_text("tilde dollar text file", encoding="utf-8")
    env.scan()
    assert "~$notes.txt" in env.documents()


def test_a_type_recorded_before_it_had_an_extractor_is_queued_and_indexed(tmp_path, monkeypatch):
    environment = Env(tmp_path / "files", tmp_path / "syami.db")
    environment.root.mkdir()
    F.write_xlsx(environment.root / "old.xlsx", {"S": [["h"], ["oldsheettoken"]]})
    ensure_registry(environment.db)
    monkeypatch.setattr(indexing, "CONTENT_INDEXED_EXTENSIONS", CONTENT_INDEXED_EXTENSIONS - {".xlsx"})
    environment.scan()
    row = environment.documents()["old.xlsx"]
    assert (row["processing_status"], row["content_state"], row["content_hash"]) == ("unsupported", "unsupported", None)
    monkeypatch.undo()
    environment.scan()  # D-051: hashed and queued at the next scan, with no change on disk
    assert environment.documents()["old.xlsx"]["processing_status"] == "pending"
    environment.process()
    assert environment.documents()["old.xlsx"]["content_state"] == "content_indexed"
    assert admitted_ids(environment, "oldsheettoken")


def test_a_failed_reprocess_keeps_the_earlier_content(env, monkeypatch):
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "xlsx", processing.EXTRACTOR_VERSIONS["xlsx"] + 1)
    assert queue_outdated(env.db) == 2  # budget.xlsx and macro.xlsm
    service = env.service()

    def broken(*args, **kwargs):
        raise RuntimeError("new extractor bug")

    monkeypatch.setattr(service._processors[".xlsx"], "process", broken)
    DocumentProcessingWorker(processing_service=service, db_path=env.db).run(batch_size=20)
    row = env.documents()["budget.xlsx"]
    assert (row["processing_status"], row["content_state"]) == ("failed", "content_indexed")
    assert admitted_ids(env, "xlsxtoken") == {row["id"]}  # unchanged file: old rows still correct (D-050)


def test_a_cell_limit_on_reprocess_keeps_an_unchanged_files_content(env, monkeypatch):
    before = env.documents()["budget.xlsx"]
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "xlsx", processing.EXTRACTOR_VERSIONS["xlsx"] + 1)
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 1)
    queue_outdated(env.db)
    env.process()
    row = env.documents()["budget.xlsx"]
    assert (row["processing_status"], row["content_state"], row["content_state_reason"]) == (
        "completed", "content_indexed", "cell_limit")  # D-054
    assert row["indexed_chunk_version"] == before["indexed_chunk_version"]
    assert admitted_ids(env, "xlsxtoken") == {row["id"]}


def test_a_changed_file_over_the_cell_limit_becomes_metadata_only(env, monkeypatch):
    F.write_xlsx(env.root / "budget.xlsx", {"S": [["header"], ["changed xlsxtoken"], ["more"]]})
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 1)
    env.scan()
    env.process()
    row = env.documents()["budget.xlsx"]
    assert (row["content_state"], row["content_state_reason"]) == ("metadata_only", "cell_limit")
    assert admitted_ids(env, "xlsxtoken") == set()  # the old rows describe old bytes: never shown
    assert find_inconsistencies(env.db, active(env.db)) == []


def test_a_model_change_rebuild_builds_the_new_formats(env, new_model):  # noqa: F811
    assert maintain_indexes(env.db, env.service(new_model))["state"] == "switched"
    store = active(env.db)
    documents = env.documents()
    for name, token in TOKENS.items():
        assert admitted_ids(env, token, store) == {documents[name]["id"]}, name
    assert find_inconsistencies(env.db, store) == []


def test_reconciliation_requeues_a_new_format_whose_rows_went_missing(env):
    store = active(env.db)
    document_id = env.documents()["sheet.ods"]["id"]
    store.delete_document_chunks(document_id)
    assert admitted_ids(env, "odstoken") == set()
    report = reconcile(db_path=env.db, vector_store=store)
    assert report.requeued >= 1
    env.process()
    assert admitted_ids(env, "odstoken") == {document_id}
    assert find_inconsistencies(env.db, store) == []


def test_isolated_extraction_reads_every_new_format_in_the_child_process(env):
    extractor = IsolatedExtractor(timeout_seconds=60)
    try:
        for name, token in TOKENS.items():
            processed = extractor(1, str(env.root / name))
            assert token in " ".join(unit.text for unit in processed.units), name
        encrypted = F.ENCRYPTED / "password_protected.xlsx"
        from syami.domain.document import NoIndexableText

        with pytest.raises(NoIndexableText) as outcome:
            extractor(2, str(encrypted))
        assert outcome.value.reason == "encrypted"
    finally:
        extractor.close()


def test_scanning_and_extracting_every_new_format_makes_no_network_connection(tmp_path, no_network):  # noqa: F811
    environment = Env(tmp_path / "files", tmp_path / "syami.db")
    write_formats(environment.root, tmp_path)
    ensure_registry(environment.db)
    environment.scan()
    environment.process()
    assert all(environment.documents()[name]["content_state"] == "content_indexed" for name in TOKENS)
    assert no_network == []
