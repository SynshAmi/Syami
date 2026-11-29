from pathlib import Path

import pytest

from syami.infrastructure.runtime.paths import (
    APP_DIR_NAME,
    resolve_home,
    resolve_paths,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_syami_home_overrides_localappdata(tmp_path):
    env = {"SYAMI_HOME": str(tmp_path / "custom"), "LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env) == tmp_path / "custom"


def test_localappdata_default(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env) == tmp_path / "local" / APP_DIR_NAME


def test_blank_syami_home_is_ignored(tmp_path):
    env = {"SYAMI_HOME": "   ", "LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env) == tmp_path / "local" / APP_DIR_NAME


def test_no_location_available_is_an_error():
    with pytest.raises(RuntimeError):
        resolve_home({})


def test_store_paths_live_under_home(tmp_path):
    paths = resolve_paths({"SYAMI_HOME": str(tmp_path)})
    assert paths.sqlite_path == tmp_path / "syami.db"
    assert paths.lancedb_path == tmp_path / "lancedb"
    assert paths.logs_dir == tmp_path / "logs"


def test_default_paths_are_never_inside_the_repository(tmp_path):
    paths = resolve_paths({"LOCALAPPDATA": str(tmp_path)})
    for path in (paths.home, paths.sqlite_path, paths.lancedb_path):
        assert REPO_ROOT not in path.resolve().parents


def test_tests_run_against_a_temporary_home(syami_home):
    # The autouse fixture must be in effect for every test (CODING_RULES §4.5).
    assert resolve_home() == syami_home


def test_default_connection_uses_the_resolved_home(syami_home):
    from syami.infrastructure.database.db import get_connection, init_db

    init_db()
    connection = get_connection()
    connection.close()
    assert (syami_home / "syami.db").exists()
