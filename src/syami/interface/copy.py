"""Syami's fixed wording for deterministic replies (D-089).

Personality lives in the light replies (greetings, help, "not yet" answers). Errors, warnings,
previews and confirmations are plain and factual (D-060; ASSISTANT_TASKS_MODELS §3.4).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from syami.application.session.coordinator import Checked

TAGLINE = "Local File Intelligence"
GREETING = "Welcome back. Ready when you are."  # used when no time of day is known


def time_greeting(hour: int) -> str:
    """"Good morning" / "Good afternoon" / "Good evening" from the machine's local hour."""
    return "Good morning" if 5 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening"


def greeting(first_time: bool, hour: int, style: dict | None = None) -> str:
    if first_time:
        return f"{time_greeting(hour)}! Welcome to Syami. Let's set up your first workspace."
    style = style or {}
    if style.get("language") == "Hinglish":
        return f"{time_greeting(hour)}! Wapas swagat hai. Batao, kya dhoondhna hai?"
    if style.get("humour") == "off" or style.get("reply_length") == "short":
        return f"{time_greeting(hour)}. Ready when you are."
    if style.get("humour") == "playful":
        return f"{time_greeting(hour)}! Welcome back. Which file are we hunting today?"
    return f"{time_greeting(hour)}! Welcome back. Ready when you are."

HELP_INTRO = ("Tell me what you remember about a file (words in it, its name, type, folder or dates) "
              "and I'll find it. Everything stays on this computer.")
HELP_COMMANDS: tuple[tuple[str, str], ...] = (
    ("<anything>", "search, e.g. pdfs about transformers from last month"),
    ("1, 2, ...", "answer a question I asked"),
    ("next, previous", "turn the page of the latest results  ·  more goes on to the weaker matches too"),
    ("what matches?", "the passages behind the latest results  ·  what does 2 say about budgets?"),
    ("details <n>", "everything about result n (also R2.3, the second one, ...)"),
    ("open <n>", "open with its usual app (risky types ask first)  ·  show <n> in Explorer"),
    ("/plan", "choose files and what should happen to them, step by step; you see the whole plan before anything changes"),
    ("move <items> to <folder>", "also copy; items: 2, 1-3, R2.4, the first three from R1, or \"full paths\""),
    ("move all <files> in <folder> to <folder>", "every matching file, not only the results shown: copy all images to temp, "
                                                 "delete all empty files"),
    ("rename <n> to <name>", "rename one file or folder (keeps its extension)  ·  delete <items> sends them to the Recycle Bin"),
    ("create folder <path>", "e.g. create folder D:\\Projects\\Thesis  ·  /mkdir <path>"),
    ("sort <folder> by type", "or by extension, year, month, size; organise <folder> asks how; group R2 by year"),
    ("add prefix <text> to <items>", "batch rename: add suffix, replace <a> with <b> in, number <items> as <name>, add date to; rename R2 asks how"),
    ("find duplicates [in <folder>]", "identical files (the oldest copy is kept)  ·  clean up [<folder>]: large, old, duplicates"),
    ("undo", "undo the latest task (preview first)  ·  /undo <#>  ·  /history [clear]  ·  /finish <#>"),
    ("/list <details>", "a complete list by file details, e.g. /list pdf files modified:<2024 (\"all\" works on it)"),
    ("photos of <description>", "visual search by what is in the picture  ·  similar to <n>  ·  /visual <description>"),
    ("exclude <n>", "a new result set without those items  ·  only the pdfs in R2 (or /filter R2 pdf)"),
    ("/broader", "search again with the preferences relaxed"),
    ("/search all <words>", "search every workspace (a plain search looks in the active one)"),
    ("/workspaces", "list workspaces  ·  /workspaces use|new|info|remove <name>  ·  /workspaces rename <new name>"),
    ("list folders", "the folders that exist on disk now  ·  list folders in <folder>"),
    ("/folders", "the active workspace's folders  ·  /folders add <path>  ·  /folders remove <n|path>"),
    ("/scan", "look for new and changed files now"),
    ("/status", "what Syami is doing: folders, progress, storage"),
    ("/memory", "what I remember about your preferences  ·  set <preference> <value>  ·  forget <preference>  ·  "
                "clear  ·  pause | resume  ·  dismiss | reconsider  ·  or just say \"keep replies short from now on\""),
    ("/mascot", "on · off (hide Syami; sleep and wake work too)  ·  auto · sixel · blocks · text (saved)"),
    ("/clear", "clear the screen"),
    ("/quit", "leave (or press Ctrl+C twice on an empty line)"),
)
# The exact filters (D-131): the same ones plain words become; usable in a search, in /list and in "move all ...".
HELP_FILTERS_INTRO = "Exact filters, alone or with words (type:pdf in:Inbox raft):"
HELP_FILTERS: tuple[tuple[str, str], ...] = (
    ("type:pdf", "one type or several: type:docx,pptx"),
    ("in:Inbox", "inside a folder of that name (in:\"My Notes\")"),
    ("empty files", "files with nothing in them (0 bytes)"),
    ("name:report", "the word is in the file's name"),
    ("modified:<2024", "also created:, with a year, month or date: created:2024-05"),
    ("size:>10mb", "larger or smaller than a size"),
    ("\"exact phrase\"", "files whose text contains exactly these words"),
)
# Optional set-up and fine-tuning: shown apart in /help, so everyday use never needs them.
HELP_ADVANCED_INTRO = "Advanced (optional set-up and fine-tuning; not needed day to day):"
HELP_ADVANCED: tuple[tuple[str, str], ...] = (
    ("/exclusions", "what Syami leaves out  ·  add [-w] <path|*.ext> (-w: this workspace only)  ·  remove user:<n>  ·  "
                    "on|off <rule>  ·  why <path>"),
    ("/pause, /resume", "pause or resume preparing files in the background"),
    ("/models", "what search can use  ·  /models details  ·  /models install language|visual  ·  /models import <model> [path]  ·  /models verify  ·  /models remove <model>"),
    ("/llm", "the optional language model  ·  /llm on|off  ·  /llm test (a real request)  ·  /llm unload"),
)

_TASK_NAMES = {"delete": "delete", "find duplicates": "find duplicates", "clean up": "clean up"}

MESSAGES = {
    "no_folders": "No folders yet. Add one with /folders add <path>, and I'll prepare it for search in the background.",
    "embedding_missing": ("Search by meaning isn't set up, so I search by names, words and dates only. To add it, "
                          "run setup.cmd in Syami's folder (it needs the network once)."),
    "embedding_failed": ("Search by meaning couldn't start, so I search by names, words and dates only. Details "
                         "are in Syami's log."),
    "cancelled": "Okay, dropped it.",
    "nothing_to_answer": "There's no open question to answer.",
    "answer_count": "Give one number per question ({expected}), e.g. 1 2.",
    "answer_no_options": "That question has no numbered options: {question}",
    "answer_range": "There's no option {number}; pick 1 to {count}.",
    "no_results_yet": "No results to refer to yet. Search for something first.",
    "item_range": "{handle} has {count} results; pick a number from 1 to {count}.",
    "broader_unavailable": "{handle} has nothing to relax: every result already meets only what you asked.",
    "closing_question": "Indexing is still in progress. Would you like to continue indexing in the background?\n"
                        "  yes  Syami closes; indexing goes on without a window and ends by itself when it is done.\n"
                        "  no   Syami stays open, and indexing goes on here.",
    "closing_again": "Type yes to close Syami and go on indexing in the background, or no to keep Syami open. "
                     "(Ctrl+C closes Syami and leaves the rest for the next time you open it.)",
    "closing_kept": "Okay, Syami stays open and goes on indexing.",
    "closing_background": "Indexing goes on in the background and ends by itself when it is done. You can open Syami again at any time.",
    "closing_background_failed": "Syami couldn't start indexing in the background, so it stays open and goes on here. Details are in Syami's log.",
    "closing_elsewhere": "Syami goes on preparing your files in its other window or in the background; closing this window doesn't stop it.",
    "closing_stopped": "Stopped. Syami prepares the rest the next time you open it.",
    "closing_cut": "Closed before the current step was finished. Nothing is lost: Syami does that step again the next time you open it.",
    "no_more": "That's all of {handle}.",
    "no_more_matches": "That's every match of {handle} ({matches}). more also shows files that match less closely.",
    "first_page": "This is the first page of {handle}.",
    "scan_started": "Looking for new and changed files in the background. /status shows progress.",
    "background_paused": "Paused preparing files for search. /resume continues.",
    "background_resumed": "Preparing files for search again.",
    "background_off": "Syami doesn't prepare files in the background in this mode.",
    "indexing_elsewhere": "Syami is already keeping your files up to date in another window or in the background, so this window leaves that to it. Searching works here as usual, and changes you make here are picked up there. When that ends, this window takes over within half a minute.",
    "indexing_taken_over": "This window now keeps your files up to date.",
    "list_rescan_elsewhere": "Nothing was planned: this needs every matching file, and Syami is already looking after your folders in another window or in the background, so this window can't look for new ones. Do it there, try again half a minute after that has ended, or list the files here first and then say what to do with them.",
    "plan_not_here": "Open a workspace first, then type /plan.",
    "unknown_command": "I don't know /{command}. /help lists what I can do.",
    "folder_error": "{reason}",
    "exclusion_error": "{reason}",
    "usage": "That's not quite the form for /{command}. /help shows it.",
    "vision_missing": "Visual search needs the image model, which isn't installed. Install it once with: /models install visual (it stays on this computer).",
    "vision_partial": "Visual search so far covers {done} of {total} pictures; the rest are being prepared in the background.",
    "vision_not_image": "{reference} isn't an image, so there is nothing to compare it with visually.",
    "vision_not_encoded": "Syami hasn't looked at {reference} as a picture yet (or couldn't open it). Try again in a few minutes.",
    "not_supported": "I can't handle that kind of request yet.",
    "model_error": "{reason}",
    "model_cancelled": "Stopped. Nothing was installed or changed.",
    "models_none_installed": "No models are installed in Syami's store yet. /models lists what can be imported.",
    "nothing_to_confirm": "There's nothing waiting for a yes or no.",
    "not_done": "Okay, not doing it.",
    "out_of_scope": "That's outside what I do: I find and organise the files on this computer. /help shows what works.",
    "no_workspaces": "There's no workspace yet. Create one with /workspaces new <name>, or add a folder with /folders add <path>.",
    "workspace_error": "{reason}",
    "chat_llm": "{text}",
    "memory_usage": ("Forms: /memory, /memory set <preference> <value>, /memory forget <preference>, /memory clear, "
                     "/memory pause, /memory resume, /memory dismiss <preference>, /memory reconsider [<preference>]. "
                     "Preferences: reply_length, humour, explanations, language, "
                     "organise_by."),
    "memory_error": "{message}",
    "memory_clear_confirm": ("Clear every saved preference? Syami goes back to its defaults (learning stays as it "
                             "is). Type yes to clear, or no."),
    "refine_unclear": ("I couldn't work out how to change the last search (\"{previous}\"). "
                       "Type the whole search you want, e.g. {previous} from 2023."),
    "undo_unavailable": "There's nothing to undo yet.",
    "llm_fallback": "The language model couldn't run ({reason}), so I searched for your words as typed.",
    "llm_missing": "The language model couldn't run ({reason}).",
    "task_help": "{message}",
    "reference_problem": "{message}",
    "find_then": "Those are the closest matches, not a complete list, so nothing is planned yet. Say which ones by number, for example: {example}.",
    "which_file": "Which file? Say its number from the latest list (for example: move 2 to Archive), or look at one first with details 2.",
    "reference_unclear": "I couldn't tell which result \"{text}\" means. Use a number (2), a range (1-3), a handle (R2.3) or words like \"the second one\".",
    "reference_one": "That refers to {count} results; this works on one at a time. Pick one number.",
    "filter_unknown_type": "I don't know a file type called \"{what}\". Try pdf, word, slides, spreadsheets, images, or an extension.",
    "list_not_complete": "Not a complete list: \"{text}\" {reason}. /list takes file details only, e.g. /list pdf files in Downloads modified:<2024. For anything else, search and pick results by number.",
    "list_rescan_failed": "Nothing was planned: this needs every matching file, and Syami couldn't look through your folders for new ones ({reason}). Try again, or /scan.",
    "undo_not_possible": "{reason}",
    "undo_nothing_here": "There is nothing left to undo in {name}. The history has the changes in your other workspaces.",
    "tasks_locked": "Another Syami window is changing files at this moment, so nothing was done here. Say yes again when it has finished.",
    "update_available": "A new version of Syami is available: v{new}. You are currently running v{now}. Run 'syami update' in a terminal to install it.",
    "update_failed": "The last update was not installed, and Syami is as it was: {why}",
    "workspace_gone": "The workspace {name} was removed in another Syami window. This window now uses {now}.",
    "task_already_ran": "That approval was already used. Nothing ran twice.",
    "recovery_failed": "Syami couldn't check for interrupted file tasks (details in Syami's log). Nothing was changed; it checks again next start.",
    "cant_do": ("I can't do that. Syami finds and lists your files and organises them: move, copy, rename, sort, "
                "create folders and send to the Recycle Bin, each with a preview and your yes. It doesn't convert, edit, "
                "send or share files."),
    "unclear_delete": ("I can't tell which files that means, so nothing is planned. Say it by type, folder, size or date, for example "
                       "\"delete all txt files in Notes\" or \"files older than a year\", then pick from the list."),
    "results_left_out": "{items} of {handle} is now left out by an exclusion, so Syami no longer shows or acts on it. Search again for the current results, or /exclusions why <path> to see the rule.",
    "page_left_out": "Some of the next files in {handle} are now left out by an exclusion. Search again for the current results.",
    "folder_left_out": "{folder} is on disk, but an exclusion leaves it out, so Syami doesn't list or search its files. /exclusions why <path> names the rule.",
    "exclusion_why_none": "Nothing leaves out {path}: Syami includes it if it is inside one of your workspaces.",
}


def list_checked(checked: Checked, when: str) -> str:
    """How current a complete list is when its folders were not looked through again just before it was made."""
    if checked.looking or not checked.at:
        text = "Not complete yet: Syami is still looking through these folders, so more files may turn up."
    else:
        text = f"Every matching file as of {when}, when Syami last looked through these folders."
    if checked.gaps:
        text += " Some paths in them could not be opened, so files there may be missing."
    if checked.problem == "elsewhere":
        return text + (" Syami does that in another window or in the background now, and has been asked to look again; list this again in a "
                       "minute to include files added since.")
    if checked.problem:
        return text + f" It couldn't look again just now ({checked.problem}), so files added since may be missing."
    return text


def gone_rules(count: int) -> str:
    """Said before a workspace is removed; empty when it has no exclusions of its own."""
    if not count:
        return ""
    return (f"Its own {'rule' if count == 1 else f'{count} rules'} for files to leave out "
            f"{'goes' if count == 1 else 'go'} with it: set {'it' if count == 1 else 'them'} again if you add these "
            "folders later. ")


def task_unavailable(task: str) -> str:
    action = _TASK_NAMES.get(task, task)
    return (f"I couldn't read that as a task to {action}. What works, each with a preview and your yes: move, copy, "
            "rename, create folders, sort <folder> by type|year|month|size, add prefix/suffix, replace, number, "
            "find duplicates, clean up, undo. If you meant a search, start with \"find\".")


def action_unavailable(action: str, handle: str, number: int) -> str:
    what = "Opening files" if action == "open" else "Showing a file in File Explorer"
    return (f"{what} from results arrives in a later step (with a warning for risky file types). "
            f"For now, details {number} shows where {handle}.{number} lives.")


def chat_reply(text: str, style: dict | None = None) -> str:
    """The deterministic conversational replies, in the user's style (preferences, D-110): language, humour,
    reply length and explanation depth. Only these light replies vary; nothing factual or safety-related does."""
    from syami.application.preferences import reply_budget

    style = style or {}
    hinglish = style.get("language") == "Hinglish"
    humour = style.get("humour", "light")
    length = reply_budget(style, text) if style else "normal"  # the message, then explanations, then reply_length
    detailed = length == "detailed"
    lowered = text.lower()
    if any(word in lowered for word in ("thank", "thx", "shukriya", "dhanyavaad")) or lowered.strip(" !.") == "ty":
        if hinglish:
            return "Arre, koi baat nahi!" if humour == "playful" else "Koi baat nahi."
        return {"off": "You're welcome.", "playful": "Anytime. Files are my cardio."}.get(humour, "Anytime.")
    from syami.application.session.router import is_acknowledgement

    if is_acknowledgement(text):  # "good work", "nice", "ok" (D-131): acknowledged, nothing searched
        if hinglish:
            return "Shukriya! Aur kuch?"
        return {"off": "Noted.", "playful": "Glad that worked. What next?"}.get(
            humour, "Glad that helped." if length == "short" else "Glad that helped. Anything else?")
    if any(phrase in lowered for phrase in ("who are you", "what are you", "what is syami", "who is syami",
                                            "about yourself")):
        if hinglish:
            return ("Main Syami hoon: is computer ki files dhoondhti aur organise karti hoon, har change se pehle "
                    "preview ke saath. Sab kuch isi machine par rehta hai; /help dekho.")
        if length == "short":
            return "I'm Syami: I find and organise the files on this computer, with a preview before any change."
        about = ("I'm Syami, a file assistant that runs on this computer. I find files from whatever you remember "
                 "about them, and I can move, copy, rename and recycle them with a preview first. Nothing leaves your "
                 "machine; /help shows what works.")
        if detailed:
            about += (" Searches combine words, meaning and file details; organising (sort, batch rename, duplicates, "
                      "clean-up) works the same way: you see the plan, say yes, and can undo it.")
        return about
    if hinglish:
        return "Haan ji! Aaj kaunsi file dhoondhni hai?" if humour == "playful" else "Haan, bolo: kya dhoondhna hai?"
    return {"off": "Hi. What should I find?", "playful": "Hey! Which file are we hunting today?"}.get(
        humour, "What should I find?" if length == "short" else "Hey. What are we looking for?")


_REDIRECTS = ("Anything on this computer I can find or tidy for you?", "Back to your files whenever you are.",
              "Is there a file I can help you find?")
_REDIRECTS_HI = ("Koi file dhoondhni ho to batao.", "Jab chaho, files pe wapas aate hain.")
_TEASES = ("That's {n} off-topic questions in a row: I'm a file assistant moonlighting as a quiz show. What can I "
           "find for you?", "Question {n} of the quiz! My real talent is files, though. Want me to find something?",
           "{n} in a row! I'll keep answering what I can, but your files miss me. What shall we look for?")
_TEASES_HI = ("Lagatar {n} sawaal files ke bina! Main asal mein file assistant hoon. Kuch dhoondhna hai?",)


def out_of_scope(style: dict | None = None, answer: str | None = None, streak: int = 1, tease: bool = False) -> str:
    """An off-topic turn (M6, D-116): the model's short answer, if any, with Syami's own caution (the local model can
    be wrong), then a redirect to files; after a few in a row a light tease, unless humour is off."""
    style = style or {}
    hinglish = style.get("language") == "Hinglish"
    short = style.get("reply_length") == "short"
    humour = style.get("humour", "light")
    if answer:
        caution = ("(General knowledge, galat bhi ho sakta hai.)" if hinglish else "(General knowledge; may be wrong.)"
                   if short else "(That's from my general knowledge, which can be wrong or out of date, so check "
                                 "anything important.)")
        opening = f"{answer} {caution}"
    elif hinglish:
        opening = "Yeh mere kaam se bahar hai: main is computer ki files dhoondhti aur organise karti hoon."
    elif short:
        opening = "That's outside what I do."
    elif humour == "playful":
        opening = "I wish, but my world is the files on this computer."
    else:
        opening = "That's outside what I can answer reliably: I find and organise the files on this computer."
    if tease and humour != "off":
        pool = _TEASES_HI if hinglish else _TEASES
        closing = pool[(streak - 1) % len(pool)].format(n=streak)
    else:
        pool = _REDIRECTS_HI if hinglish else _REDIRECTS
        closing = pool[(streak - 1) % len(pool)]
    return f"{opening} {closing}"


_STYLE_WORDS = {
    ("reply_length", "short"): "short replies", ("reply_length", "normal"): "normal-length replies",
    ("reply_length", "detailed"): "detailed replies", ("humour", "off"): "no jokes",
    ("humour", "light"): "a little humour", ("humour", "playful"): "playful replies",
    ("explanations", "brief"): "brief explanations", ("explanations", "detailed"): "detailed explanations",
    ("language", "English"): "English", ("language", "Hinglish"): "Hinglish",
}


def style_words(key: str, value: str) -> str:
    if key == "organise_by":
        return f"organising by {value} when you don't say how"
    return _STYLE_WORDS.get((key, value), f"{key} {value}")


def habit_offer(data: dict) -> str:
    """M5 (D-113): a habit, suggested once. Nothing is saved until the user runs the command."""
    what = style_words(data["key"], data["value"])
    if data.get("reason") == "sorts":
        noticed = f"You've sorted by {data['value']} in {data['count']} of your last few sorts."
    else:
        noticed = f"You've asked for {what} {data['count']} times now, across more than one session."
    return f"{noticed} To keep it as your default: {data['command']}  (nothing is saved unless you run it)"


def habit_learned(data: dict) -> str:
    """D-114: a high-confidence habit, saved automatically; one notice, easy to undo."""
    what = style_words(data["key"], data["value"])
    if data.get("reason") == "sorts":
        evidence = f"{data['count']} of your last 5 sorts, over {data['sessions']} sessions"
    else:
        evidence = f"{data['count']} times over {data['sessions']} sessions"
    return (f"Personalization updated: {what} is now your default (learned from {evidence}). "
            f"/memory forget {data['key']} undoes it; /memory pause stops learning.")


def preference_ack(saved: tuple, session_only: tuple, style: dict) -> list[str]:
    """The acknowledgement of a style instruction: what was saved, and what holds for this session only."""
    lines = []
    if saved:
        lines.append("Memory updated: " + ", ".join(style_words(i.key, i.value) for i in saved) + ". /memory shows it.")
    if session_only:
        what = ", ".join(style_words(i.key, i.value) for i in session_only)
        if style.get("language") == "Hinglish":
            lines.append(f"Theek hai: {what}, is session ke liye. Hamesha ke liye chahiye to \"from now on\" bolo.")
        else:
            lines.append(f"Okay: {what} for this session. Say \"from now on\" to keep it.")
    return lines
