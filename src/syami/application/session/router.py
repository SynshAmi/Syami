"""The deterministic router: the fast path and slash commands (D-061; ASSISTANT_TASKS_MODELS §2).

It recognises only what is certain: commands, answers to a pending question, references to the
latest results, a few conversational forms, and file-operation requests by their leading action
word. Everything else is a plain search. It is deliberately small (working default, §2 rule 2): it
must never grow into a second natural-language interpreter. From M2's interpreter step onwards,
`is_plain_search` decides what goes to the local LLM instead.
"""
from __future__ import annotations

import re

from syami.domain.request import Request, RequestKind, Source

COMMANDS = {
    "help": "help", "h": "help", "?": "help",
    "status": "status",
    "folders": "folders", "folder": "folders",
    "workspaces": "workspaces", "workspace": "workspaces", "ws": "workspaces",
    "search": "search", "find": "search",
    "exclude": "exclude", "exclusions": "exclude",
    "scan": "scan",
    "pause": "pause", "resume": "resume",
    "broader": "broader",
    "more": "more", "next": "next", "previous": "previous", "prev": "previous",
    "details": "details", "open": "open", "explorer": "explorer", "show": "explorer",
    "list": "list", "filter": "filter",
    # file tasks (M4): structured syntax, same parser and services as plain language
    "mkdir": "mkdir", "copy": "copy", "move": "move", "rename": "rename", "recycle": "recycle", "delete": "delete",
    "undo": "undo", "finish": "finish", "history": "history",
    # organising (M6)
    "sort": "sort", "organise": "sort", "organize": "sort", "gather": "gather",
    "duplicates": "duplicates", "dupes": "duplicates", "cleanup": "cleanup",
    "visual": "visual", "images": "visual",
    "clear": "clear", "cls": "clear",
    "models": "models", "model": "models",
    "llm": "llm", "assistant": "llm",
    "memory": "memory", "preferences": "memory", "prefs": "memory",
    "quit": "quit", "exit": "quit", "q": "quit",
}

# Whole lines that turn the page of the latest results (D-133); "the previous search" stays a reference.
_PAGE_TURNS = {"more": "more", "show more": "more", "more results": "more", "next": "next", "next page": "next",
               "previous": "previous", "prev": "previous", "previous page": "previous"}

# Leading words that make a request a file operation (working default; measured for misroutes in E18).
ACTION_WORDS = {
    "move": "move", "copy": "copy", "delete": "delete", "remove": "delete", "erase": "delete",
    "recycle": "delete", "trash": "delete", "rename": "rename", "organise": "organise", "organize": "organise",
    "sort": "sort", "tidy": "clean up", "clean": "clean up", "declutter": "clean up", "undo": "undo",
    "gather": "gather", "create": "create", "make": "create", "mkdir": "create",
}
_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+syami[,!]?\s+|syami[,!]?\s+)?"
                     r"(?:please\s+|pls\s+|kindly\s+|can you\s+|could you\s+|would you\s+|will you\s+)*", re.I)
# Searching every workspace is only ever explicit (D-094): "/search all ...", or these plain forms.
_EVERY = r"(?:all|every)\s+(?:(?:my|the)\s+)?(?:workspaces?|index(?:es)?|indices)"
_SEARCH_ALL = re.compile(rf"^(?:search|find|look)\s+(?:in\s+|across\s+|through\s+)?{_EVERY}\s+(?:for\s+)?(?P<q>.+)$", re.I)
_SEARCH_ALL_SUFFIX = re.compile(rf"^(?P<q>.+?)\s+(?:in|across|from)\s+{_EVERY}[\s.?!]*$", re.I)
# Cue words: a turn with one of them is not certainly a plain search (§2 rule 2: a small fixed word
# list, measured for misroutes in E18). With the language model available, the interpreter reads it;
# without it, it is searched as typed.
_CUES = re.compile(
    r"\b(?:only|just|instead|except|without|rather|actually|meant|those|these|them|that one|the ones?|"
    r"previous|earlier|last (?:search|results?)|same|more like|first|second|third|fourth|fifth|last one|"
    r"what|why|how|who|whom|when|where|which|can you|could you|would you|will you|do you|are you|is it|"
    r"tell me|explain|help me|you|"
    # task wording not at the start (M5): the interpreter may read it as a task over shown results
    r"put|shift|chuck|throw|stick|back up|get rid|daal|rakh|hata|le jao|karo|kar do|karna|laga|lagao|badal|badlo)\b"
    r"|(?<=\s)(?:copy|move|remove|delete)\b|\?\s*$|^(?:no|not|but|also|and)\b", re.I)
# Structure (assistant plan M3, D-107): a move, copy or delete names its files or its destination. Without either
# ("move out checklist for the flat", "delete wali files kahan hain") the leading word is not an instruction.
_NEEDS_TARGET = {"move", "copy", "delete", "remove", "erase", "recycle", "trash", "gather"}
_TARGET = re.compile(r"\b(?:in|from|across|throughout)\s+(?:the\s+|my\s+|this\s+)?(?:whole\s+|entire\s+)?workspace\b"
                     r"|\beverywhere\b|\bempty\b|"  # D-131: "delete empty files in the workspace"
                     r"\b(?:\d+|r\d+(?:\.\d+)?|these|those|them|this|that|it|all|both|everything|each|first|second|"
                     r"third|fourth|fifth|last|top)\b|[\"']|\b[A-Za-z]:[\\/]|\\\\|\b(?:to|into|inside|under|onto)\s+\S"
                     r"|\b(?:in|from)\s+(?:the\s+|my\s+)?(?:desktop|documents|downloads|pictures|music|videos)\b", re.I)
# Imperative task structure for a free-form line the model reads as a task: a task verb at the start (after a
# politeness or filler word), after a comma or "can you / please / just", or right after a reference ("all of them
# put inside ..."), or a Hindi/Hinglish imperative ending ("... kar do", "... laga do"). Questions ("which ones are
# larger", "how do I sort") and statements without a task verb ("the same report but older") have none.
_TASK_VERBS = (r"(?:move|copy|delete|remove|erase|recycle|trash|rename|sort|organi[sz]e|arrange|group|gather|collect|"
               r"put|shift|chuck|throw|stick|place|send|transfer|number|stamp|add|prefix|suffix|replace|swap|call|"
               r"back\s+up|"
               r"get\s+rid|make\s+(?:a\s+)?cop(?:y|ies)|tidy|clean)")
_FILLER = r"(?:(?:bro|yaar|ok|okay|so|now|hey|kindly|please|pls|just|also|and|then)[,!]?\s+)*"
_NOT_VERB = r"(?!(?:sort|copy|move)\s+of\b)"  # "sort of", "copy of": not instructions
_IMPERATIVE = re.compile(
    rf"^{_FILLER}{_NOT_VERB}{_TASK_VERBS}\b"
    rf"|(?:[,;:]\s*|\b(?:can|could|would|will)\s+(?:you|u)\s+|\bplease\s+|\bjust\s+){_FILLER}{_NOT_VERB}{_TASK_VERBS}\b"
    rf"|\b(?:them|these|those|it|ones?|\d+)\s+{_TASK_VERBS}\b"
    r"|\b(?:kar\s*do|karo|kardo|karna\s+hai|daal\s*do|daalo|rakh\s*do|rakho|hata\s*do|hatao|laga\s*do|lagao|"
    r"badal\s*do|badlo|le\s+jao|bhej\s*do|bhejo|bana\s*do|banao)\b", re.I)
# "do you have ...", "is it ..." are questions; "do one thing, copy ..." is an instruction (an auxiliary verb
# opens a question only when a subject follows it).
_QUESTION = re.compile(r"^(?:which|where|what|how|why|who|when|whose|kya|kahan|kaun|kab)\b"
                       r"|^(?:is|are|was|were|do|does|did|have|has|had)\s+(?:you|u|i|we|they|it|he|she|there|this|"
                       r"that|these|those|my|the|any)\b", re.I)


def has_task_structure(text: str) -> bool:
    """Whether a free-form line is shaped like an instruction to change files (not a search or a question)."""
    body = _POLITE.sub("", text.strip()).strip()
    if _QUESTION.match(body) and not re.match(r"^(?:can|could|would|will)\b", text.strip(), re.I):
        return False
    return _IMPERATIVE.search(body) is not None


_DUPLICATES = re.compile(r"\b(?:find|show|list)\s+(?:all\s+|my\s+|the\s+)*duplicates?\b|\bduplicate files\b", re.I)
_GREETING = re.compile(r"^(?:hi|hello|hey|yo|hola|namaste|good (?:morning|afternoon|evening))\b[\s!.,]*(?:syami)?[\s!.]*$", re.I)
_THANKS = re.compile(r"^(?:thanks|thank you|thx|ty|shukriya|dhanyavaad)\b[\s!.,a-z]*$", re.I)
# Acknowledgements (D-131): "good work", "nice one, thanks", "ok", "perfect". Whole lines only; a reply, never a search.
_ACK = re.compile(
    r"^(?:(?:very|really|so|super)\s+)?(?:good|great|nice|awesome|cool|perfect|excellent|brilliant|amazing|sweet|"
    r"fantastic|wonderful|neat|lovely|superb|wow)(?:\s+(?:work|job|one|stuff|going))?"
    r"(?:[\s,!.]+(?:thanks?|thank\s+you|thx|syami|bro|man|yaar|dude|buddy))*[\s!.]*$"
    r"|^(?:well\s+done|ok(?:ay)?|okk+|alright|all\s+right|got\s+it|noted|understood|lol|haha+|hmm+|"
    r"👍|🙏|👌|🙂|😊)(?:[\s,!.]+(?:thanks?|thank\s+you|thx|syami|bro|man|yaar))*[\s!.]*$", re.I)


def is_acknowledgement(text: str) -> bool:
    return bool(_ACK.match(text.strip()))


# Folder listing (D-131): the real folders on disk, not a search. "list folders", "what folders are in my workspace",
# "show me the temp folder", "/folders tree". The reference words of a search ("folder about X") do not match.
# A folder's name in those forms: "temp", "My Notes"; never a request for files ("all images in the Downloads folder").
_FOLDER_NAME = r"(?!(?:all|every|only|any)\b)(?:(?!(?:in|inside|of|from|about|with|for|to|on|under|files?)\b)[\w.&+-]+\s*){1,4}?"
_FOLDER_LIST = re.compile(
    r"^(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:list|show(?:\s+me)?|what(?:'s|\s+is|\s+are)?|which|tell\s+me)\s+"
    r"(?:all\s+)?(?:the\s+|my\s+)?(?:sub)?folders?(?:\s+(?:are|is|do\s+i\s+have|there\s+are))?"
    r"(?:\s+(?:are\s+)?(?:in|inside|under|within)\s+(?P<in>.+?))?(?:\s+(?:are\s+there|there|exist))?[\s?.!]*$"
    r"|^(?:list|show(?:\s+me)?|open)\s+(?:the\s+|my\s+)?(?P<named>" + _FOLDER_NAME + r")\s+folder[\s?.!]*$"
    r"|^what(?:'s|\s+is)\s+(?:in|inside)\s+(?:the\s+|my\s+)?(?P<inside>" + _FOLDER_NAME + r")\s+folder[\s?.!]*$", re.I)
_WORKSPACE_PLACE = re.compile(r"^(?:the\s+|my\s+|this\s+|our\s+)?(?:whole\s+|current\s+|active\s+)?"
                              r"(?:workspace|here|this\s+folder)(?:\s+folder)?$", re.I)


def folder_listing(text: str) -> tuple[str] | None:
    """("",) for the workspace's folders, (name,) for one folder's, or None."""
    match = _FOLDER_LIST.match(text.strip())
    if match is None:
        return None
    place = (match.group("in") or match.group("named") or match.group("inside") or "").strip()
    if _WORKSPACE_PLACE.match(place):
        place = ""
    return (place,)


# Why the latest results matched (D-131): their stored passages, never a model's words.
_EVIDENCE = re.compile(
    r"^(?:so\s+)?(?:what|which\s+parts?)\s+(?:matches|matched|match(?:es)?\s+(?:it|them|there))[\s?.!]*$"
    r"|^why\s+(?:these|those|this|that|them)(?:\s+(?:results?|files?|ones?))?[\s?.!]*$"
    r"|^why\s+(?:did\s+)?(?:these|those|they|them|it)\s+(?:match|matched|come\s+up|show\s+up)[\s?.!]*$"
    r"|^(?:show|explain)(?:\s+me)?\s+(?:the\s+)?(?:matches|evidence|why)(?:\s+for\s+(?:these|those|them))?[\s?.!]*$"
    r"|^how\s+(?:do|did)\s+(?:these|those|they)\s+match[\s?.!]*$", re.I)


def is_evidence_question(text: str) -> bool:
    return bool(_EVIDENCE.match(text.strip()))


_ABOUT = re.compile(r"^(?:who are you|what are you|what is syami|who is syami|tell me about yourself)\b[\s?!.]*$", re.I)
# A question about indexing progress, as a whole line (D-123): the status command, without the model. Narrow on purpose:
# "indexing status report pdf" or "how many files about raft" stay searches.
_STATUS_QUESTION = re.compile(
    r"^(?:(?:hey\s+)?syami[,\s]+)?(?:"
    r"(?:is|has)\s+(?:the\s+)?(?:indexing|syami|scanning|reading)\s+(?:finished|done|complete|completed|over|"
    r"(?:still\s+)?(?:running|going|processing|indexing|scanning|reading))"
    r"|(?:are|is)\s+(?:you|syami)\s+(?:still\s+)?(?:indexing|processing|scanning|reading)(?:\s+(?:my\s+)?files)?"
    r"|(?:are|is)\s+(?:you|syami)\s+(?:done|finished)\s+(?:indexing|processing|scanning|reading)(?:\s+(?:my\s+)?files)?"
    r"|how\s+many\s+files\s+(?:are|have\s+been|have\s+you|has\s+syami)\s+(?:indexed|processed|read|scanned)"
    r"(?:\s+(?:so\s+far|till\s+now|until\s+now|yet))?"
    r"|what(?:'s|\s+is)\s+(?:the\s+)?(?:indexing|index)\s+(?:status|progress)"
    r"|(?:show\s+(?:me\s+)?)?(?:the\s+)?indexing\s+(?:status|progress)"
    r")[\s?!.]*$", re.I)
# "where am I", "what is the current directory we are in" (D-134): the active workspace, never a file search.
_WHERE_QUESTION = re.compile(
    r"^(?:(?:hey\s+)?syami[,\s]+)?(?:where\s+am\s+i|where\s+are\s+we"
    r"|(?:what|which)(?:'s|\s+is)?\s+(?:the\s+|my\s+|our\s+)?(?:current|active|present)\s+"
    r"(?:directory|folder|workspace|location)(?:\s+(?:we|i)(?:'re|\s+are|'m|\s+am)\s+in)?"
    r"|(?:what|which)\s+(?:directory|folder|workspace)\s+(?:am\s+i|are\s+we)\s+in"
    r")(?:\s+(?:now|right\s+now))?[\s?!.]*$", re.I)
_HELP = re.compile(r"^(?:help|what can you do|what do you do|how do (?:i|you) use (?:this|you|syami))\b[\s?!.]*$", re.I)
_BROADER = re.compile(r"^(?:broader|broader search|search (?:more )?broadly|widen (?:the )?search)[\s.!]*$", re.I)
# Actions on result items (M3, §5.5): the reference after the verb must parse as a reference
# (application/session/references.py), or the line is not an action ("open source licences" is a search).
_OPEN = re.compile(r"^(?:open|launch|run)\s+(?P<ref>.+?)\s*$", re.I)
_SHOW_IN_EXPLORER = re.compile(r"^(?:show|reveal|locate|open)\s+(?P<ref>.+?)\s+in\s+(?:the\s+)?(?:file\s+)?explorer\s*$"
                               r"|^(?:open|show)\s+(?:the\s+)?(?:containing\s+)?folder\s+(?:of|for)\s+(?P<ref2>.+?)\s*$",
                               re.I)
# Follow-up questions about one result (D-129): "where is drones mentioned in file one?", "what does 2 say about
# budgets?", "does R1.3 mention kalman?", "find raft in the second". The reference must parse as a result reference,
# so "find notes in the Downloads folder" stays a search.
_PASSAGE = (
    re.compile(r"^(?:where|which\s+part|what\s+part|in\s+which\s+part)\b(?:\s+(?:is|are|was|were|does|do))?\s+"
               r"(?P<terms>.+?)\s+(?:mentioned|discussed|talked\s+about|described|explained|covered|referred\s+to|"
               r"written|said|used|appear|appears|come\s+up|comes\s+up)\s+in\s+(?P<ref>.+?)[\s?.!]*$", re.I),
    re.compile(r"^what\s+(?:does|do|did)\s+(?P<ref>.+?)\s+say\s+about\s+(?P<terms>.+?)[\s?.!]*$", re.I),
    re.compile(r"^(?:does|do|did)\s+(?P<ref>.+?)\s+(?:mention|talk\s+about|discuss|cover|say\s+anything\s+about)\s+"
               r"(?P<terms>.+?)[\s?.!]*$", re.I),
    re.compile(r"^(?:find|show|search\s+for|look\s+for|locate)\s+(?:me\s+)?(?:the\s+)?(?:word\s+|phrase\s+)?"
               r"(?P<terms>.+?)\s+in\s+(?P<ref>.+?)[\s?.!]*$", re.I),
)


def passage_question(text: str) -> tuple[str, str] | None:
    """(reference, words) for a question about where something is said in one result, else None."""
    from syami.application.session.references import parse_selection

    for pattern in _PASSAGE:
        match = pattern.match(text.strip())
        if match is None:
            continue
        reference = match.group("ref").strip()
        terms = re.sub(r"^(?:the|a|an)\s+", "", match.group("terms").strip().strip("\"'“”‘’"), flags=re.I)
        if terms and parse_selection(reference) is not None:
            return reference, terms
    return None


_DETAILS = re.compile(r"^(?:show\s+(?:me\s+)?)?(?:the\s+)?details?\s+(?:of\s+|for\s+|about\s+|on\s+)?(?P<ref>.+?)\s*$", re.I)
_SIMILAR = re.compile(r"^(?:find\s+|show\s+(?:me\s+)?)?(?:(?:more\s+)?(?:images?|photos?|pictures?)\s+"
                      r"(?:similar\s+to|like|that\s+look\s+like)|similar\s+to)\s+(?P<ref>.+?)\s*$", re.I)
_EXCLUDE = re.compile(r"^(?:exclude|drop|hide|skip)\s+(?P<ref>.+?)\s*$", re.I)
_FILTER = re.compile(r"^(?:show\s+(?:me\s+)?)?(?:only|just|all)?\s*(?:the\s+)?(?P<what>[\w.]+)\s+(?:in|from|of)\s+"
                     r"(?P<ref>[Rr]\d+|(?:the\s+)?(?:last|latest|previous|earlier)\s+(?:search|results?|list)|"
                     r"these(?:\s+results)?|those(?:\s+results)?)\s*$", re.I)
_ANSWER = re.compile(r"^\s*\d+(?:\s*[, ]\s*\d+)*\s*$")
_CANCEL = re.compile(r"^(?:cancel|never ?mind|nevermind|forget it|stop)[\s.!]*$", re.I)


_YES = {"yes", "y", "yeah", "yep", "ok", "okay", "confirm", "go ahead", "do it", "haan", "han", "ha"}
_NO = {"no", "n", "nope", "cancel", "nahi", "na", "don't", "dont", "stop"}
_BARE_YES_NO = {"yes", "y", "yeah", "yep", "no", "n", "nope", "haan", "nahi"}


def route(text: str, *, pending_questions: int = 0, pending_confirmation: bool = False) -> Request | None:
    """The request for one line of input, or None for an empty line. While a confirmation is pending,
    only an explicit yes approves it; anything else that is not a no is routed normally (and drops it)."""
    stripped = text.strip()
    if not stripped:
        return None
    if stripped.startswith("/"):
        name, _, rest = stripped[1:].partition(" ")
        command = COMMANDS.get(name.lower(), name.lower())
        return Request(RequestKind.COMMAND, Source.COMMAND, stripped, command=command, args=tuple(rest.split()))
    word = stripped.lower().rstrip(".!")
    if pending_confirmation or word in _BARE_YES_NO:
        # A bare yes or no is never a search. With nothing pending it is answered "nothing to confirm"; it can
        # never approve anything except the one preview or question shown just before it.
        if word in _YES:
            return Request(RequestKind.APPROVE, Source.FAST_PATH, stripped)
        if word in _NO:
            return Request(RequestKind.REJECT, Source.FAST_PATH, stripped)
    if pending_questions and _ANSWER.match(stripped):
        numbers = tuple(int(n) for n in re.findall(r"\d+", stripped))
        return Request(RequestKind.ANSWER, Source.FAST_PATH, stripped, answers=numbers)
    if pending_questions and _CANCEL.match(stripped):
        return Request(RequestKind.CANCEL, Source.FAST_PATH, stripped)
    if stripped.lower() in ("quit", "exit"):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="quit")
    if stripped.lower().rstrip(".!") in ("cls", "clear", "clear screen", "clear the screen"):  # D-129: as typed
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="clear")  # in a terminal
    if turn := _PAGE_TURNS.get(stripped.lower().rstrip(".!")):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command=turn)
    if _BROADER.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="broader")
    if passage := passage_question(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("passage",) + passage)
    if action := _reference_action(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=action)
    if _STATUS_QUESTION.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="status")
    if _WHERE_QUESTION.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="workspaces", args=("info",))
    if _HELP.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="help")
    if _GREETING.match(stripped) or _THANKS.match(stripped) or _ABOUT.match(stripped) or _ACK.match(stripped):
        return Request(RequestKind.CHAT, Source.FAST_PATH, stripped)
    if (listing := folder_listing(stripped)) is not None:
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="folders", args=("tree", *listing))
    if is_evidence_question(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("evidence", "latest"))
    if match := (_SEARCH_ALL.match(stripped) or _SEARCH_ALL_SUFFIX.match(stripped)):
        return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=match.group("q").strip(),
                       everywhere=True)
    from syami.application.preferences import read_instructions

    if read_instructions(stripped):  # "keep your replies short from now on", "from now on, organise by date"
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="prefer")
    from syami.application.personality import read_request

    if read_request(stripped):  # "for this chat, act like a strict mentor", "go back to your normal personality"
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="personality")
    if (task := task_word(stripped)) is not None:
        return Request(RequestKind.TASK, Source.FAST_PATH, stripped, task=task)
    return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=stripped,
                   free_form=needs_model(stripped))


def _reference_action(text: str) -> tuple[str, ...] | None:
    """("details"|"open"|"explorer"|"exclude", reference) or ("filter", type word, set), when the words after
    the verb are a result reference; otherwise None."""
    from syami.application.search.planning.vocabulary import type_family
    from syami.application.session.references import parse_selection

    if match := _SHOW_IN_EXPLORER.match(text):
        reference = match.group("ref") or match.group("ref2")
        if parse_selection(reference) is not None:
            return ("explorer", reference)
    for pattern, action in ((_DETAILS, "details"), (_OPEN, "open"), (_EXCLUDE, "exclude"), (_SIMILAR, "similar")):
        if (match := pattern.match(text)) and parse_selection(match.group("ref")) is not None:
            return (action, match.group("ref"))
    if (match := _FILTER.match(text)) and type_family(match.group("what")) is not None:
        reference = match.group("ref")
        handle = re.search(r"[Rr]\d+", reference)
        set_ref = handle.group(0) if handle else ("previous" if re.search(r"previous|earlier", reference, re.I) else "")
        return ("filter", match.group("what"), set_ref)
    return None


def task_word(text: str) -> str | None:
    """The file operation a request starts with ("move these to Archive" -> "move"), or None."""
    if _DUPLICATES.search(text):
        return "find duplicates"
    body = _POLITE.sub("", text.strip())
    first = re.match(r"[a-z]+", body.lower())
    if first is None:
        return None
    word = first.group(0)
    if word in ("copy", "move", "sort") and re.match(r"[a-z]+\s+of\b", body, re.I):
        return None  # "copy of my resume", "sort of find the hostel form" are searches
    if word in _NEEDS_TARGET and not _TARGET.search(body[len(word):]):
        return None  # "move out checklist for the flat": no files and no destination, so not a file operation
    if word == "clean" and not re.match(r"clean\s*(?:up|out)?\b", body, re.I):
        return None
    if word in ("add", "prefix", "suffix", "replace", "number", "date"):
        from syami.application.tasks.syntax import parse_task

        parsed = parse_task(body)  # a batch rename only when it reads exactly as one ("number of pages" is a search)
        return "rename" if parsed is not None and getattr(parsed, "rename_rule", None) is not None else None
    if word in ("group", "arrange"):
        from syami.application.tasks.syntax import is_sort_form

        return "sort" if is_sort_form(body) else None  # "group R2 by type" sorts; "group project report" is a search
    if word == "make" and not re.search(r"\bfolders?\b", body, re.I):
        return None  # "make" is an action here only for folders
    if word == "create" and not re.search(r"\bfolders?\b", body, re.I):
        return None
    return ACTION_WORDS.get(word)


# The user speaks to Syami (D-123): a chat or off-topic reading of such a line is kept, never searched instead.
_ADDRESSED = re.compile(r"\b(?:you|your|yours|yourself|u|ur|syami|tum|tumhe|tumhara|tumhari|tumse|aap|aapka|aapki|"
                        r"aapko|aapse)\b", re.I)


_CORRECTION = re.compile(r"\b(?:not|no|nor|never|but|excluding|other than|apart from)\b", re.I)


def addresses_syami(text: str) -> bool:
    """Whether the line speaks to Syami (second person, or its name)."""
    return bool(_ADDRESSED.search(text))


def needs_model(text: str) -> bool:
    """A cue word sends a search line to the model (when it is on), unless the planner already reads that cue in full
    (D-123): a cue inside a constraint the planner took ("created earlier this week"), or "only"/"just" restricting the
    line's own topic to a file type ("only Word documents about Kalman tuning", "kalman notes, docx only"). A line
    with no topic of its own ("only the pdfs": a refinement of the latest search) still goes to the model, as does any
    line with another cue."""
    if not _CUES.search(text):
        return False
    from syami.application.search.planning import QueryPlanner
    from syami.domain.query_plan import Field

    plan = QueryPlanner().plan(text)
    if plan.degraded:
        return True
    typed_topic = (bool(plan.topic.lexical_text.strip()) and any(c.field is Field.TYPE for c in plan.constraints)
                   and not _CORRECTION.search(text))  # "only Word documents, not the drafts": the model reads it
    for cue in _CUES.finditer(plan.normalised):
        if any(span.role == "constraint" and span.start <= cue.start() and cue.end() <= span.end for span in plan.spans):
            continue
        if cue.group(0).strip().lower() in ("only", "just") and typed_topic:
            continue
        return True
    return False


def is_plain_search(text: str) -> bool:
    """§2 rule 2: no command, action word, reference or conversational form."""
    request = route(text)
    return request is not None and request.kind is RequestKind.SEARCH and not request.free_form
