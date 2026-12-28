"""What a list is called: "PDFs", "Largest files", else the words it was asked for with."""
from __future__ import annotations

from collections.abc import Iterable

from syami.application.search.planning import vocabulary as V
from syami.domain.query_plan import Field, QueryPlan

_KINDS = {V.PDF: "PDFs", V.WORD: "Word documents", V.PRESENTATION: "Presentations", V.TEXT: "Text files", V.EXCEL: "Excel files",
          V.SPREADSHEET: "Spreadsheets", V.MARKDOWN: "Markdown files", V.IMAGE: "Images", V.NOTEBOOK: "Notebooks", V.PYTHON: "Python files",
          V.HTML: "HTML files", V.VIDEO: "Videos", V.AUDIO: "Audio files"}


_BY_FAMILY = {frozenset(family): name for family, name in _KINDS.items()} | {frozenset(V.IMAGE_FILTER): "Images"}


def kind_words(extensions: Iterable[str]) -> str:
    family = tuple(extensions)
    if (known := _BY_FAMILY.get(frozenset(family))) is not None:
        return known
    return " and ".join(e.lstrip(".").upper() for e in sorted(family)[:3]) + " files"


def list_title(plan: QueryPlan, text: str) -> str:
    only = plan.constraints[0] if len(plan.constraints) == 1 else None
    if plan.sort is None and not plan.topic.lexical_text and only is not None and only.field is Field.TYPE:
        return kind_words(only.value)
    text = " ".join(text.split())
    return text[:1].upper() + text[1:] if plan.sort is not None else text


__all__ = ["kind_words", "list_title"]
