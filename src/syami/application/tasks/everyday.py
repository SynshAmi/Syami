"""Everyday wordings of an instruction, said the way the parser reads them (2026-12-28). Pure; nothing is guessed: what
can't be settled stays as it was typed and is asked or refused by the parser.

- "sort this workspace", "sort by extension", "organise my files": the workspace's folder, written out.
- "what takes the most space", "free up space": the clean-up overview.
- "everything except md files", "all but the invoices folder": which files stay (`without_exception`, `stays`).
"""
from __future__ import annotations

from collections.abc import Callable
import os
import re

from syami.application.tasks import syntax

_KEY = r"(?:type|kind|extension|ext|year|month|date|size)s?"
_WORKSPACE = (r"(?:(?:everything\s+(?:in|of|inside)\s+(?=(?:this|the|my|here)\b)|(?:all\s+(?:of\s+)?)?(?:the\s+|my\s+)?(?:files|documents|stuff|things)(?:\s+(?:in|of|inside)\s+)?))?"
              r"(?:(?:this|the|my)\s+(?:whole\s+|entire\s+)?(?:workspace|folder)|here|(?<=in\s)it)?(?:\s+here)?")
_SORT = re.compile(rf"^(?P<verb>sort|organi[sz]e|arrange|group)(?:\s+out)?(?:\s+(?P<items>{_WORKSPACE}))??(?:\s+up)?(?P<how>\s+by\s+(?:the\s+|file\s+|its\s+|their\s+)?{_KEY}(?:\s+.*)?)?$", re.I)
_THIS_FOLDER = re.compile(r"\b(?P<prep>in|from|inside|of)\s+this\s+folder\b", re.I)
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']+'")
_EXCEPT = re.compile(r"(?<!\s)(?:\s*,)?\s+(?:(?:except|excluding|besides)(?:\s+for)?|apart\s+from|aside\s+from|other\s+than|but\s+not|but\s+(?:keep|leave)(?:\s+out)?|but)\s+"
                     r"(?P<but>\S.*?)(?=\s+(?:to|into|by)\s+\S|\s*$)", re.I)
_SETS = re.compile(r"\b(?:all|every|everything|each|these|those|them|files|documents|folder|workspace|results|r\d+|[\w.+#]+s)\b", re.I)
ALL_FOLDERS = "each folder of this workspace"
_SPACE = re.compile(r"^(?:(?:what|which\s+files?)(?:\s+is|\s+are|'s|s)?\s+(?:takes?|taking|uses?|using|eats?|eating)(?:\s+up)?\s+(?:all\s+|most\s+of\s+)?(?:the\s+|my\s+|so\s+much\s+)?(?:most\s+)?(?:disk\s+)?space"
                    r"|(?:free\s+up|make|save|clear)\s+(?:some\s+|more\s+)?(?:disk\s+)?space)(?:\s+here)?$", re.I)


def plain(text: str, places: syntax.Places, among: bool = False) -> str:
    """`text` with the places people point at ("this workspace", or none at all after "sort") written out, when the
    workspace has one folder. With several, the session asks which. `among`: it is about files given with it, so the space
    they take is a question about them, not about the workspace."""
    body = syntax.task_body(text)
    if not among and _SPACE.match(body):
        return "clean up"
    rest, but = without_exception(body)
    match = _SORT.match(rest)
    if match is not None and places.roots:
        where = f'"{places.roots[0]}"' if len(places.roots) == 1 else ALL_FOLDERS
        return f"sort {where}{f' except {but}' if but else ''}{match.group('how') or ''}"
    return _THIS_FOLDER.sub(r"\g<prep> the workspace", text) if places.roots else text


def without_exception(text: str) -> tuple[str, str]:
    """(the instruction, the words for what stays out of it): "move everything except md files to Archive"."""
    if syntax._KEEP_ORIGINALS.search(text):
        return text, ""  # "but keep the originals": a copy or a move, which is asked
    hidden = _QUOTED.sub(lambda m: "\x00" * len(m.group(0)), text)
    match = _EXCEPT.search(hidden)
    if match is None or not (_SETS.search(before := hidden[:match.start()]) or re.match(r"\s*(?:sort|organi[sz]e|arrange)\b", before, re.I)) or re.search(r"\s(?:to|into|as)$", before):
        return text, ""
    if re.match(r"\s*,?\s+but\s+(?!not|keep|leave)", match.group(0), re.I) and re.search(r"\s(?:to|into)\s", before):
        return text, ""  # "move all pdfs to Nothing But Pdfs": part of a name
    return (text[:match.start()] + text[match.end():]).strip(), text[match.start("but"):match.end("but")].strip().rstrip(".!")


def stays(but: str, places: syntax.Places) -> Callable[[str], bool] | None:
    """Which files the words for an exception keep where they are: types, names, folders and program folders, or None
    when any part is something else (then nothing is planned)."""
    from syami.application.programs import Programs
    from syami.application.search.planning.vocabulary import type_family

    tests: list[Callable[[str], bool]] = []
    for part in re.split(r"\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|nor)\s+", but):
        word = re.sub(r"^(?:(?:the\s+)?(?:ones|files|those|everything|anything|what(?:'s|\s+is))\s+(?:that\s+are\s+)?(?:in|inside|from|called|named|ending\s+(?:in|with))\s+)", "",
                      part.strip(), flags=re.I)
        word = re.sub(r"^(?:(?:the|my|any|all|all\s+the|every)\s+)+", "", word, flags=re.I).strip()
        name = re.sub(r"\s+(?:files?|documents?|folders?|ones|types?)$", "", word, flags=re.I)
        name, quoted = syntax._unquote(name), syntax._unquote(name) != name
        if not name:
            return None
        if re.fullmatch(r"programs?|program", name, re.I):
            programs = Programs(places.roots)
            tests.append(lambda path, programs=programs: programs.folder_of(path) is not None)
        elif not quoted and not re.search(r"\sfolders?$", word, re.I) and (family := type_family(name)) is not None:
            tests.append(lambda path, family=family: os.path.splitext(path)[1].lower() in family)
        elif not quoted and (ending := re.fullmatch(r"\*?(\.[a-z0-9]{1,10})", name, re.I)):
            tests.append(lambda path, end=ending.group(1).lower(): path.lower().endswith(end))
        elif found := ([os.path.normpath(name)] if os.path.isabs(name) and os.path.exists(name) else places.folders_named(name, files=True)):
            keys = [os.path.normcase(os.path.normpath(p)) for p in found]
            tests.append(lambda path, keys=keys: any(os.path.normcase(os.path.normpath(path)) == k
                                                     or os.path.normcase(os.path.normpath(path)).startswith(k + os.sep) for k in keys))
        else:
            return None
    return (lambda path: any(test(path) for test in tests)) if tests else None


__all__ = ["ALL_FOLDERS", "plain", "stays", "without_exception"]
