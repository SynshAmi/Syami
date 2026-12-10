"""The G1.0 benchmark accounting (eval/indexing/storage_measure.py): every file in exactly one category, both
metrics, units named."""
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("_storage_measure", ROOT / "eval" / "indexing" / "storage_measure.py")
sm = importlib.util.module_from_spec(_spec)
sys.modules["_storage_measure"] = sm
_spec.loader.exec_module(sm)


def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def test_categories_are_separate_and_sum_to_the_total(tmp_path):
    layout = {
        "syami.db": 8192, "syami.db-wal": 4000, "syami.db-shm": 32768,
        "lancedb/chunks.lance/data/a.lance": 5000, "lancedb/chunks.lance/_versions/1.manifest": 300,
        "lancedb/chunks.lance/_transactions/0-x.txn": 120, "lancedb/chunks.lance/_deletions/0-1-2.arrow": 90,
        "lancedb/chunks.lance/_indices/uuid/part_0_tokens.lance": 700,
        "lancedb/documents.lance/data/b.lance": 1000,
        "lancedb-2/chunks.lance/data/c.lance": 50,
        "models/m/model.bin": 2000, "models/.staging-1/partial.bin": 10,
        "logs/syami.log": 77, "settings.json.tmp": 5, "notes.txt": 3,
    }
    for relative, size in layout.items():
        _write(tmp_path / relative, size)
    report = sm.measure(tmp_path)
    cats = report["categories"]
    assert cats["sqlite_main"]["logical"]["bytes"] == 8192
    assert cats["sqlite_wal"]["logical"]["bytes"] == 4000
    assert cats["sqlite_shm"]["logical"]["bytes"] == 32768
    assert report["sqlite_total"]["logical"]["bytes"] == 8192 + 4000 + 32768
    chunks = report["indexes"]["lancedb"]["tables"]["chunks"]
    assert (chunks["data"]["logical"]["bytes"], chunks["manifests"]["logical"]["bytes"],
            chunks["transactions"]["logical"]["bytes"], chunks["deletions"]["logical"]["bytes"],
            chunks["indices"]["logical"]["bytes"]) == (5000, 300, 120, 90, 700)
    assert report["indexes"]["lancedb"]["tables"]["documents"]["data"]["logical"]["bytes"] == 1000
    assert report["indexes"]["lancedb-2"]["total"]["logical"]["bytes"] == 50
    assert cats["models"]["logical"]["bytes"] == 2000
    assert cats["model_staging"]["logical"]["bytes"] == 10
    assert cats["logs"]["logical"]["bytes"] == 77
    assert cats["temporary"]["logical"]["bytes"] == 5
    assert cats["other"]["logical"]["bytes"] == 3
    assert report["total"]["logical"]["bytes"] == sum(layout.values())
    assert report["total"]["files"] == len(layout)
    # Allocated: never below zero, read from the file system for these ordinary files.
    assert report["total"]["allocated"]["bytes"] >= 0
    assert report["total"]["allocated_estimated_files"] == 0


def test_units_name_mib_and_mb():
    assert sm.units(3 * 2**20) == {"bytes": 3 * 2**20, "MiB": 3.0, "MB": 3.146}


def test_a_bare_index_folder(tmp_path):
    _write(tmp_path / "chunks.lance" / "data" / "a.lance", 10)
    _write(tmp_path / "chunks.lance" / "_versions" / "1.manifest", 4)
    report = sm.measure(tmp_path, index_root_name="lancedb")
    table = report["indexes"]["lancedb"]["tables"]["chunks"]
    assert table["data"]["logical"]["bytes"] == 10 and table["manifests"]["logical"]["bytes"] == 4


def test_allocated_size_of_a_real_file(tmp_path):
    path = tmp_path / "f.bin"
    path.write_bytes(b"y" * 100_000)
    allocated = sm.allocated_size(str(path))
    assert allocated is not None and allocated >= 100_000
