import os
import sys
from collections import Counter
from datetime import datetime

import pytest

from syami_eval.corpus import REFERENCE_TIME, build_corpus, plan_corpus, relevance_for


def test_plan_is_deterministic_and_sized():
    first, second = plan_corpus(), plan_corpus()
    assert [(d.doc_id, d.relpath, d.created, d.split) for d in first] == \
           [(d.doc_id, d.relpath, d.created, d.split) for d in second]
    originals = [d for d in first if d.copy_of is None]
    assert len(originals) == 300 and len(first) == 310
    assert len({d.relpath.lower() for d in first}) == len(first)  # no path collisions


def test_collision_groups_never_span_splits():
    by_group = {}
    for d in plan_corpus():
        by_group.setdefault(d.group, set()).add(d.split)
    assert all(len(sides) == 1 for sides in by_group.values())
    splits = Counter(d.split for d in plan_corpus())
    assert abs(splits["dev"] - splits["test"]) < 30


def test_relevance_by_construction():
    docs = plan_corpus()
    copy = next(d for d in docs if d.copy_of)
    original = next(d for d in docs if d.doc_id == copy.copy_of)
    relevance = relevance_for(original, docs)
    assert relevance[original.doc_id] == 2 and relevance[copy.doc_id] == 2
    assert all(grade == 1 for doc_id, grade in relevance.items()
               if doc_id not in (original.doc_id, copy.doc_id))
    assert len(relevance) >= 15


def test_built_files_are_extractable_and_carry_controlled_times(tmp_path):
    from syami.infrastructure.documents.docx_processor import DOCXProcessor
    from syami.infrastructure.documents.pdf_processor import PDFProcessor
    from syami.infrastructure.documents.pptx_processor import PPTXProcessor
    from syami.infrastructure.documents.text_processor import TextProcessor

    docs = build_corpus(tmp_path / "corpus")
    processors = {"pdf": PDFProcessor(), "docx": DOCXProcessor(), "pptx": PPTXProcessor(),
                  "txt": TextProcessor(), "md": TextProcessor()}
    for fmt, processor in processors.items():
        doc = next(d for d in docs if d.format == fmt and d.copy_of is None)
        processed = processor.process(1, str(tmp_path / "corpus" / doc.relpath))
        text = " ".join(unit.text for unit in processed.units)
        assert doc.phrase in text and doc.code in text, fmt

    doc = next(d for d in docs if d.date_profile == "modified_previous_week_created_long_ago")
    stat = os.stat(tmp_path / "corpus" / doc.relpath)
    assert stat.st_mtime == pytest.approx(datetime.fromisoformat(doc.modified).timestamp(), abs=1)
    if sys.platform == "win32":
        assert stat.st_birthtime == pytest.approx(datetime.fromisoformat(doc.created).timestamp(), abs=1)
    assert (tmp_path / "corpus" / "manifest.json").exists()


def test_refuses_to_write_into_a_non_empty_directory(tmp_path):
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        build_corpus(tmp_path)


def test_controlled_date_profiles_exist():
    profiles = Counter(d.date_profile for d in plan_corpus())
    for profile in ("created_previous_week", "created_this_week",
                    "modified_previous_week_created_long_ago", "created_march_2026"):
        assert profiles[profile] == 20, profile
    assert REFERENCE_TIME.weekday() == 3  # reference is a Thursday
