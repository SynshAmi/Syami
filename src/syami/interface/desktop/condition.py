"""The Status page: how Syami is doing, as plain data for the page. The facts are the ones `/status` and `/models` give;
the page's sections, and which of them need attention, are decided here."""
from __future__ import annotations

from importlib.metadata import version
import os
import platform
from typing import Any

from syami.application.models.installer import components, missing_bytes
from syami.application.session.coordinator import ModelsOutcome, ModelState, StatusOutcome, WorkspaceStart
from syami.infrastructure.runtime.paths import resolve_home
from syami.interface import render
from syami.interface.console import safe_text

OK, WORKING, ATTENTION, PROBLEM, OFF = "ok", "working", "attention", "problem", "off"  # the page has a mark for each
MANY = 0.05  # more unread files than this share are worth a word on the page; fewer are only marked and counted


def condition(status: StatusOutcome, models: ModelsOutcome, start: WorkspaceStart | None) -> dict[str, Any]:
    return {"index": _index(status, start), "search": _abilities(status, models), "storage": _storage(status.storage),
            "report": _report(status, models)}


def _line(name: str, tone: str, state: str, note: str = "") -> dict[str, str]:
    return {"name": safe_text(name), "tone": tone, "state": safe_text(state), "note": safe_text(note)}


def _index(status: StatusOutcome, start: WorkspaceStart | None) -> dict[str, Any]:
    if start is None:
        return {"summary": _line("", OFF, "No workspace yet"), "folders": [], "counts": []}
    progress = start.progress
    coverage, stage = progress.coverage, progress.stage
    failed, waiting = coverage.get("failed", 0), coverage.get("waiting", 0)
    blocked = status.storage is not None and bool(status.storage.blocked)
    if blocked:
        summary = _line("", PROBLEM, "Paused", "There is not enough free disk space to go on. Search works on what is already prepared.")
    elif status.lane is not None and status.lane.paused:
        summary = _line("", ATTENTION, "Paused", "Type /resume in the chat to go on.")
    elif stage in ("first_look", "looking", "not_started"):
        summary = _line("", WORKING, "Looking through your folders", "More files may still turn up.")
    elif waiting:
        summary = _line("", WORKING, "Reading your files", render.remaining_words(progress.remaining_seconds) or "")
    elif failed > MANY * progress.files:
        summary = _line("", ATTENTION, "Many files could not be read", "They are found by name only.")
    else:
        summary = _line("", OK, "Up to date")
    if status.indexing_elsewhere and summary["tone"] == WORKING:
        summary["note"] = "; ".join(filter(None, (summary["note"], "it goes on in another window or in the background")))
    note = summary["note"].rstrip(".")
    summary["note"] = note[0].upper() + note[1:] + "." if note else ""
    counts = [("Searchable by contents", OK, coverage.get("content", 0)), ("Waiting to be read", WORKING, waiting),
              ("Could not be read", ATTENTION, failed),
              ("Found by name and details only", OFF, sum(coverage.get(k, 0) for k in ("details", "unsupported", "other")))]
    folders = []
    for folder in progress.folders:
        looking = folder.last_full_check_at is None or folder.folders_to_list
        broken = folder.last_scan_outcome == "failed"  # paths that are only partly closed to Syami are in the report
        folders.append({"path": safe_text(folder.path), "files": folder.documents,
                        "tone": ATTENTION if broken else WORKING if looking else OK,
                        "state": "Could not be checked" if broken else "Being looked through" if looking else "Checked"})
    return {"summary": summary, "files": progress.files, "folders": folders,
            "counts": [{"name": n, "tone": t, "files": c} for n, t, c in counts if c or n.startswith("Searchable")]}


_LANGUAGE = {"off": (OFF, "Turned off", "Type /llm on in the chat to turn it on."),
             "unavailable": (PROBLEM, "Can't run now", "")}
_TONES = {"ok": OK, "warn": ATTENTION, "error": PROBLEM, "muted": OFF}


_WITHOUT = {"language": "Optional. It lets you ask in your own words, and runs only on this computer.",
            "visual": "Optional. It finds photos by what they show.",
            "search": "Syami needs it to find files by what they mean."}
_INSTALL = {"missing": ("Install model", ""), "incomplete": ("Finish installing", "Some of its files are missing."),
            "damaged": ("Repair model", "Its files are damaged.")}


def _abilities(status: StatusOutcome, models: ModelsOutcome) -> list[dict[str, Any]]:
    """What search can do and the models it needs, one line each. How the language model is run (which build, on which
    processor) is in the report only."""
    lines: list[dict[str, Any]] = [_line("Names, words and dates", OK, "Ready")]
    for part in components(models.models):
        state, _, style = render.component_words(part)
        tone = _TONES[style]
        state = "Ready" if part.state in ("installed", "shared") else state.capitalize()  # whose copy: in the report
        label, note = _INSTALL.get("missing" if part.state == "found" else part.state, ("", ""))
        note = note or (_WITHOUT[part.pack] if label else "")
        if part.pack == "search":
            if status.embedding is ModelState.LOADING:
                tone, state = WORKING, "Getting ready"
            elif status.embedding is ModelState.FAILED:
                tone, state, note = PROBLEM, "Could not start", "Names, words and dates still work. Details are in Syami's log."
            elif status.index.index_building:
                note = "Syami is renewing its search data after an update; search works meanwhile."
        elif part.pack == "language" and part.state == "installed" and status.llm is not None \
                and status.llm.state.value in _LANGUAGE:
            tone, state, note = _LANGUAGE[status.llm.state.value]
            note = note or f"{status.llm.reason}. Search and commands work as usual."
        line = _line(render.COMPONENT_WORDS[part.pack], tone, state, note)
        if label:  # the page shows a button; the command does the same
            line["install"] = {"pack": part.pack, "label": label, "command": f"/models install {part.pack}",
                               "size": render._size(missing_bytes(models.models, part.pack))}
        lines.append(line)
    return lines


def _storage(storage: Any) -> dict[str, Any] | None:
    if storage is None:
        return None
    report, sizes = storage.report, storage.report.categories
    parts = [("Search data", report.index_total().bytes), ("File list and history", sizes["database"].bytes + sizes["database_journal"].bytes),
             ("Models", sizes["models"].bytes), ("Temporary", sizes["temporary"].bytes + sizes["model_staging"].bytes),
             ("Logs and other", sizes["logs"].bytes + sizes["other"].bytes)]
    known = storage.free_bytes is not None and storage.total_bytes
    notes = [safe_text(text) for label, text, _ in render.storage_lines(storage) if label == "Paused"]  # the rest: report
    return {"used": render._size(report.total.bytes), "complete": report.complete,
            "parts": [{"name": n, "bytes": b, "size": render._size(b)} for n, b in parts if b],
            "drive": safe_text(os.path.splitdrive(str(report.root))[0]), "free": render._size(storage.free_bytes),
            "total": render._size(storage.total_bytes) if known else "",
            "full": round(100 * (1 - storage.free_bytes / storage.total_bytes)) if known else None,
            "reserve": render._size(storage.reserve_bytes), "tone": PROBLEM if storage.blocked else OK, "notes": notes}


def _report(status: StatusOutcome, models: ModelsOutcome) -> list[dict[str, Any]]:
    """Everything `/status` and `/models details` know, for looking into a problem: sections of (name, value) rows. What
    the page above already says in the same words is not repeated."""
    index, lane = status.index, status.lane
    work = [("Files known", f"{index.files:,}"),
            *((name, f"{index.coverage[key]:,}") for key, name in
              (("waiting", "Waiting to be read"), ("failed", "Could not be read"), ("details", "No readable text"),
               ("unsupported", "Type Syami can't read"), ("other", "By name for now")) if index.coverage.get(key))]
    work += [("Note", words) for words in (*render.discovery_words(index.folders), *render.unread_words(index.unread))]
    if index.awaiting_cleanup:
        work.append(("Being cleared from search", f"{index.awaiting_cleanup:,}"))
    if index.held:
        work.append(("Missing, kept for a day in case they moved", f"{index.held:,}"))
    if status.indexing_elsewhere:
        work.append(("Who indexes", "another Syami window or the background process"))
    elif lane is not None:
        work += [("Who indexes", "this window"), ("Background work", render._LANE_WORDS.get(lane.state.value, lane.state.value)
                                                  + (" (pausing)" if lane.paused and lane.state.value != "paused" else "")),
                 ("Rounds finished since the start", str(lane.cycles))]
        if lane.last_cycle_at:
            work.append(("Last round finished", render._datetime(lane.last_cycle_at)))
        if status.reading is not None:
            work.append(("Reading now", render.reading_words(status.reading)))
        if lane.last_error:
            work.append(("Last round's problem", lane.last_error))
    folders = [(folder.path, f"{folder.documents:,} files, checked {render._checked(folder)}") for folder in index.folders]
    llm = status.llm
    search = [("Search by meaning", render._MODEL_WORDS[status.embedding]),
              ("Model loaded from", {"store": "Syami's own copy", "cache": "the Hugging Face cache", "path": "a folder"}.get(
                  status.embedding_source or "", "not loaded yet")),
              ("Search data made with", index.index_model or "none yet"),
              ("Everyday language", render.llm_line(llm))]
    if llm is not None and llm.device:
        search.append(("Runs on", llm.device))
    if llm is not None and llm.load_seconds:
        search.append(("Took to load", f"{llm.load_seconds:.1f} s"))
    pieces = [(info.entry.id, f"{render.piece_words(info)[0]}; {render._CAPABILITY_WORDS.get(info.entry.capability, info.entry.capability)}; "
                              f"{render.human_size(info.entry.total_size)}; {info.entry.licence}") for info in models.models]
    space = [(label, text) for label, text, _ in render.storage_lines(status.storage) if label not in ("Storage", "Free space")]
    system = [("Syami", version("syami")), ("Data folder", str(resolve_home())), ("Python", platform.python_version()),
              ("Windows", platform.version())]
    sections = [("Indexing, all workspaces", work), ("Folders", folders), ("Search", search), ("Models and engines", pieces), ("Storage", space),
                ("This installation", system)]
    return [{"title": title, "rows": [[safe_text(name or "Also"), safe_text(value)] for name, value in rows]}
            for title, rows in sections if rows]
