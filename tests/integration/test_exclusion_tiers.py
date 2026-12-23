"""Exclusion tiers (D-094): mandatory safety exclusions are always on and cannot be indexed into;
defaults can be switched off; the owner's own rules add to both. `.env.example` stays indexable."""
import os
import time
from typing import Any, cast

import pytest

from syami.application.exclusion.policy import (
    DEFAULT_RULES,
    ExclusionError,
    ExclusionPolicy,
    add_user_exclusion,
    exclusion_rules,
    set_default_rule_enabled,
)
from syami.application.folders import FolderError, add_folder
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.filesystem.scanner import is_link


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "syami_home" / "syami.db"
    init_db(path)
    return path


def indexed(db):
    connection = get_connection(db)
    try:
        return {row["filename"] for row in connection.execute("SELECT filename FROM documents WHERE deleted_at IS NULL")}
    finally:
        connection.close()


MANDATORY = {"credential_folders", "secret_files", "system_folders", "windows_and_programs", "system_files",
             "application_data"}


def test_the_mandatory_tier_is_exactly_the_safety_rules():
    assert {rule.id for rule in DEFAULT_RULES if rule.mandatory} == MANDATORY


@pytest.mark.parametrize("rule_id", sorted(MANDATORY))
def test_a_mandatory_rule_cannot_be_switched_off(db, rule_id):
    with pytest.raises(ExclusionError):
        set_default_rule_enabled(db, rule_id, False)


def test_a_stored_off_setting_for_a_mandatory_rule_is_ignored(db, tmp_path):
    # e.g. switched off before D-094 made it mandatory
    connection = get_connection(db)
    connection.execute("INSERT INTO default_exclusion_settings VALUES ('secret_files', 0, ?)", (time.time(),))
    connection.commit()
    connection.close()
    assert ExclusionPolicy(db).matching_rule(str(tmp_path / "id_rsa")) == "secret_files"
    listed = {rule["id"]: rule for rule in exclusion_rules(db)}
    assert listed["secret_files"]["enabled"] and listed["secret_files"]["tier"] == "mandatory"


def test_rules_are_listed_with_their_tier_and_reason(db):
    rules = exclusion_rules(db)
    assert {rule["tier"] for rule in rules} == {"mandatory", "default"}
    assert all(rule["description"] for rule in rules)
    add_user_exclusion(db, "*.bak")
    assert exclusion_rules(db)[-1]["tier"] == "user"


def test_env_files_are_excluded_but_examples_are_indexed(db, tmp_path):
    root = tmp_path / "project"
    (root / ".ssh").mkdir(parents=True)
    for name in (".env", ".env.local", ".env.example", ".env.sample", ".env.template", "README.md", "server.pem"):
        (root / name).write_text("x", encoding="utf-8")
    (root / ".ssh" / "known_hosts").write_text("x", encoding="utf-8")

    report = index_directory(str(root), db_path=db)

    assert indexed(db) == {".env.example", ".env.sample", ".env.template", "README.md"}
    assert report.excluded == {"secret_files": 3, "credential_folders": 1}


def test_mandatory_rules_win_over_everything_else(db, tmp_path):
    set_default_rule_enabled(db, "version_control", False)  # a default can be switched off...
    policy = ExclusionPolicy(db)
    assert policy.matching_rule(str(tmp_path / "repo" / ".git"), True) is None
    # ...a mandatory rule cannot, and no rule of the owner's makes an excluded path indexable.
    assert policy.matching_rule(str(tmp_path / "repo" / ".ssh"), True) == "credential_folders"


def test_system_folder_names_are_excluded_only_at_a_drive_root(db, tmp_path):
    policy = ExclusionPolicy(db)
    assert policy.matching_rule("D:\\Windows", True) == "windows_and_programs"
    assert policy.matching_rule("D:\\Program Files", True) == "windows_and_programs"
    assert policy.matching_rule("D:\\Recovery", True) == "windows_and_programs"
    # The user's own folders with these names are indexed.
    for name in ("Windows", "Program Files", "Recovery", "PerfLogs"):
        assert policy.matching_rule(str(tmp_path / "Documents" / name), True) is None


def test_folders_inside_safety_exclusions_cannot_be_indexed(db, tmp_path, monkeypatch):
    app_data = tmp_path / "localappdata"
    (app_data / "Google" / "Chrome").mkdir(parents=True)
    with pytest.raises(FolderError, match="always excluded"):
        add_folder(db, str(app_data / "Google" / "Chrome"))
    keys = tmp_path / "home" / ".ssh"
    keys.mkdir(parents=True)
    with pytest.raises(FolderError, match="always excluded"):
        add_folder(db, str(keys))
    monkeypatch.setenv("SystemDrive", os.path.splitdrive(str(tmp_path))[0])
    with pytest.raises(FolderError, match="whole system drive"):
        add_folder(db, os.path.splitdrive(str(tmp_path))[0] + "\\")


def test_syamis_own_data_folder_is_never_indexed(db, tmp_path, syami_home):
    # SYAMI_HOME inside a selected folder (here the test's folder holds it): its index is skipped.
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    report = index_directory(str(tmp_path), db_path=db)
    assert "syami.db" not in indexed(db) and "notes.txt" in indexed(db)
    assert report.excluded.get("application_data", 0) >= 1


def test_new_defaults_cover_caches_and_shell_files(db, tmp_path):
    root = tmp_path / "user"
    for folder in (".cache", ".npm", ".nuget", "steamapps"):
        (root / folder).mkdir(parents=True)
        (root / folder / "blob.bin").write_text("x", encoding="utf-8")
    (root / "Thumbs.db").write_text("x", encoding="utf-8")
    (root / "desktop.ini").write_text("x", encoding="utf-8")
    (root / "keep.txt").write_text("x", encoding="utf-8")
    index_directory(str(root), db_path=db)
    assert indexed(db) == {"keep.txt"}
    set_default_rule_enabled(db, "package_caches", False)  # defaults stay switchable
    index_directory(str(root), db_path=db)
    assert indexed(db) == {"keep.txt", "blob.bin"}


class FakeEntry:
    def __init__(self, symlink=False, junction=False, attributes=0, tag=0):
        self._symlink, self._junction = symlink, junction
        self._stat = type("Stat", (), {"st_file_attributes": attributes, "st_reparse_tag": tag})()

    def is_symlink(self):
        return self._symlink

    def is_junction(self):
        return self._junction

    def stat(self, follow_symlinks=True):
        return self._stat


def test_link_detection_covers_every_name_surrogate():
    assert is_link(cast(Any, FakeEntry(symlink=True)))
    assert is_link(cast(Any, FakeEntry(junction=True)))
    assert is_link(cast(Any, FakeEntry(attributes=0x400, tag=0xA000000C)))  # IO_REPARSE_TAG_SYMLINK
    assert is_link(cast(Any, FakeEntry(attributes=0x400, tag=0xA0000003)))  # IO_REPARSE_TAG_MOUNT_POINT
    # OneDrive's own folders are reparse points that are not links: they are walked.
    assert not is_link(cast(Any, FakeEntry(attributes=0x400, tag=0x9000601A)))  # IO_REPARSE_TAG_CLOUD_6
    assert not is_link(cast(Any, FakeEntry()))


def test_generalisable_cache_and_hidden_tool_output_exclusions(db, tmp_path):
    root = tmp_path / "docs_site"
    # Hidden tool directory WITH config evidence: generated subdirs excluded, config stays indexed
    (root / ".vitepress" / "cache").mkdir(parents=True)
    (root / ".vitepress" / "dist").mkdir(parents=True)
    (root / ".vitepress" / "cache" / "bundle.js").write_text("x", encoding="utf-8")
    (root / ".vitepress" / "dist" / "app.js").write_text("x", encoding="utf-8")
    (root / ".vitepress" / "config.ts").write_text("export default {}", encoding="utf-8")
    # Hidden user directories WITHOUT config/project evidence: legitimate content stays indexed
    (root / ".dotfiles" / "build").mkdir(parents=True)
    (root / ".dotfiles" / "build" / "setup.md").write_text("build instructions", encoding="utf-8")
    (root / ".notes" / "cache").mkdir(parents=True)
    (root / ".notes" / "cache" / "draft.md").write_text("my draft", encoding="utf-8")
    # Standard CACHEDIR.TAG directory
    (root / "custom_cache").mkdir()
    (root / "custom_cache" / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55", encoding="utf-8")
    (root / "custom_cache" / "data.json").write_text("{}", encoding="utf-8")
    # User's own non-hidden cache/dist/build folders without a project file stay indexed
    (root / "cache").mkdir()
    (root / "cache" / "notes.md").write_text("keep", encoding="utf-8")

    report = index_directory(str(root), db_path=db)

    assert indexed(db) == {"config.ts", "setup.md", "draft.md", "notes.md"}
    assert report.excluded == {"hidden_tool_output": 2, "tagged_cache_directories": 1}

    # Both rules are default and switchable
    set_default_rule_enabled(db, "hidden_tool_output", False)
    set_default_rule_enabled(db, "tagged_cache_directories", False)
    index_directory(str(root), db_path=db)
    assert indexed(db) == {"config.ts", "setup.md", "draft.md", "notes.md", "bundle.js", "app.js",
                           "CACHEDIR.TAG", "data.json"}
