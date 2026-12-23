"""File-type expansion through the whole pipeline, and default exclusions (D-051)."""
from pathlib import Path

import pytest

from syami.application import indexing
from syami.application.documents import processing
from syami.application.documents.processing import queue_outdated
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.exclusion.policy import (
    DEFAULT_RULES,
    ExclusionPolicy,
    exclusion_rules,
    set_default_rule_enabled,
)
from syami.application.index_registry import ensure_registry
from syami.application.indexing import index_directory
from syami.domain.document import CONTENT_INDEXED_EXTENSIONS
from syami.infrastructure.database.db import get_connection, init_db
from tests.integration.test_index_versions import Env


def write(path: Path, text: str = "content") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def scanned(db) -> set[str]:
    with get_connection(db) as connection:
        return {Path(r["path"]).relative_to(Path(r["path"]).anchor).as_posix().split("/files/", 1)[-1]
                for r in connection.execute("SELECT path FROM documents WHERE deleted_at IS NULL")}


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "files"
    for relative in [
        "notes.md", "project/package.json", "project/src/app.js", "project/node_modules/lib/index.js",
        "project/build/bundle.js", "project/.git/config", "project/package-lock.json", "project/app.min.js",
        "photos/build/plan.txt",  # a user folder called build, with no project file beside it
        "venv/diary.txt",  # a user folder called venv that is not a virtual environment
        "envs/py/pyvenv.cfg", "envs/py/lib/site.py",  # a real virtual environment, whatever its name
        "dotnet/App.csproj", "dotnet/bin/Debug/app.json", "keys/.env", "keys/id_rsa", "keys/server.pem",
        "keys/readme.txt", "tools/target/output.txt",  # target without Cargo.toml or pom.xml beside it
    ]:
        write(root / relative)
    db = tmp_path / "s.db"
    init_db(db)
    return root, db


def test_default_rules_leave_out_generated_and_secret_files_but_not_user_folders(tree):
    root, db = tree
    report = index_directory(str(root), db_path=db)
    assert scanned(db) == {
        "notes.md", "project/package.json", "project/src/app.js", "photos/build/plan.txt", "venv/diary.txt",
        "dotnet/app.csproj", "keys/readme.txt", "tools/target/output.txt",  # stored case-normalised
    }
    assert report.excluded == {
        "javascript_dependencies": 1, "project_build_output": 1, "version_control": 1,
        "lock_and_minified_files": 2, "python_environments": 1, "dotnet_build_output": 1, "secret_files": 3,
    }


def test_owner_can_switch_a_default_rule_off_and_on(tree):
    root, db = tree
    index_directory(str(root), db_path=db)
    set_default_rule_enabled(db, "lock_and_minified_files", False)
    report = index_directory(str(root), db_path=db)
    assert {"project/package-lock.json", "project/app.min.js"} <= scanned(db)
    assert "lock_and_minified_files" not in report.excluded
    set_default_rule_enabled(db, "lock_and_minified_files", True)
    assert not {"project/package-lock.json", "project/app.min.js"} & scanned(db)  # out at once, before any scan
    index_directory(str(root), db_path=db)
    assert not {"project/package-lock.json", "project/app.min.js"} & scanned(db)  # and a scan keeps them out
    with pytest.raises(KeyError):
        set_default_rule_enabled(db, "no_such_rule", False)


def test_rules_are_listed_with_their_state_and_user_exclusions(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    with get_connection(db) as connection:
        connection.execute("INSERT INTO user_exclusions (pattern, match_type, enabled, created_at) "
                           "VALUES ('*.bak', 'glob', 1, 0)")
    set_default_rule_enabled(db, "ide_metadata", False)
    rules = exclusion_rules(db)
    defaults = [r for r in rules if r["source"] == "default"]
    assert [r["id"] for r in defaults] == [rule.id for rule in DEFAULT_RULES]
    assert all(r["description"] for r in defaults)
    assert {r["id"]: r["enabled"] for r in defaults}["ide_metadata"] is False
    [user] = [r for r in rules if r["source"] == "user"]
    assert user["patterns"] == ["*.bak"] and user["enabled"] is True
    assert ExclusionPolicy(db).matching_rule(str(tmp_path / "x.bak")) == user["id"]


def test_a_selected_folder_is_scanned_even_if_a_rule_would_match_its_name(tmp_path):
    root = tmp_path / "node_modules"  # chosen by the owner: never second-guessed
    write(root / "mine.txt")
    db = tmp_path / "s.db"
    index_directory(str(root), db_path=db)
    with get_connection(db) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone()[0] == 1


# --- formats through the pipeline -------------------------------------------------------------------

@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    environment = Env(root, tmp_path / "syami.db")
    ensure_registry(environment.db)
    return environment


def test_newly_supported_type_recorded_as_unsupported_is_hashed_and_indexed(env, monkeypatch):
    write(env.root / "tool.py", "def quokka_counter():\n    return 1\n")
    monkeypatch.setattr(indexing, "CONTENT_INDEXED_EXTENSIONS", frozenset({".txt"}))  # an older Syami
    env.scan()
    row = env.documents()["tool.py"]
    assert (row["processing_status"], row["content_hash"]) == ("unsupported", None)
    monkeypatch.setattr(indexing, "CONTENT_INDEXED_EXTENSIONS", CONTENT_INDEXED_EXTENSIONS)  # updated
    env.scan()
    row = env.documents()["tool.py"]
    assert row["processing_status"] == "pending" and row["content_hash"] is None  # hashed by processing (S5)
    env.process()
    assert env.documents()["tool.py"]["content_state"] == "content_indexed" and env.admitted("quokka_counter")


def test_file_without_indexable_text_is_findable_by_name_with_its_reason(env):
    from PIL import Image

    Image.new("L", (100, 100)).save(env.root / "scan.pdf")
    write(env.root / "blob.txt").write_bytes(bytes(range(256)) * 4)
    env.scan()
    env.process()
    documents = env.documents()
    for name, reason in (("scan.pdf", "no_text_layer"), ("blob.txt", "undecodable")):
        row = documents[name]
        assert (row["processing_status"], row["content_state"], row["content_state_reason"]) == (
            "completed", "metadata_only", reason)
        assert row["indexed_filename_version"] is not None and row["indexed_chunk_version"] is None
        assert row["attempt_count"] == 0  # not a failure: not retried


def test_extractor_fix_gives_failed_files_a_new_set_of_attempts(env, monkeypatch):
    write(env.root / "a.txt", "alphaword")
    env.scan()
    service = env.service()
    monkeypatch.setattr(service._processors[".txt"], "process",
                        lambda document_id, source_path: (_ for _ in ()).throw(ValueError("parser bug")))
    DocumentProcessingWorker(processing_service=service, db_path=env.db).run()
    env.set("UPDATE documents SET attempt_count = 5")  # gave up under the current extractor
    failed = env.documents()["a.txt"]
    assert failed["processing_status"] == "failed" and failed["attempted_pipeline"] == processing.pipeline_version(".txt")
    assert queue_outdated(env.db) == 0  # same extractor: the retry policy decides, nothing is requeued
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", processing.EXTRACTOR_VERSIONS["text"] + 1)
    assert queue_outdated(env.db) == 1  # the fixed extractor may read it now
    row = env.documents()["a.txt"]
    assert (row["processing_status"], row["attempt_count"]) == ("pending", 0)
    env.process()
    assert env.documents()["a.txt"]["content_state"] == "content_indexed"
