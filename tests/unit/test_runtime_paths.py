from pathlib import Path

import pytest

import importlib.util
import os
import shutil
import subprocess
import sys

from syami.infrastructure.runtime import paths as paths_module
from syami.infrastructure.runtime.paths import (
    APP_DIR_NAME,
    DEV_DIR_NAME,
    is_development_checkout,
    resolve_home,
    resolve_paths,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_syami_home_overrides_localappdata(tmp_path):
    env = {"SYAMI_HOME": str(tmp_path / "custom"), "LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env) == tmp_path / "custom"


def test_localappdata_default(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env, development=False) == tmp_path / "local" / APP_DIR_NAME


def test_blank_syami_home_is_ignored(tmp_path):
    env = {"SYAMI_HOME": "   ", "LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env, development=False) == tmp_path / "local" / APP_DIR_NAME


def test_a_development_checkout_defaults_to_its_own_data_folder(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env, development=True) == tmp_path / "local" / DEV_DIR_NAME
    assert DEV_DIR_NAME != APP_DIR_NAME


def test_syami_home_wins_in_a_development_checkout_too(tmp_path):
    env = {"SYAMI_HOME": str(tmp_path / "custom"), "LOCALAPPDATA": str(tmp_path / "local")}
    assert resolve_home(env, development=True) == tmp_path / "custom"


def test_a_checkout_is_recognised_by_its_git_folder_or_worktree_file(tmp_path):
    assert not is_development_checkout(tmp_path)          # an unpacked release: no .git
    (tmp_path / ".git").write_text("gitdir: elsewhere")    # a git worktree
    assert is_development_checkout(tmp_path)
    other = tmp_path / "clone"
    (other / ".git").mkdir(parents=True)                   # a normal clone
    assert is_development_checkout(other)


def test_this_repository_is_a_development_checkout():
    assert paths_module.CODE_ROOT == REPO_ROOT
    assert is_development_checkout()


def _without_syami_home(local: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("SYAMI_HOME", "PYTHONPATH")}
    env["LOCALAPPDATA"] = str(local)
    return env


def test_a_development_run_never_uses_the_installed_products_data_folder(tmp_path):
    # A real process from this checkout, with no SYAMI_HOME, opens its database: it lands in Syami-dev only.
    local = tmp_path / "local"
    code = ("from syami.infrastructure.database.db import init_db, get_connection; init_db(); "
            "get_connection().close()")
    subprocess.run([sys.executable, "-c", code], env=_without_syami_home(local), check=True, timeout=120)
    assert (local / DEV_DIR_NAME / "syami.db").is_file()
    assert not (local / APP_DIR_NAME).exists()


def test_an_unpacked_release_uses_the_product_data_folder(tmp_path):
    # The same paths module in a release layout (no .git beside src) resolves %LOCALAPPDATA%\Syami.
    release = tmp_path / "syami-0.1.0"
    target = release / "src" / "syami" / "infrastructure" / "runtime" / "paths.py"
    target.parent.mkdir(parents=True)
    shutil.copyfile(paths_module.__file__, target)
    spec = importlib.util.spec_from_file_location("release_paths", target)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.CODE_ROOT == release
    local = tmp_path / "local"
    assert module.resolve_home({"LOCALAPPDATA": str(local)}) == local / APP_DIR_NAME


def test_no_location_available_is_an_error():
    with pytest.raises(RuntimeError):
        resolve_home({})


def test_store_paths_live_under_home(tmp_path):
    paths = resolve_paths({"SYAMI_HOME": str(tmp_path)})
    assert paths.sqlite_path == tmp_path / "syami.db"
    assert paths.lancedb_path == tmp_path / "lancedb"
    assert paths.logs_dir == tmp_path / "logs"


def test_default_paths_are_never_inside_the_repository(tmp_path):
    paths = resolve_paths({"LOCALAPPDATA": str(tmp_path)})  # whichever default this copy uses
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
