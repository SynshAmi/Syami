"""S8 acceptance (SYAMI_INDEXING_PLAN_REVIEW.md §7.2, "scope merge/split during a suspended sweep"): when the scanned
folders change while a sweep is unfinished, the old sweep cannot finish the new arrangement: files keep their
identity and their prepared data, nothing is lost or deleted for having been unvisited, and the next sweeps
converge."""
from syami.application import workspaces as ws
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection


def sql(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        return [dict(r) for r in connection.execute(statement, parameters)]
    finally:
        connection.close()


def make(root, groups=3, per_group=3):
    for group in range(groups):
        (root / f"g{group}").mkdir(parents=True, exist_ok=True)
        for number in range(per_group):
            (root / f"g{group}" / f"f{number}.txt").write_text(f"text {group} {number}", encoding="utf-8")


def suspended(path, db):
    report = index_directory(str(path), db_path=db, vector_store=active_store(db), deadline=0.0, batch_entries=1)
    assert report.outcome == "suspended"
    return report


def ids(db):
    return {r["path"]: r["id"] for r in sql(db, "SELECT id, path FROM documents WHERE deleted_at IS NULL")}


def test_a_folder_merged_into_a_new_parent_while_its_sweep_is_suspended(tmp_path):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    root = tmp_path / "files"
    make(root / "inner")
    make(root, groups=2)
    ws.create_workspace(db, "Inner", [str(root / "inner")])
    ws.sync_scan_scopes(db, active_store(db))
    index_directory(str(root / "inner"), db_path=db, vector_store=active_store(db))
    before = ids(db)
    (root / "inner" / "g0" / "late.txt").write_text("late", encoding="utf-8")
    suspended(root / "inner", db)  # a new sweep of the inner folder, part-way

    ws.create_workspace(db, "Everything", [str(root)])
    changes = ws.sync_scan_scopes(db, active_store(db))
    assert changes.merged == 1
    assert sql(db, "SELECT path FROM scan_scopes WHERE enabled = 1") == [{"path": ws.folder_key(str(root))}]
    assert sql(db, "SELECT COUNT(*) AS n FROM scan_frontier")[0]["n"] == 0  # the old sweep's progress is gone

    report = index_directory(str(root), db_path=db, vector_store=active_store(db))
    assert report.outcome == "completed" and not report.resumed and report.deleted == 0 and report.held == 0
    after = ids(db)
    assert {path: after[path] for path in before} == before  # same documents, same ids
    assert len(after) == len(before) + 1 + 2 * 3  # plus the late file and the parent's own files


def test_a_folder_split_while_its_sweep_is_suspended(tmp_path):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    root = tmp_path / "files"
    make(root)
    outer = ws.create_workspace(db, "Outer", [str(root)])
    ws.sync_scan_scopes(db, active_store(db))
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    before = ids(db)
    suspended(root, db)  # a new sweep of the whole folder, part-way

    ws.create_workspace(db, "Part", [str(root / "g1")])
    ws.remove_workspace(db, outer)
    ws.sync_scan_scopes(db, active_store(db))
    part = ws.folder_key(str(root / "g1"))
    assert sql(db, "SELECT path FROM scan_scopes WHERE enabled = 1") == [{"path": part}]

    report = index_directory(str(root / "g1"), db_path=db, vector_store=active_store(db))
    assert report.outcome == "completed" and not report.resumed and report.deleted == 0 and report.held == 0
    kept = {path: before[path] for path in before if path.startswith(part + "\\")}
    assert ids(db) == kept and len(kept) == 3  # the part keeps its documents; the rest left with the workspace

    # The old folder coming back later starts a new sweep: the abandoned one is not resumed into the new layout.
    ws.create_workspace(db, "Outer again", [str(root)])
    ws.sync_scan_scopes(db, active_store(db))
    again = index_directory(str(root), db_path=db, vector_store=active_store(db))
    assert again.outcome == "completed" and not again.resumed and again.deleted == 0
    assert len(ids(db)) == 9 and {p: i for p, i in ids(db).items() if p in kept} == kept
