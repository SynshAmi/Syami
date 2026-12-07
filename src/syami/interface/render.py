"""Rendering typed outcomes for the terminal (D-077; ASSISTANT_TASKS_MODELS §17).

Rules this module implements:
- **Fits the window.** Result tables adapt to the console width and never overflow it. Lower-priority
  columns are hidden first at narrow widths (working default: match, then date, then type); names
  and folders fold instead of being cut, and dates are never cut.
- **File text is data.** Every filename, path and snippet is a `Text` object: never parsed as markup.
- **Facts are plain.** Errors and warnings carry no personality (D-060).
- **Details on demand.** `details <n>` shows one result in full.
"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import PureWindowsPath

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from syami.application.search.labels import describe_value
from syami.application.session.coordinator import (
    PAGE_SIZE,
    CleanupOutcome,
    DuplicatesOutcome,
    DetailsOutcome,
    ExclusionsOutcome,
    FolderAdded,
    FolderRemoved,
    FoldersOutcome,
    HistoryOutcome,
    ImportPreview,
    LLMEnablePreview,
    LLMOutcome,
    LLMTestOutcome,
    Message,
    ModelImported,
    ModelRemoved,
    ModelsOutcome,
    ModelState,
    ModelVerified,
    OpenOutcome,
    Quit,
    RemovePreview,
    RemoveWorkspacePreview,
    SearchOutcome,
    StatusOutcome,
    MemoryOutcome,
    PersonalityOutcome,
    PreferenceOutcome,
    TaskPreviewOutcome,
    TaskQuestionOutcome,
    TaskReportOutcome,
    WorkspaceInfo,
    WorkspacesOutcome,
)
from syami.domain.search import EvidenceType, IdentityTier, ResponseState, ResultGroup, SearchResult
from syami.interface import copy
from syami.interface.render_tasks import (
    render_cleanup,
    render_duplicates,
    render_elsewhere,
    render_history,
    render_open,
    render_task_preview,
    render_task_question,
    render_task_report,
)

# Width thresholds for the result table's optional columns (working default, D-077).
WIDE, MEDIUM, NARROW = 100, 76, 56

_GROUP_HEADINGS = {
    ResultGroup.ALTERNATIVE: "Also relevant, but missing something you preferred",
    ResultGroup.BROADER: "Broader matches (preferences relaxed)",
    ResultGroup.STALE_CONTENT: "Changed since indexing (content not re-read yet)",
}
_FIELD_NAMES = {"type": "type", "extension": "type", "created": "created", "modified": "modified",
                "folder": "folder", "size": "size", "name": "name"}
_IDENTITY = {IdentityTier.EXACT_PATH: "exact path", IdentityTier.EXACT_FILENAME: "exact name",
             IdentityTier.EXACT_STEM: "exact name", IdentityTier.IDENTIFIER: "identifier"}
_EVIDENCE_WORDS = {EvidenceType.TITLE_LEXICAL: "name", EvidenceType.TITLE_SEMANTIC: "name",
                   EvidenceType.CONTENT_LEXICAL: "content", EvidenceType.CONTENT_SEMANTIC: "content",
                   EvidenceType.QUOTE_MATCH: "phrase", EvidenceType.METADATA: "details"}


def render(console: Console, outcome) -> None:
    if isinstance(outcome, SearchOutcome):
        render_search(console, outcome)
    elif isinstance(outcome, DetailsOutcome):
        render_details(console, outcome)
    elif isinstance(outcome, StatusOutcome):
        render_status(console, outcome)
    elif isinstance(outcome, FoldersOutcome):
        render_folders(console, outcome.folders)
    elif isinstance(outcome, FolderAdded):
        console.print(Text.assemble(("Added ", "ok"), (outcome.folder.path, ""),
                                    (f" to {outcome.workspace}" if outcome.workspace else "", "")))
        if outcome.replaced:
            console.print(Text(f"It contains {len(outcome.replaced)} folder{'s' if len(outcome.replaced) != 1 else ''} "
                               "already in this workspace; they are now covered by it.", "muted"))
        if outcome.scanning:
            console.print(Text("Indexing it in the background; /status shows progress.", "muted"))
    elif isinstance(outcome, FolderRemoved):
        removal = outcome.removal
        console.print(Text.assemble(("Removed ", "ok"), (removal.folder.path, ""),
                                    (f" from the index ({removal.documents_removed} files). ", ""),
                                    ("Your files are untouched.", "muted")))
        if removal.pending_vector_cleanup:
            console.print(Text(f"{removal.pending_vector_cleanup} entries finish cleaning up in the background.", "muted"))
    elif isinstance(outcome, ExclusionsOutcome):
        render_exclusions(console, outcome)
    elif isinstance(outcome, LLMOutcome):
        render_llm(console, outcome)
    elif isinstance(outcome, LLMTestOutcome):
        render_llm_test(console, outcome)
    elif isinstance(outcome, LLMEnablePreview):
        console.print(Text(
            f"This computer has {outcome.total_gb:.0f} GB of memory. The language model needs about "
            f"{outcome.memory_mb / 1024:.1f} GB while loaded (an estimate), and answers will be slow on the CPU. "
            "Search and commands never need it. Turn it on? (yes/no)"))
    elif isinstance(outcome, WorkspacesOutcome):
        render_workspaces(console, outcome)
    elif isinstance(outcome, WorkspaceInfo):
        render_workspace_info(console, outcome)
    elif isinstance(outcome, RemoveWorkspacePreview):
        console.print(Text.assemble(
            ("Remove the workspace ", ""), (outcome.workspace.name, "bold"),
            (f" ({outcome.documents} indexed files)? Your files are not touched, and files another workspace "
             "includes stay indexed. (yes/no)", "")))
    elif isinstance(outcome, ModelsOutcome):
        render_models(console, outcome.models)
    elif isinstance(outcome, ImportPreview):
        render_import_preview(console, outcome.plan)
    elif isinstance(outcome, RemovePreview):
        entry = outcome.entry
        console.print(Text.assemble(("Remove ", ""), (entry.name, "bold"), (f" ({human_size(entry.total_size)}) from "
                                    "Syami's model store? Any copy it was imported from is not touched. (yes/no)", "")))
    elif isinstance(outcome, ModelImported):
        console.print(Text.assemble(("Installed ", "ok"), (outcome.entry.name, "bold"),
                                    (": every file matches its pinned SHA-256.", "")))
        if outcome.entry.capability == "embedding":
            console.print(Text("Syami uses this verified copy from the next session.", "muted"))
    elif isinstance(outcome, ModelVerified):
        if outcome.result.ok:
            console.print(Text.assemble(("Verified ", "ok"), (outcome.entry.name, "bold"),
                                        (": every file matches its pinned SHA-256.", "")))
        else:
            console.print(Text(f"{outcome.entry.name} failed verification: {', '.join(outcome.result.problems)}. "
                               f"Import it again: /models import {outcome.entry.id} <path>", "error"))
    elif isinstance(outcome, ModelRemoved):
        console.print(Text.assemble(("Removed ", "ok"), (outcome.entry.name, "bold"), (" from Syami's model store.", "")))
    elif isinstance(outcome, TaskPreviewOutcome):
        render_task_preview(console, outcome)
    elif isinstance(outcome, TaskQuestionOutcome):
        render_task_question(console, outcome)
    elif isinstance(outcome, MemoryOutcome):
        render_memory(console, outcome)
    elif isinstance(outcome, PreferenceOutcome):
        render_preference(console, outcome)
    elif isinstance(outcome, PersonalityOutcome):
        render_personality(console, outcome)
    elif isinstance(outcome, TaskReportOutcome):
        render_task_report(console, outcome)
    elif isinstance(outcome, HistoryOutcome):
        render_history(console, outcome)
    elif isinstance(outcome, DuplicatesOutcome):
        render_duplicates(console, outcome)
    elif isinstance(outcome, CleanupOutcome):
        render_cleanup(console, outcome)
    elif isinstance(outcome, OpenOutcome):
        render_open(console, outcome)
    elif isinstance(outcome, Message):
        render_message(console, outcome)
    elif isinstance(outcome, Quit):
        pass


# --- small helpers ------------------------------------------------------------------------------

def _date(seconds: float) -> str:
    return datetime.fromtimestamp(seconds).strftime("%Y-%m-%d") if seconds else ""


def _datetime(seconds: float | None) -> str:
    return datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M") if seconds else "never"


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} bytes"


BREADCRUMB = " › "


def folder_label(path: str, roots: tuple[str, ...] = ()) -> str:
    """The containing folder for the results table, relative to the indexed folder it is in
    ("Documents › College › NLP"), with separators that wrap cleanly. Display only: `details`
    shows the exact path."""
    parent = PureWindowsPath(path).parent
    for root in sorted(roots, key=len, reverse=True):
        root_path = PureWindowsPath(root)
        try:
            relative = parent.relative_to(root_path)
        except ValueError:
            if os.path.normcase(str(parent)) == os.path.normcase(str(root_path)):
                relative = PureWindowsPath()
            else:
                continue
        parts = [root_path.name or str(root_path)] + [p for p in relative.parts if p not in (".", "")]
        return BREADCRUMB.join(parts)
    home = PureWindowsPath(os.path.expanduser("~"))
    try:
        return BREADCRUMB.join(["~", *parent.relative_to(home).parts])
    except ValueError:
        return BREADCRUMB.join(parent.parts)


def _type(result: SearchResult) -> str:
    extension = (result.document.extension or "") if result.document else ""
    return extension.lstrip(".").lower() or "-"


def _match(result: SearchResult) -> str:
    words = []
    if result.identity_tier in _IDENTITY:
        words.append(_IDENTITY[result.identity_tier])
    ocr = _from_ocr(result)
    for item in result.evidence:
        word = _EVIDENCE_WORDS.get(item.evidence_type)
        if word == "content" and ocr:
            word = "OCR text"  # M8: the text was read from an image, so it may contain recognition errors
        if word and word not in words:
            words.append(word)
    if not words and result.final_score and result.document and not result.evidence and not result.passages:
        return "visual"  # M7: a visual match has no text evidence
    return ", ".join(words) or "-"


def _from_ocr(result: SearchResult) -> bool:
    return any((p.unit_type or "").startswith("ocr") for p in result.passages)


def _label(field: str, value, span: str = "") -> str:
    name = _FIELD_NAMES.get(field, field)
    text = f"{name} {describe_value(field, value)}"
    return f"{text} (“{span}”)" if span else text


def columns_for(width: int) -> list[str]:
    columns = ["#", "name", "folder", "type", "date", "match"]
    if width < WIDE:
        columns.remove("match")
    if width < MEDIUM:
        columns.remove("date")
    if width < NARROW:
        columns.remove("type")
    return columns


def results_table(results: list[tuple[int, SearchResult]], width: int, date_basis: str,
                  roots: tuple[str, ...] = ()) -> Table:
    columns = columns_for(width)
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    for column in columns:
        if column == "#":
            table.add_column("#", justify="right", no_wrap=True, style="muted")
        elif column == "name":
            table.add_column("Name", overflow="fold", min_width=8, ratio=3)
        elif column == "folder":
            table.add_column("Folder", overflow="fold", min_width=6, ratio=2, style="muted")
        elif column == "type":
            table.add_column("Type", no_wrap=True)
        elif column == "date":
            table.add_column("Created" if date_basis == "created" else "Modified", no_wrap=True, min_width=10)
        else:
            table.add_column("Match", overflow="fold", ratio=1, style="muted")
    for number, result in results:
        document = result.document
        cells = {
            "#": Text(str(number)),
            "name": Text(document.filename if document else f"document {result.document_id}"),
            "folder": Text(folder_label(document.path, roots) if document else ""),
            "type": Text(_type(result)),
            "date": Text(_date((document.created_at if date_basis == "created" else document.modified_at)
                               if document else 0)),
            "match": Text(_match(result)),
        }
        table.add_row(*(cells[c] for c in columns))
    return table


# --- search -------------------------------------------------------------------------------------

def render_search(console: Console, outcome: SearchOutcome) -> None:
    result_set = outcome.result_set
    response = result_set.response
    width = console.width

    if response.state is ResponseState.CLARIFICATION_REQUIRED and response.clarification is not None:
        render_clarification(console, outcome)
        return

    if outcome.shown_search and not outcome.start:
        console.print(Text.assemble(("Searching: ", "muted"), (outcome.shown_search, "brand.soft")))
    count = len(response.results)
    start = min(outcome.start, count)
    end = min(start + PAGE_SIZE, count)
    header = Text.assemble((result_set.handle, "handle"), (" · ", "muted"))
    if result_set.derivation:
        header.append(f"from {result_set.derivation}", "brand.soft")
        header.append(" · ", "muted")
    if result_set.kind == "complete":
        header.append("complete list", "brand.soft")
        header.append(" · ", "muted")
    if result_set.other_workspaces:
        header.append("other workspaces", "brand.soft")
        header.append(" · ", "muted")
    elif result_set.everywhere:
        header.append("all workspaces", "brand.soft")
        header.append(" · ", "muted")
    elif result_set.workspace:
        header.append(Text(result_set.workspace, "brand.soft"))
        header.append(" · ", "muted")
    header.append(f"{count} result{'s' if count != 1 else ''}")
    if start:
        header.append(f"  (showing {start + 1} to {end})", "muted")
    if result_set.broader:
        header.append("  (broader search)", "muted")
    console.print(header)

    if response.interpretation and not start:
        understood = ", ".join(_label(c.field, c.value, c.span) for c in response.interpretation)
        console.print(Text.assemble(("Understood: ", "muted"), (understood, "")))
    if response.sort_basis and response.sort_basis != "relevance" and not start:
        console.print(Text.assemble(("Sorted by: ", "muted"), (response.sort_basis.replace("_", " "), "")))

    if count:
        date_basis = next((r.date_basis for r in response.results if r.date_basis), None) or "modified"
        groups: list[tuple[ResultGroup, list[tuple[int, SearchResult]]]] = []
        for number, result in enumerate(response.results[start:end], start + 1):
            if not groups or groups[-1][0] is not result.group:
                groups.append((result.group, []))
            groups[-1][1].append((number, result))
        for group, rows in groups:
            if group in _GROUP_HEADINGS:
                console.print(Text(_GROUP_HEADINGS[group], "brand.soft"))
                reason = rows[0][1].alternative_reason if group is ResultGroup.ALTERNATIVE else None
                if reason:
                    console.print(Text(reason, "muted"))
            console.print(results_table(rows, width, date_basis, outcome.roots))
    else:
        console.print(Text("Nothing matches that." if response.state is ResponseState.NO_RESULTS else "No results."))
        if outcome.elsewhere:
            render_elsewhere(console, outcome)
        elif outcome.offer_all:
            console.print(Text.assemble((f"Not in {result_set.workspace}. ", "muted"),
                                        (f"/search all {result_set.search_text}", "brand.soft"),
                                        (" looks in every workspace.", "muted")))

    first_page = not start
    for reading in response.alternative_readings if first_page else ():
        console.print(Text.assemble(("Note: ", "muted"), (reading.text, ""), ("  ", ""), (reading.syntax, "brand.soft")))
    if response.broader_search_available and first_page:
        relaxable = ", ".join(_label(c.field, c.value, c.span) for c in response.broader_search_available)
        console.print(Text.assemble(("/broader", "brand.soft"), (" relaxes: ", "muted"), (relaxable, "")))
    for degradation in response.degraded:
        console.print(Text.assemble(("Limited search: ", "warn"), (degradation.effect, "")))
    for warning in response.warnings:
        console.print(Text(warning, "muted"))
    if end < count:
        console.print(Text(f"Showing {start + 1} to {end} of {count}. more shows the next {min(PAGE_SIZE, count - end)}.",
                           "muted"))
    if count:
        console.print(Text("details <n> · open <n> · show <n> in Explorer · move/copy <n> to <folder> · delete <n>",
                           "muted"))


def render_clarification(console: Console, outcome: SearchOutcome) -> None:
    clarification = outcome.result_set.response.clarification
    assert clarification is not None
    questions = clarification.questions
    console.print(Text("Quick question before I search:" if len(questions) == 1 else "Quick questions before I search:",
                       "brand.soft"))
    for index, question in enumerate(questions, 1):
        prefix = f"{index}. " if len(questions) > 1 else ""
        console.print(Text(prefix + question.text))
        if question.options:
            options = Table(box=None, show_header=False, pad_edge=False, expand=False, padding=(0, 1))
            options.add_column(no_wrap=True, style="brand.soft", justify="right", min_width=4)
            options.add_column(overflow="fold")
            for number, option in enumerate(question.options, 1):
                options.add_row(Text(str(number)), Text(option.label))
            console.print(options)
    if any(q.options for q in questions):
        hint = "Reply with the number." if len(questions) == 1 else "Reply with one number per question, e.g. 1 2."
        console.print(Text(hint + "  (cancel drops the question)", "muted"))
    else:
        console.print(Text("Rephrase the search, or search without that part.", "muted"))


def render_details(console: Console, outcome: DetailsOutcome) -> None:
    result = outcome.result
    document = result.document
    console.print(Text.assemble((f"{outcome.handle}.{outcome.number}", "handle"), ("  ", ""),
                                (document.filename if document else f"document {result.document_id}", "bold")))
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(style="muted", no_wrap=True)
    table.add_column(overflow="fold")
    if document is not None:
        table.add_row("Path", Text(document.path))
        table.add_row("Type", Text(_type(result)))
        table.add_row("Size", Text(human_size(document.size)))
        table.add_row("Created", Text(_datetime(document.created_at)))
        table.add_row("Modified", Text(_datetime(document.modified_at)))
        content = (document.content_state or "not processed yet").replace("_", " ")
        if document.content_state_reason:
            content += f" ({document.content_state_reason.replace('_', ' ')})"
        table.add_row("Content", Text(content))
    matched = [item.description for item in result.evidence] or ["-"]
    table.add_row("Matched", Text("; ".join(matched)))
    for label in result.constraints:
        status = label.status.value.replace("_", " ") if label.status else "applied"
        table.add_row("Condition", Text(f"{_label(label.field, label.value, label.span)}: {status}"))
    if result.passages:
        table.add_row("Passage (OCR)" if _from_ocr(result) else "Passage",
                      Text(" ".join(result.passages[0].text.split())[:400]))
    console.print(table)
    if not outcome.exists:
        console.print(Text("This file is no longer at that path: it was moved or deleted since it was indexed.", "warn"))


# --- status, folders, exclusions ----------------------------------------------------------------

_LANE_WORDS = {"not_started": "not started", "starting": "starting", "idle": "idle", "scanning": "scanning folders",
               "maintaining": "checking the index", "processing": "reading files", "reconciling": "tidying the index",
               "waiting": "waiting for you", "paused": "paused", "stopped": "stopped"}
_MODEL_WORDS = {ModelState.NOT_LOADED: "installed check pending (loads on first search)", ModelState.LOADING: "loading",
                ModelState.READY: "ready", ModelState.MISSING: "not installed", ModelState.FAILED: "failed to load"}


def render_status(console: Console, outcome: StatusOutcome) -> None:
    index = outcome.index
    render_folders(console, index.folders)
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(style="muted", no_wrap=True)
    table.add_column(overflow="fold")
    content = index.content
    table.add_row("Files", Text(f"{index.files} in the index"))
    table.add_row("Content", Text(f"{content.get('content_indexed', 0)} readable, {content.get('metadata_only', 0)} "
                                  f"name and details only, {content.get('unsupported', 0)} unsupported type, "
                                  f"{content.get('stale_content', 0)} changed since read, "
                                  f"{content.get('not_processed', 0)} not read yet"))
    table.add_row("Queue", Text(f"{index.queued} waiting to be read, {index.failed} failed"
                                + (f", {index.awaiting_cleanup} being removed" if index.awaiting_cleanup else "")))
    if outcome.lane is not None:
        lane = outcome.lane
        background = _LANE_WORDS.get(lane.state.value, lane.state.value)
        if lane.paused and lane.state.value != "paused":
            background += " (pausing)"
        background += f"; last run {_datetime(lane.last_cycle_at)}"
        if lane.last_error:
            background += f"; last error: {lane.last_error}"
        table.add_row("Background", Text(background))
    source = {"store": "Syami's verified copy", "cache": "Hugging Face cache, not verified by Syami (/models)",
              "path": "a given folder"}.get(outcome.embedding_source or "", "")
    table.add_row("Search model", Text(f"{index.index_model or 'none'}: {_MODEL_WORDS[outcome.embedding]}"
                                       + (f" ({source})" if source else "")
                                       + ("; a new index is being built" if index.index_building else "")))
    table.add_row("Language model", Text(llm_line(outcome.llm)))
    console.print(table)


def llm_line(status) -> str:
    """One line on the language model (D-072, D-074): plain facts, no personality."""
    if status is None:
        return "status unavailable (see the log)"
    state = status.state.value
    name = status.model or "the language model"
    if state == "not_installed":
        return ("not installed. Import the model and its engine: /models import qwen3.5-4b-q4km, then "
                "/models import llama-cpp-b12774-cpu <folder>")
    if state == "off":
        extra = " (off by default on machines with 8 GB of RAM or less)" if status.low_memory_machine else ""
        return f"{name}: off{extra}. /llm on turns it on"
    if state == "ready":
        loaded = f", started in {status.load_seconds:.1f} s" if status.load_seconds else ""
        return (f"{name}: ready on {status.device}{loaded}; unloads after {status.idle_minutes:g} minutes unused")
    if state == "unavailable":
        return f"{name}: unavailable ({status.reason}). Search and commands work as usual"
    return f"{name}: installed, loads when needed"


def render_folders(console: Console, folders) -> None:
    if not folders:
        render_message(console, Message("no_folders"))
        return
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    table.add_column("#", justify="right", no_wrap=True, style="muted")
    table.add_column("Folder", overflow="fold", min_width=10)
    table.add_column("Files", justify="right", no_wrap=True)
    if console.width >= MEDIUM:
        table.add_column("Last scan", no_wrap=True, style="muted")
    for number, folder in enumerate(folders, 1):
        row = [Text(str(number)), Text(folder.path), Text(str(folder.documents))]
        if console.width >= MEDIUM:
            row.append(Text(_datetime(folder.last_scan_at) + _SCAN_NOTES.get(folder.last_scan_outcome or "", "")))
        table.add_row(*row)
    console.print(table)


_SCAN_NOTES = {"unreadable": " (some paths unreadable)", "stopped": " (stopped; continues next scan)",
               "failed": " (failed)"}


def render_llm(console: Console, outcome: LLMOutcome) -> None:
    if outcome.changed == "on":
        console.print(Text.assemble(("Language model on. ", "ok"), ("It loads the first time it is needed.", "muted")))
    elif outcome.changed == "off":
        console.print(Text.assemble(("Language model off. ", "ok"), ("Search and commands work as usual.", "muted")))
    elif outcome.changed == "unloaded":
        console.print(Text("Language model unloaded; it loads again when needed.", "ok"))
    if outcome.reason:
        console.print(Text(f"The language model can't run: {outcome.reason}.", "error"))
    console.print(Text(llm_line(outcome.status)))


def render_llm_test(console: Console, outcome: LLMTestOutcome) -> None:
    result = outcome.result
    style = "ok" if result.valid else "error"
    console.print(Text.assemble(("Self-test " + ("passed" if result.valid else "failed") + ": ", style),
                                (f"ready on {result.device} in {result.load_seconds:.1f} s; a structured request "
                                 f"took {result.request_seconds:.1f} s.", "")))
    console.print(Text(f"Reply: {result.reply}", "muted"))


def render_exclusions(console: Console, outcome: ExclusionsOutcome) -> None:
    if outcome.changed is not None:
        console.print(Text.assemble(("Updated ", "ok"), (outcome.changed["id"], "brand.soft"),
                                    (". It applies from the next scan, which has started.", "muted")))
    if outcome.removed is not None:
        console.print(Text.assemble(("Removed ", "ok"), (outcome.removed, "brand.soft"),
                                    (". Files it left out come back at the next scan, which has started.", "muted")))
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    table.add_column("Rule", no_wrap=True, style="brand.soft")
    table.add_column("On", no_wrap=True)
    table.add_column("Leaves out", overflow="fold")
    wide = console.width >= MEDIUM
    if wide:
        table.add_column("What", overflow="fold", style="muted")
    for rule in outcome.rules:
        on = "always" if rule.get("tier") == "mandatory" else "yes" if rule["enabled"] else "no"
        row = [Text(rule["id"]), Text(on), Text(", ".join(rule["patterns"]))]
        if wide:
            row.append(Text(rule["description"]))
        table.add_row(*row)
    console.print(table)


# --- models -----------------------------------------------------------------------------------------

_CAPABILITY_WORDS = {"embedding": "meaning-based search", "conversation": "conversation in plain language",
                     "runtime": "runs the language model",
                     "vision": "visual search", "ocr": "text in images"}


def render_models(console: Console, models) -> None:
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    # Ids are typed in commands (/models import <id>): never cut. Long licences wrap instead.
    table.add_column("Model", no_wrap=True, style="brand.soft",
                     min_width=max((len(info.entry.id) for info in models), default=5))
    table.add_column("For", overflow="fold")
    table.add_column("Size", no_wrap=True, justify="right")
    wide = console.width >= MEDIUM
    if wide:
        table.add_column("Licence", overflow="fold")
    table.add_column("State", overflow="fold")
    for info in models:
        entry = info.entry
        if info.installed is not None:
            state = Text(f"installed, verified {_date(info.installed.verified_at)}", "ok")
        elif info.legacy_copy is not None:
            state = Text("found on this computer", "warn")
        else:
            state = Text("not installed", "muted")
        row = [Text(entry.id), Text(_CAPABILITY_WORDS.get(entry.capability, entry.capability)),
               Text(human_size(entry.total_size))]
        if wide:
            row.append(Text(entry.licence))
        row.append(state)
        table.add_row(*row)
    console.print(table)
    console.print(Text("/models import <model> [path] copies a model in and checks it against its pinned "
                       "SHA-256; without a path it uses the copy found on this computer. Nothing is downloaded.",
                       "muted"))


def render_import_preview(console: Console, plan) -> None:
    """The consent details (ASSISTANT_TASKS_MODELS §13.2) before an import."""
    entry = plan.entry
    estimates = entry.estimates
    memory = f"about {estimates.get('memory_mb', 0) / 1000:.1f} GB RAM" if estimates.get("memory_mb") else "-"
    if estimates.get("vram_mb"):
        memory += f" (or about {estimates['vram_mb'] / 1000:.1f} GB GPU memory)"
    source = entry.source
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(style="muted", no_wrap=True)
    table.add_column(overflow="fold")
    table.add_row("Model", Text(f"{entry.name} ({entry.id})"))
    table.add_row("Unlocks", Text(_CAPABILITY_WORDS.get(entry.capability, entry.capability)))
    table.add_row("Revision", Text(entry.revision))
    table.add_row("Size", Text(f"{human_size(entry.total_size)} in {len(entry.files)} file{'s' if len(entry.files) > 1 else ''}"
                               f"; {human_size(plan.free_bytes)} free"))
    table.add_row("Memory", Text(memory))
    table.add_row("Licence", Text(entry.licence))
    table.add_row("Origin", Text(f"{source.get('repository', '')} ({source.get('kind', '').replace('_', ' ')})"))
    table.add_row("Copy from", Text(str(plan.source) + ("  (found on this computer)" if plan.discovered else "")))
    table.add_row("Into", Text(str(plan.destination)))
    console.print(Text("Import a model", "brand.soft"))
    console.print(table)
    console.print(Text("I'll copy the files into Syami's store and check each against its pinned SHA-256. "
                       "The source isn't changed and nothing is downloaded. Import? (yes/no)"))


# --- messages, help, banner ----------------------------------------------------------------------

_TIER_WORDS = {"mandatory": "a safety exclusion (always on)", "default": "a default rule",
               "user": "your exclusion"}


def render_workspaces(console: Console, outcome: WorkspacesOutcome) -> None:
    if outcome.changed == "switched":
        console.print(Text.assemble(("Switched to ", "ok"), (outcome.name or "", "bold"),
                                    (". Searches look here; background indexing carries on.", "muted")))
    elif outcome.changed == "created":
        created = next((s for s in outcome.workspaces if s.workspace.name == outcome.name), None)
        empty = created is None or not created.workspace.roots
        console.print(Text.assemble(("Created ", "ok"), (outcome.name or "", "bold"),
                                    (" and switched to it." + (" Add folders with /folders add <path>." if empty else ""),
                                     "muted")))
    elif outcome.changed == "renamed":
        console.print(Text.assemble(("Renamed it ", "ok"), (outcome.name or "", "bold"), (".", "")))
    if outcome.changed in ("switched", "created", "renamed"):
        return  # the confirmation is enough; /workspaces lists them all
    elif outcome.changed == "removed":
        console.print(Text.assemble(("Removed the workspace ", "ok"), (outcome.name or "", "bold"),
                                    (". Your files are untouched.", "muted")))
    if not outcome.workspaces:
        render_message(console, Message("no_workspaces"))
        return
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    table.add_column("#", justify="right", no_wrap=True, style="muted")
    table.add_column("Workspace", overflow="fold")
    table.add_column("Folders", justify="right", no_wrap=True)
    table.add_column("Files", justify="right", no_wrap=True)
    for number, summary in enumerate(outcome.workspaces, 1):
        name = Text(summary.workspace.name, "bold" if summary.active else "")
        if summary.active:
            name.append("  (active)", "brand.soft")
        table.add_row(Text(str(number)), name, Text(str(len(summary.workspace.roots))), Text(str(summary.documents)))
    console.print(table)
    if outcome.changed is None:
        console.print(Text("/workspaces use <name> switches · new <name> creates · info <name> shows one", "muted"))


def render_workspace_info(console: Console, info: WorkspaceInfo) -> None:
    summary = info.summary
    title = Text(summary.workspace.name, "bold")
    if summary.active:
        title.append("  (active)", "brand.soft")
    console.print(title)
    console.print(Text(f"{summary.documents} indexed files" + (" · indexing in the background" if info.indexing else ""),
                       "muted"))
    render_folders(console, info.folders)
    if info.exclusions:
        console.print(Text("Left out of this workspace only:", "brand.soft"))
        for rule in info.exclusions:
            console.print(Text.assemble(("  " + rule["id"] + "  ", "muted"), (", ".join(rule["patterns"]), "")))


def render_message(console: Console, message: Message) -> None:
    if message.code == "exclusion_why":
        data = message.data
        line = Text.assemble((data["path"], ""), (" is left out by ", ""), (data["rule"], "brand.soft"),
                             (f", {_TIER_WORDS.get(data['tier'], 'a rule')}", ""))
        if data.get("via"):
            line.append(f", because it is inside {data['via']}")
        console.print(line)
        if data.get("tier") == "user" and data.get("pattern"):
            console.print(Text(f"{data.get('reason', '')}: {data['pattern']}", "muted"))
        elif data.get("reason"):
            console.print(Text(data["reason"], "muted"))
        return
    if message.code == "clear":
        console.clear()
        return
    if message.code == "recovery_report":
        data = message.data
        console.print(Text(f"Syami was interrupted during a file task last time ({data['count']} step"
                           f"{'s' if data['count'] != 1 else ''}, task {data['tasks']}). Checked against the disk; "
                           "nothing was repeated or continued:", "warn"))
        for line in data.get("lines", []):
            console.print(Text("  " + line, "muted"))
        if data.get("attention"):
            console.print(Text(f"Task {data['attention']} needs your choice: /finish <#> completes it, /undo <#> "
                               "reverses it. /history lists tasks.", "warn"))
        return
    if message.code == "help":
        render_help(console)
        return
    if message.code == "task_unavailable":
        text = copy.task_unavailable(message.data.get("task", "change"))
    elif message.code == "action_unavailable":
        text = copy.action_unavailable(message.data["action"], message.data["handle"], message.data["number"])
    elif message.code == "chat":
        text = copy.chat_reply(message.data.get("text", ""), message.data.get("style"))
    elif message.code == "out_of_scope":
        data = message.data
        text = copy.out_of_scope(data.get("style"), data.get("answer"), data.get("streak", 1), data.get("tease", False))
    elif message.code == "habit_offer":
        console.print(Text(copy.habit_offer(message.data), "brand.soft"))
        return
    elif message.code == "habit_learned":
        console.print(Text(copy.habit_learned(message.data), "ok"))
        return
    else:
        template = copy.MESSAGES.get(message.code, message.code)
        try:
            text = template.format(**message.data)
        except (KeyError, IndexError):
            text = template
    console.print(Text(text, "error" if message.error else ""))


_SOURCE_WORDS = {"stated": "you said so", "confirmed": "you accepted a suggestion", "inferred": "learned from use"}


def render_memory(console: Console, outcome) -> None:
    """`/memory`: what Syami remembers, where each value came from, this session's one-time style, learning."""
    from syami.application.preferences import KEYS

    memory = outcome.memory
    if outcome.note:
        console.print(Text(outcome.note, "ok"))
    console.print(Text.assemble(("Memory", "bold"), ("  ·  kept in Syami's settings.json, on this computer", "muted")))
    if memory.values:
        table = Table(box=None, pad_edge=False, expand=False, header_style="muted")
        for column in ("Preference", "Value", "From", "Updated"):
            table.add_column(column, no_wrap=column != "From")
        for key in KEYS:
            if key in memory.values:
                entry = memory.values[key]
                table.add_row(Text(key, "brand.soft"), Text(entry.value), Text(_SOURCE_WORDS.get(entry.source, entry.source)),
                              Text(entry.updated.replace("T", " ")[:16], "muted"))
        console.print(table)
    else:
        console.print(Text("Nothing saved yet: Syami uses its defaults (normal replies, a little humour, brief "
                           "explanations, English; it asks how to organise).", "muted"))
    if memory.personality is not None:
        console.print(Text.assemble(("Saved personality: ", "brand.soft"), (memory.personality.summary(), ""),
                                    ("  (/memory forget personality removes it)", "muted")))
    if outcome.personality is not None:
        console.print(Text.assemble(("This chat's personality (not saved): ", "brand.soft"),
                                    (outcome.personality.summary(), "")))
    if outcome.session:
        console.print(Text("For this session only (not saved): " +
                           ", ".join(copy.style_words(k, v) for k, v in outcome.session.items()) + ".", "muted"))
    waiting = [o.split("=", 1) for o in memory.learning.offered if o.split("=", 1)[0] not in memory.values]
    if waiting:
        console.print(Text("Suggested from your habits (not saved): " + ", ".join(
            f"/memory set {key} {value}" for key, value in waiting), "muted"))
    if memory.learning.dismissed:
        console.print(Text("Dismissed (not suggested or learned): " + ", ".join(
            d.replace("=", " ") for d in memory.learning.dismissed) + "  ·  /memory reconsider", "muted"))
    console.print(Text.assemble(("Learning: ", "muted"), ("paused" if memory.learning_paused else "on", "warn" if
                                memory.learning_paused else "ok"),
                                (" (saved preferences apply either way)" if memory.learning_paused else "", "muted")))
    console.print(Text("/memory set <preference> <value>  ·  /memory forget <preference>  ·  /memory clear  ·  "
                       "/memory pause | resume", "brand.soft"))
    console.print(Text("  ·  ".join(f"{key}: {' | '.join(values)}" for key, values in KEYS.items()), "muted"))


def render_personality(console: Console, outcome) -> None:
    """A personality request (D-111): the traits in force are shown from the validated profile, never from model text."""
    if outcome.action == "set" and outcome.profile is not None:
        console.print(Text.assemble(("Personality for this chat: ", "ok"), (outcome.profile.summary(), "")))
        if not outcome.asking_to_save:
            console.print(Text("It isn't saved. \"Go back to your normal personality\" undoes it; \"from now on, always "
                               "behave this way\" offers to keep it.", "muted"))
    elif outcome.note:
        console.print(Text(outcome.note, "warn" if outcome.action in ("failed", "needs_model") else "ok"))
        if outcome.action == "restore" and outcome.profile is not None:
            console.print(Text(outcome.profile.summary(), "muted"))
    if outcome.asking_to_save and outcome.profile is not None:
        console.print(Text(f"Save this as your default personality ({outcome.profile.summary()})? It would apply in "
                           "every chat until you change it. Type yes to save, or no.", "brand.soft"))


def render_preference(console: Console, outcome) -> None:
    for line in copy.preference_ack(outcome.saved, outcome.session_only, outcome.style):
        console.print(Text(line, "ok" if line.startswith("Memory updated") else ""))


def render_help(console: Console) -> None:
    console.print(Text(copy.HELP_INTRO))
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(style="brand.soft", no_wrap=True)
    table.add_column(overflow="fold")
    for command, meaning in copy.HELP_COMMANDS:
        table.add_row(Text(command), Text(meaning))
    console.print(table)


def render_banner(console: Console, greeting: str = copy.GREETING) -> None:
    """The start-up identity in text: wordmark, tagline, greeting. No counts or diagnostics."""
    console.print()
    console.print(Text.assemble(("Syami", "brand"), (" ✦", "flame")))
    console.print(Text(copy.TAGLINE, "muted"))
    console.print()
    console.print(Text(greeting, "brand.soft"))
