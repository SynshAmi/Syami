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
from functools import lru_cache
import logging
import ntpath
import os
from pathlib import PureWindowsPath

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from syami.application.search.labels import describe_value
from syami.application.session.coordinator import (
    MATCHES_PER_PAGE,
    match_count,
    page_end,
    CleanupOutcome,
    DuplicatesOutcome,
    EvidenceOutcome,
    FolderTreeOutcome,
    DetailsOutcome,
    ExclusionsOutcome,
    FolderAdded,
    FolderRemoved,
    FoldersOutcome,
    HistoryOutcome,
    ImportPreview,
    InstallPreview,
    ModelsInstalled,
    LLMEnablePreview,
    LLMOutcome,
    PassageOutcome,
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
WIDE, MEDIUM = 100, 76

logger = logging.getLogger(__name__)

_GROUP_HEADINGS = {
    ResultGroup.ALTERNATIVE: "Also relevant, but missing something you preferred",
    ResultGroup.BROADER: "Broader matches (preferences relaxed)",
    ResultGroup.STALE_CONTENT: "Changed since Syami last read them (the new content isn't read yet)",
}
_FIELD_NAMES = {"type": "type", "extension": "type", "created": "created", "modified": "modified",
                "folder": "folder", "size": "size", "name": "name"}
_RELEVANCE_STYLE = {"high": "ok", "medium": "", "low": "muted", "exact": "ok", "filter": "", "visual": ""}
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
    elif isinstance(outcome, PassageOutcome):
        render_passage(console, outcome)
    elif isinstance(outcome, EvidenceOutcome):
        render_evidence(console, outcome)
    elif isinstance(outcome, FolderTreeOutcome):
        render_folder_tree(console, outcome)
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
            console.print(Text("Preparing it for search in the background; /status shows progress.", "muted"))
    elif isinstance(outcome, FolderRemoved):
        removal = outcome.removal
        console.print(Text.assemble(("Removed ", "ok"), (removal.folder.path, ""),
                                    (f" from Syami ({removal.documents_removed} files). ", ""),
                                    ("Your files are untouched.", "muted")))
        if removal.pending_vector_cleanup:
            console.print(Text("Syami finishes tidying up its search data in the background.", "muted"))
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
            (f" ({outcome.documents} files)? Your files are not touched, and files another workspace "
             f"includes stay searchable. {copy.gone_rules(outcome.rules)}(yes/no)", "")))
    elif isinstance(outcome, ModelsOutcome):
        render_models(console, outcome.models, outcome.details)
    elif isinstance(outcome, ImportPreview):
        render_import_preview(console, outcome.plan)
    elif isinstance(outcome, InstallPreview):
        render_install_preview(console, outcome.plan)
    elif isinstance(outcome, ModelsInstalled):
        render_installed(console, outcome)
    elif isinstance(outcome, RemovePreview):
        entry = outcome.entry
        console.print(Text.assemble(("Remove ", ""), (entry.name, "bold"), (f" ({human_size(entry.total_size)}) from "
                                    "Syami's model store? Any copy it was imported from is not touched. (yes/no)", "")))
    elif isinstance(outcome, ModelImported):
        console.print(Text.assemble(("Installed ", "ok"), (outcome.entry.name, "bold"),
                                    (": checked, every file is exactly as published.", "")))
        if outcome.entry.capability == "embedding":
            console.print(Text("Syami uses this verified copy from the next session.", "muted"))
    elif isinstance(outcome, ModelVerified):
        if outcome.result.ok:
            console.print(Text.assemble(("Verified ", "ok"), (outcome.entry.name, "bold"),
                                        (": every file is exactly as published.", "")))
        else:
            console.print(Text(f"{outcome.entry.name} failed verification: {', '.join(outcome.result.problems)}. "
                               "Syami won't use it until it's repaired: " + _repair(outcome.entry), "error"))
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
            return f"{int(value)} byte{'' if value == 1 else 's'}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} bytes"


BREADCRUMB = " › "


def folder_label(path: str, roots: tuple[str, ...] = ()) -> str:
    """The containing folder for the results table, relative to the indexed folder it is in
    ("Documents › College › NLP"), with separators that wrap cleanly. Display only: `details`
    shows the exact path."""
    return _folder_label(ntpath.dirname(path), roots, os.path.expanduser("~"))


@lru_cache(4096)  # a long list has few folders and thousands of files in them
def _folder_label(folder: str, roots: tuple[str, ...], own: str) -> str:
    parent = PureWindowsPath(folder)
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
    home = PureWindowsPath(own)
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


def relevance(result: SearchResult) -> str:
    """The match label (D-131): "high", "medium" or "low" from the result's evidence strength, measured against
    graded relevance on development data (application/search/confidence.py; results.md D-131): strong evidence was
    relevant 99.9 % of the time there, good 91 %, weak 1.5 %. Results that are not a relevance ranking get no such
    label: "filter" (they satisfy the file details asked for), "exact" (an exact name) or "visual" (a picture
    search; its scores are not calibrated)."""
    if result.strength is not None:
        return {"strong": "high", "good": "medium", "weak": "low"}[result.strength]
    if result.identity_tier in _IDENTITY:
        return "exact"
    if not result.evidence and not result.passages and result.final_score:
        return "visual"
    return "filter"


def _strength_text(result: SearchResult) -> str:
    """Why, in plain words: the evidence behind the label, never more than what was found."""
    if result.strength is not None:
        return ", ".join(result.strength_why)
    label = relevance(result)
    if label == "filter":
        return "matches the file details"
    if label == "visual":
        return "what the picture shows"
    return _match(result)


_WHY = {"exact name": "its exact name", "exact path": "its exact path", "identifier": "its identifier",
        "name": "its name", "content": "its contents", "OCR text": "the text in the picture", "phrase": "the exact phrase",
        "details": "its type or date", "visual": "what the picture shows"}


def best_match_line(result: SearchResult) -> Text:
    """"Best match: notes.txt (all your words, a passage close in meaning)", from the evidence found."""
    name = result.document.filename if result.document else f"document {result.document_id}"
    why = _strength_text(result)
    return Text.assemble(("Best match: ", "brand.soft"), (name, "bold"), (f" ({why})" if why else "", "muted"))


def _from_ocr(result: SearchResult) -> bool:
    return any((p.unit_type or "").startswith("ocr") for p in result.passages)


def _label(field: str, value, span: str = "") -> str:
    name = _FIELD_NAMES.get(field, field)
    text = f"{name} {describe_value(field, value)}"
    return f"{text} (“{span}”)" if span else text


def match_cell(result: SearchResult) -> Text:
    """The Match column (D-134): the label and the kinds of evidence, "high · name, content"; the full reasons are
    in `what matches?` and `details`."""
    if result.strength is None:
        return Text(_strength_text(result), "muted")  # "exact name", "matches the file details": already short
    label = relevance(result)
    evidence = _match(result)
    return Text.assemble((label, _RELEVANCE_STYLE[label]),
                         (f" · {evidence}" if evidence not in ("-", label) else "", "muted"))


def results_table(results: list[tuple[int, SearchResult]], width: int, date_basis: str,
                  roots: tuple[str, ...] = (), ranked: bool = True) -> Table:
    """A table from WIDE columns; narrower, one two-line card per file (D-134: dropping columns hid the match and
    the date, and the folder still broke across lines at 80 columns)."""
    def facts(result: SearchResult) -> dict[str, Text]:
        document = result.document
        return {"name": Text(document.filename if document else f"document {result.document_id}"),
                "folder": Text(folder_label(document.path, roots) if document else ""),
                "type": Text(_type(result)),
                "date": Text(_date((document.created_at if date_basis == "created" else document.modified_at)
                                   if document else 0)),
                "match": match_cell(result)}

    if width < WIDE:
        cards = Table.grid(padding=(0, 1))
        cards.add_column(justify="right", no_wrap=True, style="muted")
        cards.add_column(overflow="fold")
        for number, result in results:
            cell = facts(result)
            meta = Text(" · ", "muted").join(c for c in (cell["folder"], cell["type"], cell["date"]) if c.plain)
            meta.stylize("muted")
            cards.add_row(Text(str(number)), Text.assemble(cell["name"], "\n", meta, Text(" · ", "muted"),
                                                           cell["match"]))
        return cards
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    table.add_column("#", justify="right", no_wrap=True, style="muted")
    table.add_column("Name", overflow="fold", min_width=8, ratio=3)
    table.add_column("Folder", overflow="fold", min_width=6, ratio=2, style="muted")
    table.add_column("Type", no_wrap=True)
    table.add_column("Created" if date_basis == "created" else "Modified", no_wrap=True, min_width=10)
    table.add_column("Match", overflow="fold", ratio=1)
    for number, result in results:
        cell = facts(result)
        table.add_row(Text(str(number)), cell["name"], cell["folder"], cell["type"], cell["date"], cell["match"])
    return table


# --- search -------------------------------------------------------------------------------------

def _marked(folders, left_out) -> str:
    """Folder names as they are on disk, with the ones an exclusion leaves out marked."""
    return ", ".join(name + (" (left out)" if name in left_out else "") for name in folders)


def render_search(console: Console, outcome: SearchOutcome, paged: bool = True) -> None:
    _render_search(console, outcome, paged)
    if outcome.then:
        if outcome.none_of:
            console.print(Text(f"There are no {outcome.none_of} here.", "brand.soft"))
        console.print(Text(f"Those are files that look related to {outcome.subject}, best first; Syami doesn't decide alone which belong. Say which: "
                           f"{outcome.then.replace('these', '1-3', 1)}" + (f"   Only that file type: {outcome.exact}" if outcome.exact else ""), "brand.soft"))


def _render_search(console: Console, outcome: SearchOutcome, paged: bool = True) -> None:
    """One page of results. `paged=False` (one-shot `syami search`, where no `next` can follow): every match."""
    result_set = outcome.result_set
    response = result_set.response
    width = console.width

    if response.state is ResponseState.CLARIFICATION_REQUIRED and response.clarification is not None:
        render_clarification(console, outcome)
        return

    if outcome.shown_search and not outcome.start:
        console.print(Text.assemble(("Searching: ", "muted"), (outcome.shown_search, "brand.soft")))
    if outcome.folder and not outcome.start:  # a folder's contents (D-135): its subfolders, then its files below
        files = len(response.results)
        console.print(Text.assemble((outcome.folder, "brand.soft"), (" · ", "muted"),
                                    f"{len(outcome.folders)} folder{'s' if len(outcome.folders) != 1 else ''}, "
                                    f"{files} file{'s' if files != 1 else ''}"))
        if outcome.folders:
            console.print(Text("Folders: " + _marked(outcome.folders, outcome.folders_left_out), "muted"))
        if not files:
            console.print(Text("No files directly in it.", "muted"))
            return
    count = len(response.results)
    start = min(outcome.start, count)
    matches = match_count(response)
    end = matches if not paged and response.confident_count else page_end(response, start)
    header = Text.assemble((result_set.handle, "handle"), (" · ", "muted"))
    if result_set.derivation:
        header.append(f"from {result_set.derivation}", "brand.soft")
        header.append(" · ", "muted")
    if result_set.kind == "complete":
        current = outcome.checked is None or bool(outcome.checked.at) and not outcome.checked.looking and not outcome.checked.gaps
        header.append("complete list" if current else "list so far", "brand.soft")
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
    confident = response.confident_count
    if confident is not None and count:  # D-131: only what is backed by evidence is counted
        header.append(f"{confident} match{'es' if confident != 1 else ''}" if confident else "no confident match")
    else:
        header.append(f"{count} result{'s' if count != 1 else ''}")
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
        ranked = result_set.kind != "complete"
        confident = response.confident_count
        if confident == 0 and not start:  # D-131: nothing is backed by evidence: said, not dressed up as matches
            console.print(Text.assemble(("No confident match for ", ""), (f"“{result_set.search_text}”", "bold"),
                                        (". The closest files, probably unrelated:", "")))
        elif ranked and not start and response.results[0].group is not ResultGroup.ALTERNATIVE \
                and relevance(response.results[0]) != "filter":  # a list by file details has no best match
            console.print(best_match_line(response.results[0]))
        weak_heading = confident is not None and confident > 0
        for group, rows in groups:
            if group in _GROUP_HEADINGS:
                console.print(Text(_GROUP_HEADINGS[group], "brand.soft"))
                reason = rows[0][1].alternative_reason if group is ResultGroup.ALTERNATIVE else None
                if reason:
                    console.print(Text(reason, "muted"))
            strong_rows = [row for row in rows if row[1].strength != "weak"] if weak_heading else rows
            weak_rows = [row for row in rows if row[1].strength == "weak"] if weak_heading else []
            if strong_rows:
                console.print(results_table(strong_rows, width, date_basis, outcome.roots, ranked))
            if weak_rows:
                console.print(Text("Weaker matches (few of your words, not close in meaning):", "muted"))
                console.print(results_table(weak_rows, width, date_basis, outcome.roots, ranked))
                weak_heading = False  # said once
    else:
        console.print(Text("Nothing matches that." if response.state is ResponseState.NO_RESULTS else "No results."))
        if outcome.incomplete is not None:
            console.print(Text(incomplete_words(*outcome.incomplete), "muted"))
        if outcome.elsewhere:
            render_elsewhere(console, outcome)
        elif outcome.offer_all:
            console.print(Text.assemble((f"Not in {result_set.workspace}. ", "muted"),
                                        (f"/search all {result_set.search_text}", "brand.soft"),
                                        (" looks in every workspace.", "muted")))

    on_first_page = not start
    if outcome.checked is not None and on_first_page:
        console.print(Text(copy.list_checked(outcome.checked, _datetime(outcome.checked.at)), "muted"))
    for reading in response.alternative_readings if on_first_page else ():
        console.print(Text.assemble(("Note: ", "muted"), (reading.text, ""), ("  ", ""), (reading.syntax, "brand.soft")))
    if response.broader_search_available and on_first_page:
        relaxable = ", ".join(_label(c.field, c.value, c.span) for c in response.broader_search_available)
        console.print(Text.assemble(("/broader", "brand.soft"), (" relaxes: ", "muted"), (relaxable, "")))
    shown: set[str] = set()
    for degradation in response.degraded:
        logger.info("Limited search (%s): %s", degradation.component, degradation.effect)  # the technical detail
        words = degradation_words(degradation.component)
        if words not in shown:
            shown.add(words)
            console.print(Text.assemble(("Limited search: ", "warn"), (words, "")))
    for warning in response.warnings:
        console.print(Text(warning, "muted"))
    if start or end < matches or not matches and end < count:
        # Files that match less closely are never counted: they are only the nearest ones, however many there are.
        total = (f" of {matches} match{'es' if matches != 1 else ''}" if confident and start < matches
                 else f" of {count}" if confident is None else "")
        turns = [word for word, possible in (("next", end < (matches if start < matches else count)), ("previous", start))
                 if possible and paged]
        console.print(Text(f"Showing {start + 1}–{end}{total}."
                           + (f" {' or '.join(turns)} turns the page." if turns else ""), "muted"))
    if start < matches == end < count and paged:
        console.print(Text("more also shows files that match less closely.", "muted"))
    if count and result_set.handle == "R1" and not start:  # said once per session (D-129); /help has it all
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
        table.add_row("Content", Text(content_words(document.content_state, document.content_state_reason)))
    if result.evidence:  # a list put together by hand or by type matched nothing
        table.add_row("Matched", Text("; ".join(item.description for item in result.evidence)))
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

_LANE_WORDS = {"not_started": "starting", "starting": "getting ready", "idle": "idle",
               "scanning": "looking for new and changed files", "maintaining": "getting ready",
               "processing": "preparing your files for search", "reconciling": "tidying up",
               "waiting": "paused while you work", "paused": "paused (/resume continues)", "stopped": "stopped"}
_MODEL_WORDS = {ModelState.NOT_LOADED: "available (it starts with your first search)",
                ModelState.LOADING: "getting ready",
                ModelState.READY: "ready",
                ModelState.MISSING: "not set up: run setup.cmd in Syami's folder (needs the network once). "
                                    "Search by names, words and dates works meanwhile",
                ModelState.FAILED: "couldn't start (details in Syami's log). Search by names, words and dates "
                                   "still works"}

# What a limited search means for the results, for each part that could not run (the technical detail is logged
# and kept in `syami search --json`).
_DEGRADATION_WORDS = {
    "planning": "I couldn't fully work out that request, so I searched for your words as typed.",
    "lancedb": "Syami is updating its search data, so only file names and folders were searched this time.",
    "embedding": "Search by meaning isn't available right now; the results match your words.",
    "title_vector": "Search by meaning isn't available right now; the results match your words.",
    "content_vector": "Search by meaning isn't available right now; the results match your words.",
    "title_bm25": "Matching words in file names didn't work this time; other matches are shown.",
    "content_bm25": "Matching words inside files didn't work this time; other matches are shown.",
    "quote_verification": "Exact phrases couldn't be checked right now, so files are shown only once their "
                          "phrase is confirmed. Try again in a moment.",
}


def degradation_words(component: str) -> str:
    return _DEGRADATION_WORDS.get(component, "part of the search didn't work this time; the results may be "
                                             "incomplete. Details are in Syami's log.")


_CONTENT_WORDS = {"content_indexed": "read: found by its contents",
                  "metadata_only": "found by name and details only",
                  "unsupported": "a type Syami can't read: found by name and details",
                  "stale_content": "changed since Syami last read it (it reads it again soon)"}
_REASON_WORDS = {"extraction_failed": "it couldn't be read",
                 "timeout": "it took too long to read",
                 "source_unavailable": "it couldn't be opened (a removed drive, or in use)",
                 "cloud_only": "it is only in the cloud (Syami never downloads files)",
                 "embedding_model_unavailable": "search by meaning wasn't set up when it was read"}


def content_words(state: str | None, reason: str | None) -> str:
    from syami.domain.document import NO_TEXT_REASONS

    text = _CONTENT_WORDS.get(state or "", "not read yet")
    if reason:
        text += f" ({NO_TEXT_REASONS.get(reason) or _REASON_WORDS.get(reason) or reason.replace('_', ' ')})"
    return text


def _count(n: int, singular: str, plural: str | None = None) -> str:
    """"1 file", "2 files": a number with the right form of its noun."""
    return f"{n:,} {singular if n == 1 else (plural or singular + 's')}"


def unread_words(unread) -> list[str]:
    """The files Syami couldn't read, by what happens next (D-122): a try is scheduled, or the retry limit is
    reached; and the unread or unsupported files whose names are not in search yet. "Found by name" is said only
    when every such name is in search."""
    from syami.application.documents.lifecycle import MAX_ATTEMPTS

    named = "found by name; " if not unread.names_waiting else ""
    words = []
    if unread.retrying:
        words.append(f"{unread.retrying:,} couldn't be read yet ({named}Syami tries again later)")
    if unread.gave_up:
        words.append(f"{unread.gave_up:,} couldn't be read after {MAX_ATTEMPTS} tries ({named}not tried again "
                     "unless the file changes)")
    if unread.names_waiting:
        words.append(f"{_count(unread.names_waiting, 'file')} Syami can't read "
                     f"{'are' if unread.names_waiting != 1 else 'is'} being added to name search (found by exact "
                     "name meanwhile)")
    return words


def reading_words(reading, now: float | None = None) -> str:
    """A file that has taken a while (D-122): its name, size, the step and for how long. No percentage: only the
    step is known."""
    import time

    seconds = max(0, int((now if now is not None else time.time()) - reading.started_at))
    taken = f"{seconds} s" if seconds < 120 else f"{seconds // 60} min"
    step = {"checking": "checking it is unchanged", "extracting": "taking out its text",
            "chunking": "splitting its text into passages",
            "embedding": (f"preparing {_count(reading.passages, 'passage')} for search" if reading.passages
                          else "preparing it for search")}.get(reading.step, reading.step)
    return f"a large file is taking a while: {reading.filename} ({human_size(reading.size)}), {step} ({taken} so far)"



def render_status(console: Console, outcome: StatusOutcome) -> None:
    index = outcome.index
    render_folders(console, index.folders)
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(style="muted", no_wrap=True)
    table.add_column(overflow="fold")
    coverage = index.coverage
    table.add_row("Files", Text(f"{index.files:,} found"))
    # Each file is counted once (S7): files still to prepare and those that couldn't be read are under Progress.
    ready = [f"{coverage.get('content', 0):,} by their contents"]
    for key, words in (("details", "by name and details only (no readable text)"),
                       ("unsupported", "by name and details (a type Syami can't read)"),
                       ("other", "by name for now")):
        if coverage.get(key, 0):
            ready.append(f"{coverage[key]:,} {words}")
    table.add_row("Searchable", Text("; ".join(ready)))
    discovery = discovery_words(index.folders)
    if index.queued or index.failed or index.awaiting_cleanup or index.held or discovery or index.unread.names_waiting:
        progress = []
        if index.queued:
            estimate = remaining_words(index.remaining_seconds)
            progress.append(f"{_count(index.queued, 'file')} still to prepare (found by exact name meanwhile"
                            + (f"; {estimate}" if estimate else "") + ")")
        progress += discovery
        progress += unread_words(index.unread)
        if index.awaiting_cleanup:
            progress.append(f"{_count(index.awaiting_cleanup, 'removed file')} being cleared from search")
        if index.held:
            progress.append(f"{_count(index.held, 'missing file')} kept for about a day in case "
                            f"{'they were' if index.held != 1 else 'it was'} moved (not shown in searches)")
        table.add_row("Progress", Text("; ".join(progress)))
    else:
        table.add_row("Progress", Text("all files are ready", "ok"))
    if outcome.indexing_elsewhere:
        table.add_row("Activity", Text("another Syami window keeps your files up to date (this one takes over when "
                                       "it closes)"))
    elif outcome.lane is not None:
        lane = outcome.lane
        background = _LANE_WORDS.get(lane.state.value, lane.state.value)
        if lane.paused and lane.state.value != "paused":
            background += " (pausing)"
        if lane.last_cycle_at:
            background += f"; last finished {_datetime(lane.last_cycle_at)}"
        if outcome.reading is not None:
            background += "; " + reading_words(outcome.reading)
        if lane.last_error:
            background += "; the last round hit a problem (details in Syami's log)"
        table.add_row("Activity", Text(background))
    table.add_row("Search by meaning", Text(_MODEL_WORDS[outcome.embedding]
                                            + ("; Syami is rebuilding its search data after an update (search "
                                               "keeps working meanwhile)" if index.index_building else "")))
    table.add_row("Language model", Text(llm_line(outcome.llm)))
    for label, text, style in storage_lines(outcome.storage):
        table.add_row(label, Text(text, style))
    console.print(table)


START_FOLDERS_SHOWN = 5


def render_workspace_start(console: Console, start) -> None:
    """The session's start-up lines about the active workspace (D-121; coordinator.WorkspaceStart): restored or new,
    its folders, its files by category (each once, as at this moment) and what Syami is doing with them. "Ready" only
    when every folder's look through has finished and nothing waits to be read."""
    if start is None:
        return
    workspace, progress = start.workspace, start.progress
    if start.restored:
        console.print(Text.assemble(("Restored workspace ", ""), (workspace.name, "brand.soft"),
                                    (f" (set up {_datetime(workspace.created_at)[:10]}; /workspaces switches or changes "
                                     "it)", "muted")))
    else:
        console.print(Text.assemble(("Workspace ", ""), (workspace.name, "brand.soft")))
    folders = [folder.path for folder in progress.folders]
    for path in folders[:START_FOLDERS_SHOWN]:
        console.print(Text("  " + path))
    if len(folders) > START_FOLDERS_SHOWN:
        console.print(Text(f"  … and {len(folders) - START_FOLDERS_SHOWN} more (/folders lists them)", "muted"))
    coverage = progress.coverage
    if progress.files:
        parts = [f"{coverage['content']:,} searchable by their contents"] if coverage.get("content") else []
        by_name = coverage.get("details", 0) + coverage.get("unsupported", 0) + coverage.get("other", 0)
        if by_name:
            parts.append(f"{by_name:,} by name and details only")
        if coverage.get("waiting"):
            parts.append(f"{coverage['waiting']:,} waiting to be read")
        if progress.unread.retrying:
            parts.append(f"{progress.unread.retrying:,} couldn't be read yet (tried again later)")
        if progress.unread.gave_up:
            parts.append(f"{progress.unread.gave_up:,} couldn't be read (not tried again unless changed)")
        console.print(Text(f"  {_count(progress.files, 'file')} found: " + " · ".join(parts), "muted"))
    complete = progress.stage == "ready" and progress.outcome == "complete" and not progress.unread.names_waiting
    console.print(Text("  " + _start_activity(start), "ok" if complete else "muted"))
    if any(folder.last_scan_outcome == "unreadable" for folder in progress.folders):
        console.print(Text("  Some paths couldn't be read at the last check; their files are kept as they were.",
                           "muted"))


def _start_activity(start) -> str:
    progress = start.progress
    folders = "these folders" if len(progress.folders) != 1 else "this folder"
    live = " /status shows live progress."
    if progress.stage == "no_folders":
        return "This workspace has no folders yet: /folders add <path> adds one."
    if start.indexing_elsewhere and progress.stage != "ready":
        return "Syami is already preparing these files in another window or in the background; this window searches what is done so far."
    if progress.stage == "not_started":
        return f"Syami hasn't looked through {folders} yet; it starts now, in the background.{live}"
    if progress.stage == "first_look":
        found = f" ({progress.files:,} files found so far)" if progress.files else ""
        return (f"The first look through {folders} isn't finished{found}; it continues now, in the background. Files "
                f"can be found by their exact name as soon as they are listed.{live}")
    if progress.stage == "looking":
        return f"Finishing a look through {folders} that was interrupted; more files may turn up.{live}"
    if progress.stage == "reading":
        estimate = remaining_words(progress.remaining_seconds)
        return (f"Reading the waiting files in the background" + (f" ({estimate})" if estimate else "")
                + f"; they're found by their exact name meanwhile.{live}")
    return _ready_words(progress)


def _ready_words(progress) -> str:
    """Nothing waits to be read: complete, or which files couldn't be read and what happens to them (D-122)."""
    unread = progress.unread
    if progress.outcome == "complete":
        if unread.names_waiting:
            return (f"Every file has been looked at; the names of {_count(unread.names_waiting, 'file')} Syami can't "
                    "read are being added to search. Syami looks for changes in the background.")
        return "All files were ready at the last check; Syami looks for changes in the background."
    failed = progress.coverage.get("failed", 0)
    them = "them" if failed != 1 else "it"
    if progress.outcome == "retrying":
        return (f"Every other file was ready at the last check; {_count(failed, 'file')} couldn't be read, and Syami "
                f"tries {them} again later. /status has the details.")
    named = "; found by name" if not unread.names_waiting else "; found by exact name for now"
    return (f"Finished at the last check, except {_count(failed, 'file')} Syami couldn't read (not tried again unless "
            f"{'they change' if failed != 1 else 'it changes'}{named}). /status has the details.")


def incomplete_words(waiting: int, looking: bool) -> str:
    """Why an empty search is not the last word (S7): what is still being prepared or found."""
    parts = []
    if waiting:
        parts.append(f"{waiting:,} file{'s' if waiting != 1 else ''} here {'are' if waiting != 1 else 'is'} still "
                     "being read (found by exact name meanwhile)")
    if looking:
        parts.append("Syami is still looking through folders here")
    return "Not everything is searchable yet: " + "; ".join(parts) + ". Try again later."


def render_passage(console: Console, outcome: PassageOutcome) -> None:
    """A follow-up about one result (D-129): where it says it, and nothing else (the list is not repeated)."""
    import re as _re

    name = outcome.result.document.filename if outcome.result.document is not None else "that file"
    quoted = f"“{outcome.terms}”"
    if not outcome.readable:
        console.print(Text(f"Syami hasn't read the text of {name} (it is not readable, or not prepared yet), so it "
                           "can't look inside it.", "muted"))
        return
    if not outcome.excerpts:
        console.print(Text.assemble((quoted, "bold"), (f" isn't mentioned in {name}", ""),
                                    (" (in the text Syami could read).", "muted")))
        return
    places = [where for where, _ in outcome.excerpts if where]
    head = f" is mentioned in {name}" + (f", {', '.join(places)}" if places else "") + ":"
    console.print(Text.assemble((quoted, "bold"), (head, "")))
    words = [w for w in _re.findall(r"\w+", outcome.terms) if len(w) > 2]
    for where, excerpt in outcome.excerpts:
        line = Text(f"  {where + ': ' if where and len(outcome.excerpts) > 1 else ''}{excerpt}")
        for word in words:
            stem = word[:-1] if len(word) > 3 and word.lower().endswith("s") else word
            line.highlight_regex(_re.compile(r"\b" + _re.escape(stem) + r"\w*", _re.I), "bold")
        console.print(line)
    console.print(Text(f"details {outcome.handle}.{outcome.number} shows the file; open {outcome.number} opens it.",
                       "muted"))


_HOW = {"words": "", "meaning": "no search word appears in it; its closest passage in meaning:",
        "name": "only its name or details matched; no passage in its text does",
        "unreadable": "its text isn't stored (not readable, or not prepared yet), so there is nothing to show",
        "filter": ""}


def render_evidence(console: Console, outcome: EvidenceOutcome) -> None:
    """"What matches?" (D-131): each shown result's own stored text, or a plain statement that there is none."""
    import re as _re

    if outcome.filters:
        console.print(Text.assemble(("Every file in ", ""), (outcome.handle, "handle"),
                                    (f" matches: {'; '.join(outcome.filters)}. ", ""),
                                    ("It is a complete list, not a ranking.", "muted")))
        return
    console.print(Text.assemble(("Why ", ""), (outcome.handle, "handle"), (" matched ", ""),
                                (f"“{outcome.search_text}”", "bold"),
                                (f" ({len(outcome.items)} of {outcome.total} shown):", "muted")))
    if all(item.result.strength == "weak" for item in outcome.items):
        console.print(Text("None is a confident match; these are the closest.", "muted"))
    words = [w for w in _re.findall(r"\w+", outcome.words) if len(w) > 2]
    for item in outcome.items:
        name = item.result.document.filename if item.result.document is not None else f"document {item.result.document_id}"
        console.print(Text.assemble((f"{item.number:>2}  ", "muted"), (name, "bold"),
                                    (f"  {_HOW[item.how]}" if _HOW.get(item.how) else "", "muted")))
        for where, excerpt in item.excerpts:
            line = Text(f"      {where + ': ' if where else ''}{excerpt}")
            for word in words:
                stem = word[:-1] if len(word) > 3 and word.lower().endswith("s") else word
                line.highlight_regex(_re.compile(r"\b" + _re.escape(stem) + r"\w*", _re.I), "bold")
            console.print(line)
    console.print(Text("Only text Syami stored from each file is shown; \"details N\" shows a file.", "muted"))


def render_folder_tree(console: Console, outcome: FolderTreeOutcome) -> None:
    """The folders on disk now (D-131), indented, with how many files each holds directly."""
    if not outcome.folders:
        console.print(Text("No folders found there.", "muted"))
        return
    for entry in outcome.folders:
        label = entry.path if entry.depth == 0 else ("  " * entry.depth) + os.path.basename(entry.path)
        note = (" · left out by an exclusion" if entry.left_out
                else f" · {entry.files_left_out} left out" if entry.files_left_out else "")
        console.print(Text.assemble((label, "bold" if entry.depth == 0 else ""),
                                    (f"  {entry.files} file{'s' if entry.files != 1 else ''}{note}", "muted")))
    notes = []
    if any(entry.left_out or entry.files_left_out for entry in outcome.folders):
        notes.append("what is left out stays on disk but isn't searched (/exclusions why <path> names the rule)")
    if outcome.truncated:
        notes.append("deeper or further folders are not shown; name one to list it (list folders in Archive)")
    if outcome.links:
        notes.append(f"{outcome.links} link{'s' if outcome.links != 1 else ''} or junction"
                     f"{'s' if outcome.links != 1 else ''} not followed")
    console.print(Text("Read from disk just now" + (": " + "; ".join(notes) if notes else "."), "muted"))


def remaining_words(seconds: float | None) -> str | None:
    """The measured time left for the waiting files (S7), rounded as loosely as an estimate deserves."""
    if seconds is None:
        return None
    minutes = seconds / 60
    if minutes < 2:
        return "about a minute at the recent pace"
    if minutes < 10:  # as the progress line (D-134)
        return f"about {round(minutes)} minutes at the recent pace"
    if minutes < 90:
        return f"about {round(minutes / 5) * 5} minutes at the recent pace"
    hours = minutes / 60
    return f"about {round(hours):,} hours at the recent pace" if hours < 48 else         f"about {round(hours / 24):,} days at the recent pace"


def discovery_words(folders) -> list[str]:
    """Coverage and freshness (S7), beside the file counts: folders still being looked through, folders due to be
    checked again after a break, and folders whose last check could not read everything."""
    words = []
    # Never looked through to the end and nothing listed yet (just added, or its first look has not started): not
    # "ready" (D-122, as D-121 for the start-up lines).
    unseen = sum(1 for folder in folders if folder.last_full_check_at is None and not folder.folders_to_list)
    if unseen:
        words.append(f"the first look through {unseen:,} folder{'s' if unseen != 1 else ''} hasn't finished (files "
                     "will turn up)")
    looking = [folder for folder in folders if folder.folders_to_list]
    if looking:
        subfolders = sum(folder.folders_to_list for folder in looking)
        words.append(f"still looking through {len(looking):,} folder{'s' if len(looking) != 1 else ''} "
                     f"({subfolders:,} subfolder{'s' if subfolders != 1 else ''} to go; more files may turn up)")
    recheck = sum(1 for folder in folders if folder.recheck_due and not folder.folders_to_list)
    if recheck:
        words.append(f"{recheck:,} folder{'s' if recheck != 1 else ''} to check again for changes made during a "
                     "break")
    gaps = sum(1 for folder in folders if folder.last_scan_outcome == "unreadable")
    if gaps:
        words.append(f"some paths in {gaps:,} folder{'s' if gaps != 1 else ''} couldn't be read (their files are "
                     "kept as they were)")
    return words


def _size(value: int | None) -> str:
    """A size to three significant figures at most: measured values are not more precise than that to a reader."""
    if value is None:
        return "unknown"
    for unit, scale in (("GB", 2**30), ("MB", 2**20), ("KB", 2**10)):  # as Windows counts
        if value >= scale:
            number = value / scale
            return f"{number:.3g} {unit}" if number < 1000 else f"{number:.0f} {unit}"
    return f"{value} bytes"


_STATE_WORDS = {"building": "being rebuilt after an update", "previous": "from before an update (no longer used)",
                "abandoned": "an unfinished rebuild (being removed)", "discarded": "being removed",
                "unregistered": "left over (not used)"}


def _drive(path: str) -> str:
    drive = os.path.splitdrive(path)[0]
    return drive or path


def storage_lines(storage) -> list[tuple[str, str, str]]:
    """The storage part of /status (Group 0): (label, text, style) rows. Measured sizes are file sizes; values
    marked "estimate" are not measurements."""
    if storage is None:
        return [("Storage", "couldn't be measured (details in Syami's log)", "muted")]
    report = storage.report
    categories = report.categories
    rows: list[tuple[str, str, str]] = []
    total = report.total
    index_total = report.index_total()
    database = categories["database"].bytes + categories["database_journal"].bytes
    other = categories["logs"].bytes + categories["other"].bytes
    pending = categories["temporary"].bytes + categories["model_staging"].bytes
    if not report.exists:
        rows.append(("Storage", "nothing stored yet", ""))
    else:
        parts = [f"search data {_size(index_total.bytes)}", f"file list and history {_size(database)}"]
        if categories["models"].bytes:
            parts.append(f"models {_size(categories['models'].bytes)}")
        if pending:
            parts.append(f"temporary {_size(pending)}")
        if other:
            parts.append(f"logs and other {_size(other)}")
        incomplete = " (some of it couldn't be measured)" if not report.complete else ""
        rows.append(("Storage", f"Syami's data takes {_size(total.bytes)}{incomplete}: {', '.join(parts)}", ""))
        for index in storage.indexes:
            if index.state == "active":
                older = index.older_versions_estimate
                if older is not None and older >= 10**6:
                    rows.append(("", f"about {_size(older)} of the search data is older data Syami clears up over "
                                     "time", "muted"))
            else:
                rows.append(("", f"other search data {_STATE_WORDS.get(index.state, index.state)}: "
                                 f"{_size(index.total.bytes)}", "muted"))
        backup = getattr(storage, "backup", None)
        if backup is not None:
            rows.append(("Backup", f"{backup[0]}, {_size(backup[1])}: a copy of Syami's data from before its last "
                                   "update, kept so you can go back to an older Syami version. You can delete it "
                                   "if you don't need to.", "muted"))
    volume = _drive(str(report.root))
    if storage.free_bytes is None:
        free = f"free space on {volume} could not be measured"
    else:
        free = f"{volume} {_size(storage.free_bytes)} free" + (f" of {_size(storage.total_bytes)}" if storage.total_bytes else "")
    free += f"; Syami keeps at least {_size(storage.reserve_bytes)} free"
    if storage.reserve_problem:
        free += f" (a storage setting was ignored: {storage.reserve_problem})"
    rows.append(("Free space", free, "error" if storage.blocked else ""))
    for verdict in storage.blocked:
        rows.append(("Paused", _pause_text(verdict, volume), "error"))
    if storage.blocked:
        rows.append(("", "Search still works on what is already prepared. Free up space on " + volume
                     + ", then type /scan; Syami also checks again at its next scheduled scan.", "muted"))
    return rows


_PAUSED_WHAT = {"publish": "Preparing files for search", "scan": "Looking for new and changed files",
                "maintenance": "Tidying up the search data", "repair": "Repairing the search data",
                "index_setup": "Setting up search", "images": "Preparing pictures for visual search",
                "backup": "Backing up your data before an update"}


def _pause_text(verdict, volume: str) -> str:
    what = _PAUSED_WHAT.get(verdict.operation, verdict.operation)
    free = _size(verdict.free_bytes)
    reserve = _size(verdict.reserve_bytes)
    reason = verdict.reason
    if reason == "insufficient_free_space":
        why = f"free space on {volume} ({free}) is below the {reserve} reserve"
    elif reason == "operation_exceeds_reserve":
        why = (f"it needs about {_size(verdict.estimate_bytes)} (estimate), which would take free space ({free}) "
               f"below the {reserve} reserve")
    elif reason == "temporary_storage_unavailable":
        why = f"the temporary folder's drive is low on space or could not be measured ({verdict.detail})"
    elif reason == "free_space_unknown":
        why = f"free space on {volume} could not be measured, so Syami does not write"
    elif reason == "disk_full":
        why = f"the disk filled during a write ({free} free now)"
    else:
        why = reason or "not enough free space"
    return f"{what} is paused: {why}. Since {_datetime(verdict.checked_at)}."


def llm_line(status) -> str:
    """One line on the language model (D-072, D-074): plain facts, no personality."""
    if status is None:
        return "couldn't be checked (details in Syami's log)"
    state = status.state.value
    if state == "not_installed" and status.reason:
        return f"not ready: {status.reason} is missing or damaged. /models install language adds only what's missing"
    if state == "not_installed":
        return ("not installed. It's optional: it helps Syami understand requests in everyday language. "
                "To add it, see docs\\SETUP.md, section 4.2")
    if state == "off":
        extra = " (off by default on computers with 8 GB of memory or less)" if status.low_memory_machine else ""
        return f"off{extra}. /llm on turns it on"
    if state == "ready":
        return f"ready; it frees its memory after {status.idle_minutes:g} minutes unused"
    if state == "unavailable":
        return f"can't run right now ({status.reason}). Search and commands work as usual"
    return "installed; it starts when needed"


def render_folders(console: Console, folders) -> None:
    if not folders:
        render_message(console, Message("no_folders"))
        return
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, expand=False, header_style="brand.soft")
    table.add_column("#", justify="right", no_wrap=True, style="muted")
    table.add_column("Folder", overflow="fold", min_width=10)
    table.add_column("Files", justify="right", no_wrap=True)
    if console.width >= MEDIUM:
        table.add_column("Last checked", no_wrap=True, style="muted")
    for number, folder in enumerate(folders, 1):
        row = [Text(str(number)), Text(folder.path), Text(str(folder.documents))]
        if console.width >= MEDIUM:
            row.append(Text(_checked(folder)))
        table.add_row(*row)
    console.print(table)


_SCAN_NOTES = {"unreadable": " (some paths unreadable)", "stopped": " (stopped; continues next scan)",
               "suspended": " (checking now)", "running": " (checking now)", "failed": " (failed)"}


def _checked(folder) -> str:
    """When the folder was last checked to the end (S7: an unfinished check is not one), with what is under way."""
    full = getattr(folder, "last_full_check_at", None)
    text = _datetime(full) if full else ("not yet" if folder.last_scan_at else "never")
    note = _SCAN_NOTES.get(folder.last_scan_outcome or "", "")
    if getattr(folder, "recheck_due", False) and folder.last_scan_outcome in ("completed", "unreadable"):
        note += " (checking again soon)"
    return text + note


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
    if outcome.usage:  # D-131: how often this session asked the model, and for what
        parts = [f"{purpose} {count} ({seconds:.1f} s)" for purpose, count, seconds in outcome.usage]
        total = sum(count for _, count, _ in outcome.usage)
        console.print(Text(f"This session: {total} model request{'s' if total != 1 else ''}: " + ", ".join(parts),
                           "muted"))


def render_llm_test(console: Console, outcome: LLMTestOutcome) -> None:
    result = outcome.result
    style = "ok" if result.valid else "error"
    console.print(Text.assemble(("Self-test " + ("passed" if result.valid else "failed") + ": ", style),
                                (f"ready on {result.device} in {result.load_seconds:.1f} s; a structured request "
                                 f"took {result.request_seconds:.1f} s.", "")))
    console.print(Text(f"Reply: {result.reply}", "muted"))


def render_exclusions(console: Console, outcome: ExclusionsOutcome) -> None:
    if outcome.changed is not None:
        rule = outcome.changed
        if rule["enabled"]:
            effect = ". What it leaves out is no longer searched" + (
                f" in {rule['workspace']}; other workspaces keep what they need." if rule.get("workspace") else ".")
            effect += " Your files stay where they are."
        else:
            effect = ". What it left out comes back as Syami looks through your folders again."
        console.print(Text.assemble(("Updated ", "ok"), (rule["id"], "brand.soft"), (effect, "muted")))
    if outcome.removed is not None:
        console.print(Text.assemble(("Removed ", "ok"), (outcome.removed, "brand.soft"),
                                    (". Files it left out come back as Syami looks through your folders again.", "muted")))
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


def _repair(entry) -> str:
    from syami.application.models.installer import PACKS

    pack = next((pack for pack, ids in PACKS.items() if entry.id in ids), None)
    return f"/models install {pack}" if pack else f"/models import {entry.id} <path>"


COMPONENT_WORDS = {"search": "Search by meaning", "language": "Everyday language", "visual": "Search in pictures"}


def component_words(component) -> tuple[str, str, str]:
    """(state, note, style) of a component (application/models/installer.py), the same in every interface."""
    install = f"/models install {component.pack}"
    return {
        "installed": ("installed", "", "ok"),
        "shared": ("ready", f"uses the copy in the Hugging Face cache, which Syami has not checked; {install} gives Syami its own", "ok"),
        "damaged": ("damaged", f"{install} repairs it", "error"),
        "incomplete": ("not complete", f"{install} adds what is missing", "warn"),
    }.get(component.state, ("not installed", f"{install} adds it" + ("" if component.pack == "search" else " (optional)"),
                            "warn" if component.pack == "search" else "muted"))


def render_models(console: Console, models, details: bool = False) -> None:
    from syami.application.models.installer import components

    if details:
        return _render_model_pieces(console, models)
    table = Table(box=None, show_header=False, pad_edge=False, expand=False)
    table.add_column(no_wrap=True)
    table.add_column(overflow="fold")
    for component in components(models):
        state, note, style = component_words(component)
        table.add_row(Text(COMPONENT_WORDS[component.pack], "brand.soft"),
                      Text.assemble((state, style), (f"  {note}" if note else "", "muted")))
    console.print(table)
    console.print(Text("/models details lists every file set, with sizes and licences. /models verify checks them all.",
                       "muted"))


def piece_words(info) -> tuple[str, str]:
    """(state, style) of one catalog entry."""
    return {"installed": lambda: (f"installed, verified {_date(info.installed.verified_at)}", "ok"),
            "damaged": lambda: (f"damaged or incomplete: {_repair(info.entry)} repairs it", "error"),
            "shared": lambda: ("in use from another program's copy", "ok"),
            "found": lambda: ("found on this computer, not installed", "muted"),
            "missing": lambda: ("not installed" + (" (optional: faster on some graphics cards)"
                                                   if "vulkan" in info.entry.id else ""), "muted")}[info.state]()


def _render_model_pieces(console: Console, models) -> None:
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
        row = [Text(entry.id), Text(_CAPABILITY_WORDS.get(entry.capability, entry.capability)),
               Text(human_size(entry.total_size))]
        if wide:
            row.append(Text(entry.licence))
        row.append(Text(*piece_words(info)))
        table.add_row(*row)
    console.print(table)
    console.print(Text("Advanced: /models import <model> [path] copies a model you already have and checks it.",
                       "muted"))


_PACK_NAMES = {"search": "search by meaning", "language": "the local language model", "visual": "visual search"}


def render_install_preview(console: Console, plan, ask: bool = True) -> None:
    """Before a one-step install (D-129): what it does, what it downloads and the space it needs. yes or no; `ask`
    False when the yes was already given (`syami models install ... --yes`, as setup runs it: D-134)."""
    from syami.application.models.installer import PURPOSE

    name = _PACK_NAMES.get(plan.pack, plan.pack)
    console.print(Text.assemble(("Install ", ""), (name, "bold"), ("?", "")))
    console.print(Text(f"  It {PURPOSE.get(plan.pack, '')}"))
    have = [step.entry.name for step in plan.steps if step.how == "installed"]
    shared = [step.entry.name for step in plan.steps if step.how == "local" and step.shared]
    local = [step.entry.name for step in plan.steps if step.how == "local" and not step.shared]
    if have:
        console.print(Text(f"  Already installed: {', '.join(have)}.", "muted"))
    if shared:
        console.print(Text(f"  Found on this computer (will be shared, taking no more space): {', '.join(shared)}.",
                           "muted"))
    if local:
        console.print(Text(f"  Found on this computer (will be copied): {', '.join(local)}.", "muted"))
    if fallback := sum(step.entry.total_size for step in plan.steps if step.how == "local"):
        console.print(Text(f"  What was found is checked first, and only read. If it's damaged, Syami downloads it "
                           f"instead (up to {human_size(fallback)}).", "muted"))
    if plan.download_bytes:
        console.print(Text(f"  Download: about {human_size(plan.download_bytes)} from where it is published; every "
                           "file is checked against its published checksum. If the connection drops, running it "
                           "again continues."))
    console.print(Text(f"  Needs about {human_size(plan.needed_bytes)} free while installing; "
                       f"{human_size(plan.free_bytes)} free now.", "muted"))
    if ask:
        console.print(Text("Type yes to install, or no.", ""))


def render_installed(console: Console, outcome) -> None:
    name = _PACK_NAMES.get(outcome.pack, outcome.pack)
    if outcome.failed:
        console.print(Text.assemble(("Stopped: " if outcome.cancelled else "Not ready: ", "warn"), (name, "bold"),
                                    (" is only partly installed." if outcome.installed or outcome.kept
                                     else " isn't installed.", "")))
        for entry in (*outcome.kept, *outcome.installed):
            console.print(Text(f"  {entry.name}: installed and checked", "ok"))
        for entry, reason in outcome.failed:
            console.print(Text(f"  {entry.name}: not installed. {reason}", "error"))
        console.print(Text(f"What is installed stays. /models install {outcome.pack} does only the rest.", "muted"))
        return
    if not outcome.installed and outcome.healthy is None:
        console.print(Text.assemble((name[0].upper() + name[1:], "bold"), (" is already installed.", ""),
                                    (" /models verify checks every file.", "muted")))
        return
    console.print(Text.assemble(("Installed ", "ok"), (name, "bold"), (".", "")))
    if outcome.healthy:
        what = "It answered a test request." if outcome.pack == "language" else "It loaded and works."
        console.print(Text(f"Checked: {what} It is ready to use.", "ok"))
    elif outcome.healthy is False:
        console.print(Text(f"It is installed, but the check didn't pass: {outcome.note}. /llm status says more."
                           if outcome.pack == "language" else
                           f"It is installed, but the check didn't pass: {outcome.note}.", "warn"))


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
                                    (". Searches look here; Syami keeps preparing files in the background.",
                                     "muted")))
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
    sub_note = f" · {len(info.subfolders)} top-level folder{'s' if len(info.subfolders) != 1 else ''}" if info.subfolders else ""
    console.print(Text(f"{summary.documents} files{sub_note}" + (" · preparing files for search" if info.indexing else ""),
                       "muted"))
    if info.subfolders:
        shown = _marked(info.subfolders[:15], info.subfolders_left_out)
        extra = f" (+{len(info.subfolders) - 15} more)" if len(info.subfolders) > 15 else ""
        console.print(Text.assemble(("Folders: ", "brand.soft"), (shown + extra, "")))
    if info.extensions:
        types = ", ".join(f"{ext} ({cnt})" for ext, cnt in info.extensions[:10])
        console.print(Text.assemble(("File types: ", "brand.soft"), (types, "")))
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
    console.print()
    console.print(Text(copy.HELP_FILTERS_INTRO))
    filters = Table(box=None, show_header=False, pad_edge=False, expand=False)
    filters.add_column(style="brand.soft", no_wrap=True)
    filters.add_column(overflow="fold")
    for written, meaning in copy.HELP_FILTERS:
        filters.add_row(Text(written), Text(meaning))
    console.print(filters)
    console.print()
    console.print(Text(copy.HELP_ADVANCED_INTRO, "muted"))
    advanced = Table(box=None, show_header=False, pad_edge=False, expand=False)
    advanced.add_column(style="brand.soft", no_wrap=True)
    advanced.add_column(overflow="fold")
    for command, meaning in copy.HELP_ADVANCED:
        advanced.add_row(Text(command), Text(meaning))
    console.print(advanced)


def render_banner(console: Console, greeting: str = copy.GREETING) -> None:
    """The start-up identity in text: wordmark, tagline, greeting. No counts or diagnostics."""
    console.print()
    console.print(Text.assemble(("Syami", "brand"), (" ✦", "flame")))
    console.print(Text(copy.TAGLINE, "muted"))
    console.print()
    console.print(Text(greeting, "brand.soft"))
