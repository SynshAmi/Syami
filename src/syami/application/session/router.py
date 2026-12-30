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
    "plan": "plan",  # a page in the window, questions in the command line
    "mkdir": "mkdir", "copy": "copy", "move": "move", "rename": "rename", "recycle": "recycle", "delete": "delete",
    "undo": "undo", "finish": "finish", "history": "history",
    # organising (M6)
    "sort": "sort", "organise": "sort", "organize": "sort", "gather": "gather",
    "duplicates": "duplicates", "dupes": "duplicates", "cleanup": "cleanup",
    "visual": "visual", "images": "visual", "photos": "visual", "leave-out": "exclude",
    "clear": "clear", "cls": "clear",
    "models": "models", "model": "models",
    "llm": "llm", "assistant": "llm",
    "memory": "memory", "preferences": "memory", "prefs": "memory",
    "quit": "quit", "exit": "quit", "q": "quit",
}

# Whole lines that turn the page of the latest results (D-133); "the previous search" stays a reference.
_PAGE_TURNS = {"more": "more", "show more": "more", "more results": "more", "next": "next", "next page": "next",
               "show me more": "more", "show more results": "more", "more please": "more", "see more": "more",
               "load more": "more", "next results": "next", "show the next page": "next", "show next page": "next",
               "next one": "next", "previous": "previous", "prev": "previous", "previous page": "previous",
               "show the previous page": "previous", "show previous page": "previous", "previous one": "previous",
               "go back a page": "previous"}

# Leading words that make a request a file operation (working default; measured for misroutes in E18).
ACTION_WORDS = {
    "move": "move", "copy": "copy", "delete": "delete", "remove": "delete", "erase": "delete",
    "recycle": "delete", "trash": "delete", "rename": "rename", "organise": "organise", "organize": "organise",
    "sort": "sort", "tidy": "clean up", "clean": "clean up", "declutter": "clean up", "undo": "undo",
    "gather": "gather", "create": "create", "make": "create", "mkdir": "create",
}
_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+syami[,!]?\s+|syami[,!]?\s+)?"
                     r"(?:(?:actually|wait|sorry|oh|hmm|no,|rather|first)[,!]?\s+)*"  # a correction reads as the task it corrects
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
    r"what|why|how(?!\s+to\b)|who|whom|when|where|which|can you|could you|would you|will you|do you|are you|is it|"
    r"tell me|explain|help me|you|"
    # task wording not at the start (M5): the interpreter may read it as a task over shown results
    r"put|shift|chuck|throw|stick|back up|get rid|daal|rakh|hata|le jao|karo|kar do|karna|laga|lagao|badal|badlo)\b"
    r"|(?<=\s)(?:copy|move|remove|delete)\b|\?\s*$|^(?:no|not|but|also|and)\b", re.I)
# Structure (assistant plan M3, D-107): a move, copy or delete names its files or its destination. Without either
# ("move out checklist for the flat", "delete wali files kahan hain") the leading word is not an instruction.
_NEEDS_TARGET = {"move", "copy", "delete", "remove", "erase", "recycle", "trash", "gather"}
_TARGET = re.compile(r"\b(?:in|from|across|throughout)\s+(?:the\s+|my\s+|this\s+)?(?:whole\s+|entire\s+)?workspace\b"
                     r"|\beverywhere\b|\bempty\b|"  # D-131: "delete empty files in the workspace"
                     r"\b(?:\d+|r\d+(?:\.\d+)?|these|those|them|this|that|it|all|every|both|everything|each|first|second|"
                     r"third|fourth|fifth|last|top)\b|[\"']|\b[A-Za-z]:[\\/]|\\\\|\b(?:to|into|inside|under|onto)\s+\S"
                     r"|\b(?:in|from)\s+(?:the\s+|my\s+)?(?:desktop|documents|downloads|pictures|music|videos)\b"
                     r"|\b(?:files|items|contents|stuff)\s+(?:in|from|inside)\s+\S", re.I)  # "delete the files in temp"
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


_DUPLICATES = re.compile(r"\b(?:find|show|list)\s+(?:all\s+|my\s+|the\s+)*duplicates?\b|\bduplicate files\b|"
                         r"^\W*(?:please\s+)?(?:delete|remove|clear|clean\s+up|get\s+rid\s+of)\s+(?:all\s+|my\s+|the\s+)*(?:duplicates?|extra\s+copies)\W*$", re.I)
_GREETING = re.compile(r"^(?:hi|hello|hey|yo|hola|namaste|good (?:morning|afternoon|evening))\b[\s!.,]*(?:syami)?[\s!.]*$", re.I)
_THANKS = re.compile(r"^(?:thanks|thank you|thx|ty|shukriya|dhanyavaad)\b[\s!.,a-z'’]*$", re.I)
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
    r"(?:all\s+)?(?:the\s+|my\s+)?(?:sub)?(?:folders?|director(?:y|ies))(?:\s+(?:are|is|do\s+i\s+have|there\s+are))?"
    r"(?:\s+(?:are\s+)?(?:in|inside|under|within|of)\s+(?P<in>.+?))?(?:\s+(?:are\s+there|there|exist)(?:\s+here)?|\s+here)?[\s?.!]*$"
    r"|^(?:list|show(?:\s+me)?|open)\s+(?:the\s+|my\s+)?(?P<named>" + _FOLDER_NAME + r")\s+folder[\s?.!]*$"
    r"|^what\s+projects\s+(?:do\s+i\s+have|are\s+there)(?:\s+(?:here|in\s+(?:this|my)\s+workspace))?[\s?.!]*$", re.I)
_WORKSPACE_PLACE = re.compile(r"^(?:the\s+|my\s+|this\s+|our\s+)?(?:whole\s+|current\s+|active\s+)?"
                              r"(?:workspace|here|this\s+folder)(?:\s+folder)?$", re.I)


def folder_listing(text: str) -> tuple[str] | None:
    """("",) for the workspace's folders, (name,) for one folder's, or None."""
    match = _FOLDER_LIST.match(text.strip())
    if match is None:
        return None
    place = (match.group("in") or match.group("named") or "").strip()
    if _WORKSPACE_PLACE.match(place):
        place = ""
    return (place,)


# A folder's contents (D-135): its files and subfolders, as a numbered list later turns can refer to. "show me the
# contents of my workspace", "list files in the temp folder", "what's inside the docs folder", "list everything here".
# A request for kinds of files ("list pdf files in temp") is not this: it stays a search or a complete list.
_CONTENTS = re.compile(
    r"^(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:show|list|display|give|tell)(?:\s+me)?\s+(?:(?:all|every)\s+)?(?:the\s+|what\s+is\s+)?"
    r"(?:contents?|everything|(?:files?|items?)(?:\s+and\s+folders)?)\s+(?:of|in|inside|from|within|under)\s+(?P<place>.+?)[\s?.!]*$"
    r"|^(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:show|tell)(?:\s+me)?\s+what(?:'s|\s+is|\s+are)\s+(?:in|inside)\s+(?P<show_in>.+?)[\s?.!]*$"
    r"|^(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:explore|browse|look\s+inside)\s+(?:the\s+|my\s+)?(?P<explore>.+?)(?:\s+folder)?[\s?.!]*$"
    r"|^what(?:'s|\s+is|\s+are)?\s+(?:in|inside)\s+(?P<folder>(?:the\s+|my\s+)?" + _FOLDER_NAME + r"\s+folder|"
    r"(?:the\s+|my\s+|this\s+)?(?:current\s+|active\s+)?workspace|here)[\s?.!]*$"
    r"|^what(?:'s|\s+is|\s+are)?\s+(?:in|inside)\s+(?P<folder_bare>(?:the\s+|my\s+)?(?!a\b|an\b)[\w.&+-]+(?:\s+[\w.&+-]+){0,3})[\s?.!]*$"
    r"|^what\s+(?:files|items)\s+(?:are|do\s+i\s+have)\s+(?:in|inside)\s+(?P<files>.+?)[\s?.!]*$"
    # D-136: "contents of Meetings please", "list what Acme contains", "what does X have in it?"
    r"|^(?:the\s+)?contents?\s+of\s+(?P<bare>(?:the\s+|my\s+)?(?:" + _FOLDER_NAME + r"\s+folder|[\w.&+-]+))(?:,?\s+please)?[\s?.!]*$"
    r"|^(?:show|list|tell)(?:\s+me)?\s+what\s+(?P<has>(?:the\s+|my\s+)?(?:" + _FOLDER_NAME + r"\s+folder|[\w.&+-]+))\s+"
    r"(?:contains|holds|has\s+in\s+it)[\s?.!]*$"
    r"|^what\s+(?:does|do)\s+(?P<has2>(?:the\s+|my\s+)?(?:" + _FOLDER_NAME + r"\s+folder|[\w.&+-]+))\s+"
    r"(?:have\s+in\s+it|contain|hold)[\s?.!]*$"
    r"|^(?:open\s+up|open)\s+(?:the\s+|my\s+)?(?P<open_list>" + _FOLDER_NAME + r")\s+folder\s+and\s+(?:list|show)\s+(?:it|its\s+contents)[\s?.!]*$", re.I)


def contents_listing(text: str) -> str | None:
    """The place whose contents are asked for: "" for the active workspace, else the words naming a folder (the
    session resolves them: a folder in the workspace, or the workspace's own name). None when not asked."""
    match = _CONTENTS.match(text.strip())
    if match is None:
        return None
    place = next((match.group(g) for g in ("place", "show_in", "explore", "folder", "folder_bare", "files", "bare", "has", "has2", "open_list") if match.group(g)), "").strip()
    place = re.sub(r"[\s,]+please$", "", place, flags=re.I)
    place = re.sub(r"^(?:the|my)\s+", "", place, flags=re.I)
    place = re.sub(r"\s+folder$", "", place, flags=re.I).strip()
    return "" if _WORKSPACE_PLACE.match(place) or re.fullmatch(r"(?:this\s+)?(?:current\s+|active\s+)?workspace", place, re.I) \
        else place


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
    r"|(?:what|which)\s+(?:directory|folder|workspace)\s+(?:am\s+i|are\s+we)\s+(?:(?:currently\s+)?working\s+|currently\s+)?in"
    r"|(?:(?:give\s+(?:me\s+)?|show\s+(?:me\s+)?)?(?:an?\s+)?(?:overview|summary)\s+of\s+(?:the\s+|my\s+|this\s+)?workspace)"
    r"|(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:tell\s+me\s+about|describe|summari[sz]e(?:\s+what\s+is\s+in)?)\s+(?:the\s+|my\s+|this\s+)?workspace"
    r"|(?:what|which)\s+(?:file\s+types?|kinds?\s+of\s+files?)\s+(?:(?:do\s+i\s+have|are\s+there)(?:\s+in\s+(?:the\s+|my\s+|this\s+)?workspace)?|are\s+in\s+(?:the\s+|my\s+|this\s+)?workspace)"
    r"|how\s+many\s+files?\s+and\s+folders?\s+(?:do\s+i\s+have|are\s+there(?:\s+in\s+(?:the\s+|my\s+|this\s+)?workspace)?|are\s+in\s+(?:the\s+|my\s+|this\s+)?workspace)"
    r")(?:\s+(?:now|right\s+now))?[\s?!.]*$", re.I)
# What Syami just did (D-135): the task history, never a search for the words.
_HISTORY_QUESTION = re.compile(r"^(?:so\s+)?(?:what\s+(?:did|have)\s+you\s+(?:just\s+)?(?:do|done|change|changed|move|moved)"
                               r"|(?:show|open|see|view)\s+(?:me\s+)?(?:the\s+|my\s+|your\s+)?(?:history|(?:recent|last|past)\s+changes)(?=[\s?.!]*$)"
                               r"|what\s+(?:just\s+)?happened|what\s+was\s+(?:just\s+)?(?:done|changed))\b[\s\w]*[?.!]*$", re.I)
# "how many PDF files do I have" (D-135): the complete list of those files, whose count the reply states.
_HOW_MANY = re.compile(r"^(?:how\s+many|(?P<count>count(?:\s+up)?|(?:what(?:'s|\s+is)\s+)?the\s+number\s+of|number\s+of))"
                       r"\s+(?P<what>.+?)(?:\s+(?:do|did)\s+(?:i|we)\s+(?:have|got)|\s+are\s+there|"
                       r"\s+have\s+i\s+got)?(?P<place>\s+(?:in|inside)\s+.+?)?[\s?.!]*$", re.I)
# A reference after a filler word ("yeah, the 4 one"): the filler is not part of it.
_FILLER_LEAD = re.compile(r"^(?:yeah|yes|yep|yup|ok|okay|so|um+|uh+|hmm+|and|now|right|alright)\b[,!.\s]+", re.I)
_REFERENCE_WORD = re.compile(r"\b(?:the|one|number|no\.?|#|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|"
                             r"tenth|last|\d+(?:st|nd|rd|th))\b", re.I)
_HELP = re.compile(r"^(?:help|what can you do|what do you do|how do (?:i|you) use (?:this|you|syami))\b[\s?!.]*$", re.I)
# Setting up Syami itself ("how do I add a workspace?", "switch workspace") is a command, not a file search (D-136)
_SETUP = re.compile(r"^(?:(?:how\s+(?:do|can|should)\s+i|how\s+to|i\s+(?:want|need)\s+to|(?:can|could)\s+(?:you|i))\s+)?"
                    r"(?:add|create|make|set\s+up|start|switch|change|use)\s+(?:a\s+|an?other\s+|new\s+|the\s+|my\s+)*"
                    r"workspaces?(?:\s+(?:called|named))?(?:\s+\S+)?[\s?.!]*$", re.I)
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


_DETAILS = re.compile(r"^(?:(?:show\s+(?:me\s+)?)?(?:the\s+)?details?\s+(?:of\s+|for\s+|about\s+|on\s+)?"
                      # an inquiry about a shown item, only with a result reference after it (D-136)
                      r"|(?:(?:can\s+you\s+)?tell\s+me\s+(?:more\s+)?about|(?:more\s+)?info(?:rmation)?\s+(?:on|about)|"
                      r"describe|what(?:'s|\s+is)(?:\s+in)?)\s+)(?P<ref>.+?)\s*[?.!]*$", re.I)
# Why a listed file is there: its details say what matched (2026-12-28: "what matches in 2" was called off-topic).
_WHY_LISTED = (
    re.compile(r"^(?:what|which\s+(?:part|words?|bit)|where|how)\s+(?:exactly\s+)?(?:(?:does|do|did|is|was)\s+)?(?:it\s+)?(?:match(?:es|ed|ing)?|the\s+match|found)\s+"
               r"(?:in|with|for|from)\s+(?P<ref>.+?)\s*[?.!]*$", re.I),
    re.compile(r"^(?:why|how|what)\s+(?:does|did|do|is|was|has|have|are|were)\s+(?P<ref>.+?)\s+(?:(?:a\s+)?match(?:ed|es|ing)?|(?:in\s+)?here|there|listed|shown|"
               r"found|included|relevant|related|on\s+(?:the|this)\s+list|in\s+(?:the|this|these|my)\s+(?:list|results?|search))\s*[?.!]*$", re.I),
    re.compile(r"^why\s+(?:did|do|have)\s+you\s+(?:show|shown|find|found|list|listed|pick|picked|include|included)\s+(?:me\s+)?(?P<ref>.+?)\s*[?.!]*$", re.I),
    re.compile(r"^(?:why|how\s+come)\s+(?P<ref>.+?)\s*[?.!]*$", re.I),
)
# "remove the pdfs from the list": the list gets shorter, no file is touched
_TAKE_OUT = re.compile(r"^(?:remove|take|drop|leave|exclude|hide|throw)\s+(?:out\s+)?(?P<ref>.+?)\s+(?:out\s+)?(?:from|of|off)\s+"
                       r"(?:the|this|these|that|my)\s*(?:list|results?|selection|search)[\s.!]*$", re.I)
_SIMILAR = re.compile(r"^(?:find\s+|show\s+(?:me\s+)?)?(?:(?:more\s+)?(?:images?|photos?|pictures?)\s+"
                      r"(?:similar\s+to|like|that\s+look\s+like)|similar\s+to)\s+(?P<ref>.+?)\s*$", re.I)
_EXCLUDE = re.compile(r"^(?:exclude|drop|hide|skip|leave\s+out|remove\s+from\s+(?:the\s+)?(?:results?|list))\s+(?P<ref>.+?)\s*$",
                      re.I)
# Narrowing the latest results (D-135): "just the java ones", "now only the ones in notes", "only pdf ones".
_NARROW = re.compile(r"^(?:(?:now|then|ok|okay|and|so)[,]?\s+)?(?:show\s+(?:me\s+)?)?(?:just|only)\s+(?:show\s+(?:me\s+)?)?"
                     r"(?:the\s+)?(?:(?P<what>[\w.+#-]+(?:\s+[\w.+#-]+)?)\s+ones|ones\s+(?:(?:in|inside|under)\s+"
                     r"(?:the\s+|my\s+)?(?P<folder>[\w .&+-]+?)(?:\s+folder)?|(?:named|called|with)\s+(?P<word>[\w.+#-]+)))"
                     r"(?:\s+(?:of\s+(?:them|those|these)|please))?\s*$", re.I)
_FILTER = re.compile(r"^(?:show\s+(?:me\s+)?)?(?:only|just|all)?\s*(?:the\s+)?(?P<what>[\w.]+)\s+(?:in|from|of)\s+"
                     r"(?P<ref>[Rr]\d+|(?:the\s+)?(?:last|latest|previous|earlier)\s+(?:search|results?|list)|"
                     r"these(?:\s+results)?|those(?:\s+results)?)\s*$", re.I)
# A follow-up refining the latest results (D-136): its opening cue says how; the session checks that the rest names
# file details only (the planner, the workspace's folders, a year), else the line is read as typed.
_REFINE = re.compile(
    r"^(?:(?:ok(?:ay)?|now|then|so|but|and|no)[,]?\s+)*(?:"
    r"(?P<keep>only(?:\s+show)?|just|keep(?:\s+only)?|narrow(?:\s+(?:it|them|this|that|those|these))?(?:\s+down)?(?:\s+to)?|"
    r"filter(?:\s+(?:it|them|this|that|those|these))?(?:\s+(?:to|by))?|limit(?:\s+(?:it|them|this|that))?\s+to)|"
    r"(?P<drop>not|exclude|excluding|without|except|leave\s+out|skip|hide|minus)|"
    r"(?P<switch>what\s+about|how\s+about|same\s+(?:but|for|with)|do\s+the\s+same\s+(?:for|with)|now\s+(?:for\s+)?(?=the\b)|and))\b\s*(?P<rest>.*?)[\s?.!]*$", re.I)
_WIDEN = re.compile(r"\b(?:everywhere|all\s+(?:the\s+)?folders|every\s+folder|any\s+folder|not\s+(?:just|only)|"
                    r"(?:drop|remove|clear|lose)\s+the\s+(?:folder\s+)?filter)\b", re.I)
_REFERS = re.compile(r"\b(?:ones?|those|these|them|it|that|what's|whats|anything|everything)\b", re.I)


def refinement(text: str) -> tuple[str, str] | None:
    """("keep" | "drop" | "switch" | "widen", the rest of the line) for a line shaped like a refinement of the
    latest results, else None. "keep" needs a word referring back or no file type of its own: "only pdfs" alone may
    be a new request ("Only MD files", D-135) and stays one."""
    stripped = text.strip()
    if _WIDEN.search(stripped):
        return ("widen", _WIDEN.sub(" ", stripped))
    match = _REFINE.match(stripped)
    if match is None:
        return None
    how = next(name for name in ("keep", "drop", "switch") if match.group(name))
    # "keep only what's in Reports": the words pointing at the files are not details of them
    rest = re.sub(r"^(?:what(?:'s|\s+is|ever(?:'s|\s+is)?)|anything|everything)\s+(?=(?:in|inside|under|from)\b)",
                  "", match.group("rest"), flags=re.I)
    return (how, rest)


def refers_back(text: str) -> bool:
    return bool(_REFERS.search(text))


_RESUME = re.compile(r"^(?:resume|continue|go\s+back\s+to\s+(?:that|the\s+task|what\s+we\s+were\s+doing)|"
                     r"back\s+to\s+(?:that|the\s+task)|finish\s+(?:that|what\s+we\s+were\s+doing))[\s?.!]*$", re.I)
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
    if _RESUME.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="resume_task")
    if (lead := _FILLER_LEAD.match(stripped)) and (reference := _single_reference(stripped[lead.end():])):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("details", reference))
    if passage := passage_question(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("passage",) + passage)
    if action := _reference_action(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=action)
    if _STATUS_QUESTION.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="status")
    if _WHERE_QUESTION.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="workspaces", args=("info",))
    if _HELP.match(stripped) or _SETUP.match(_POLITE.sub("", stripped).strip()):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="help")
    if _HISTORY_QUESTION.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="history")
    if _GREETING.match(stripped) or _THANKS.match(stripped) or _ABOUT.match(stripped) or _ACK.match(stripped):
        return Request(RequestKind.CHAT, Source.FAST_PATH, stripped)
    if (place := contents_listing(stripped)) is not None:
        if place == "" and re.search(r"\b(?:every|all)\s+files?\b", stripped, re.I):
            return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text="all files")
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="contents", args=(place,) if place else ())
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
    from syami.application.tasks.syntax import find_then

    if (steps := find_then(stripped)) is not None:  # "find the notes on raft and move them to X": found first, and then
        return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=steps[0], task=steps[1])  # picked
    if (match := _HOW_MANY.match(stripped)) and (not match.group("count") or _FILE_WORDS.search(match.group("what"))):
        what = re.sub(r"^(?:of\s+)?(?:my|the)\s+", "", match.group("what"), flags=re.I)
        return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped,
                       search_text=f"all {what}{match.group('place') or ''}")
    sentences = re.split(r"(?<=[.!?])\s+", stripped)
    if len(sentences) > 1 and re.match(r"^(?:but\s+)?(?:only|just)\b", sentences[-1], re.I):
        # "It has PDFs too. Only MD files.": the last sentence is the instruction; the ones before describe the problem
        return route(sentences[-1], pending_questions=pending_questions, pending_confirmation=pending_confirmation)
    return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=stripped,
                   free_form=needs_model(stripped) or not_a_search(stripped) == "off_topic")


def _single_reference(text: str) -> str | None:
    """`text` when it is a whole-line reference to one result ("the 4 one", "the second"), else None."""
    from syami.application.session.references import parse_selection

    text = text.strip().rstrip(".!?").strip()
    phrase = parse_selection(text) if _REFERENCE_WORD.search(text) else None
    return text if phrase is not None and len(phrase.numbers) == 1 and not phrase.all_items else None


# Not a search (D-135), for the turns no model reads: an action Syami cannot do, at the start and aimed at something
# ("convert report.pdf to word", "book me a flight", "email the report"), or a question that names no file ("what's
# the weather tomorrow"). The session still searches such a line when the files are about it (the D-123 evidence).
# "make a pdf of my notes", "turn these into a presentation": a new file out of others
_MAKE_FROM = re.compile(r"^(?:(?:make|create|generate|build|prepare)\s+(?:me\s+)?(?:an?|the|one)\s+(?:\w+\s+)?(?:pdf|zip(?:\s+file)?|slides?|slideshow|presentation|spreadsheet|collage|document|summary|report)"
                        r"\s+(?:of|from|with|out\s+of|for|about)|turn\s+.+\sinto\s+(?:an?|one)\s+)\b", re.I)
_UNSUPPORTED = re.compile(
    r"^(?P<verb>convert|translate|compress|zip|unzip|archive|extract|untar|unarchive|email|e-mail|mail|send|forward|share|upload|download|print|encrypt|decrypt|"
    r"edit|merge|split|resize|rotate|crop|tag|hide|lock|password[\s-]protect|install|uninstall|play|book|buy|order|call|text|message|schedule|remind|post|tweet|"
    r"summari[sz]e|write|draft)\s+(?:me\s+|us\s+|a\s+|an\s+|the\s+|my\s+|this\b|that\b|these\b|those\b|it\b|"
    r"them\b|some\s+|all\s+|(?:r?\d{1,2}|r\d+)(?:\s*(?:,|and|-|to)\s*(?:r?\d{1,2}|r\d+))*\b|\S+\.[A-Za-z0-9]{1,5}\b)", re.I)
_CREATE_FILE = re.compile(
    r"^(?:"
    r"(?:create|make|touch)\s+(?:a|an|one)\s+(?:(?:new|empty|blank|text|markdown|md|json|csv|python)\s+)*file\b|"
    r"(?:create|make|touch)\s+(?:(?:a|an|the|new|empty|blank)\s+)*(?:\S+\.[A-Za-z0-9]{1,5}\b|file\s+(?:called|named)\b)|"
    r"touch\s+(?:a\s+|an\s+|the\s+|new\s+|empty\s+)?files?\b"
    r")",
    re.I,
)
_MERGE_FOLDERS = re.compile(r"^merge\s+\S.+?\s+(?:in)?to\s+\S", re.I)
_FILE_ACTION_VERBS = frozenset({
    "convert", "compress", "zip", "unzip", "archive", "extract", "untar", "unarchive",
    "encrypt", "decrypt", "edit", "merge", "split", "resize",
})
_FILE_WORDS = re.compile(r"\b(?:files?|folders?|documents?|docs?|workspace|director(?:y|ies)|pdfs?|notes?|reports?|decks?|"
                         r"slides?|images?|photos?|pictures?|spreadsheets?|sheets?|presentations?|markdown|md|txt|"
                         r"word|excel|results?)\b|\S\.[A-Za-z0-9]{1,5}\b", re.I)
# "delete old files", "empty the Notes folder": a deletion that doesn't say which files. A search would be a strange answer
_UNCLEAR_DELETE = re.compile(r"^(?:(?:delete|remove|erase|trash|get\s+rid\s+of)\s+(?:[\w-]+\s+){0,3}(?:files|folders|documents|things|stuff)\b|"
                             r"(?:empty|clear)\s+(?:out\s+)?(?:the\s+|my\s+|this\s+)?(?:[\w-]+\s+){0,3}folder$)", re.I)
_OPEN_QUESTION = re.compile(r"^(?:what|what's|whats|how(?!\s+to\b)|when|who|why)\b", re.I)


def not_a_search(text: str) -> str | None:
    """"unsupported" (an action Syami cannot do, on files), "unclear_delete" (a deletion of files it can't tell),
    "off_topic" (a question or an action about something else), or None (the line may be a search)."""
    body = _POLITE.sub("", text.strip()).strip().rstrip(".!? ")
    if _CREATE_FILE.match(body) and not re.search(r"\bfolders?\b", body, re.I):
        return "unsupported"
    if _MAKE_FROM.match(body) or _MERGE_FOLDERS.match(body) or re.match(r"empty\s+(?:out\s+)?(?:the\s+|my\s+)?(?:recycle\s+bin|trash)$", body, re.I):
        return "unsupported"
    if _UNCLEAR_DELETE.match(body):
        return "unclear_delete"
    if match := _UNSUPPORTED.match(body):
        if _FILE_WORDS.search(body):
            return "unsupported"
        if re.match(r"(?:these|those|this|it|them)\b", body[match.end("verb"):].strip(), re.I):
            return "unsupported"  # "email this to Bob": what is pointed at here is a file
        if match.group("verb").lower() in _FILE_ACTION_VERBS and re.search(
            r"\b(?:these|those|them|it|this|that|r?\d{1,2}|r\d+)\b", body[match.start():], re.I
        ):
            return "unsupported"
        return "off_topic"
    if _OPEN_QUESTION.match(body) and not _FILE_WORDS.search(body) and not ((count := _HOW_MANY.match(body)) and _names_files("my " + count["what"])):
        return "off_topic"
    return None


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
    for pattern in _WHY_LISTED:
        if (match := pattern.match(text)) and parse_selection(match.group("ref")) is not None and re.search(
                r"\d|\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|one)\b", match.group("ref"), re.I):
            return ("details", match.group("ref"))
    taken_out = _TAKE_OUT.match(text)
    if taken_out and parse_selection(taken_out.group("ref")) is not None:
        return ("exclude", taken_out.group("ref"))
    if match := taken_out or _EXCLUDE.match(text.rstrip(".!")):  # "exclude the PDFs": a type left out of the latest results
        what = re.sub(r"^(?:the|all|any)\s+|\s+(?:files?|documents?)$", "", match.group("ref"), flags=re.I)
        if type_family(what) is not None:
            return ("filter", what, "", "out")
    if match := _NARROW.match(text.rstrip(".!")):
        if match.group("folder"):
            return ("narrow", "folder", match.group("folder").strip())
        return ("narrow", "name", match.group("what") or match.group("word"))  # a type word filters by type
    if (match := _FILTER.match(text)) and type_family(match.group("what")) is not None:
        reference = match.group("ref")
        handle = re.search(r"[Rr]\d+", reference)
        set_ref = handle.group(0) if handle else ("previous" if re.search(r"previous|earlier", reference, re.I) else "")
        return ("filter", match.group("what"), set_ref)
    return None


_IMPERATIVE_NOUN = re.compile(
    r"^(?:the|my|our)\s+(?:[\w-]+\s+){0,2}(?:files?|folders?|documents?|docs?|pdfs?|notes?|items?|pictures?|"
    r"photos?|slides?|sheets?|spreadsheets?)\b", re.I)


def _names_files(words: str) -> bool:
    """What an operation is asked for, when it can only be files: a kind of them ("screenshots", "the videos"), or several of
    the user's own said by what they are ("my invoices", "the old drafts"). "Remove the noise" is not."""
    from syami.application.search.planning.vocabulary import SUBJECT_TOO, several_kinds
    from syami.application.tasks.syntax import describes_several, names_a_kind

    bare = re.sub(r"^(?:the|my|our)\s+", "", words.strip().rstrip(".!"), flags=re.I)
    if names_a_kind(bare):
        return bare.lower() not in SUBJECT_TOO and (bare != words.strip() or bare.lower().endswith("s") or several_kinds(bare) is not None)
    return bare != words.strip() and len(bare.split()) <= 3 and describes_several(bare)


def task_word(text: str) -> str | None:
    """The file operation a request starts with ("move these to Archive" -> "move"), or None."""
    if _DUPLICATES.search(text):
        return "find duplicates"
    from syami.application.tasks.syntax import is_empty_out

    if is_empty_out(text):  # "bring all files out of temp and delete it" (D-135)
        return "move"
    from syami.application.tasks.syntax import task_body, without_limits

    body = task_body(text)
    first = re.match(r"[a-z]+", body.lower())
    if first is None:
        return None
    word = first.group(0)
    if word in ("copy", "move", "sort") and re.match(r"[a-z]+\s+of\b", body, re.I):
        return None  # "copy of my resume", "sort of find the hostel form" are searches
    if word in _NEEDS_TARGET and not _TARGET.search(body[len(word):]):
        tail = body[len(word):].strip()
        if ACTION_WORDS[word] == "delete" and re.search(r"[^\s.]\.[a-z]\w{0,4}(?:\s+in\s+\S.*)?$", tail, re.I) \
                and not re.search(r"\sfrom\s", tail, re.I):
            return "delete"  # "delete old plan.txt", "… in Archive": it names a file
        if ACTION_WORDS[word] in ("move", "copy") and re.fullmatch(r"(?:the\s+(?:file\s+)?)?(?:\"[^\"]+\"|[^\s\"]+)(?<=[\w\"])", tail) \
                and re.search(r"[^\s.]\.[a-z]\w{0,4}\"?$", tail, re.I):
            return ACTION_WORDS[word]  # "move plan.txt": where to is asked
        if not ((_IMPERATIVE_NOUN.match(tail) or _names_files(tail) or _names_files(without_limits(tail)))
                and not re.search(r"\b(?:kahan|where|what|which|when|who|how|wali|checklist|filter)\b|\?\s*$",
                                  tail, re.I)):
            return None  # "move out checklist for the flat": no files and no destination, so not a file operation
    if word == "change":
        return None  # "change the name of …" is already "rename …" here
    if word == "clean" and not re.match(r"clean\s*(?:up|out)?\b", body, re.I):
        return None
    if word in ("add", "prefix", "suffix", "replace", "number", "date"):
        from syami.application.tasks.syntax import parse_task, renames_a_set

        if renames_a_set(body) is not None:  # "add suffix _v2 to the java files"
            return "rename"
        parsed = parse_task(body)  # a batch rename only when it reads exactly as one ("number of pages" is a search)
        return "rename" if parsed is not None and getattr(parsed, "rename_rule", None) is not None else None
    if word in ("group", "arrange"):
        from syami.application.tasks.syntax import is_sort_form

        return "sort" if is_sort_form(body) else None  # "group R2 by type" sorts; "group project report" is a search
    if word in ("put", "place"):  # "put them in PDF_TEST": only with shown files, never "put together a budget"
        if re.match(r"\w+\s+(?:them|these|those|it|this|that|all|every|each|everything)\b|\w+\s+r?\d", body, re.I):
            return "move"
        # "put the pdfs from Inbox into Archive": named files and a destination (D-136); "put the kettle on" is not
        place = re.match(r"\w+\s+(?P<the>the\s+)?(?P<items>.+?)\s+(?:in|into|inside|to)\s+\S", body, re.I)
        from syami.application.tasks.syntax import names_a_kind

        return "move" if place and (names_a_kind(place.group("items")) or _names_files((place.group("the") or "") + place.group("items")) or place.group("the")
                                    and _FILE_WORDS.search(place.group("items"))) else None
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
