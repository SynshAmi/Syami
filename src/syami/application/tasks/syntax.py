"""Task syntax (M4; ASSISTANT_TASKS_MODELS §4, §7.3). One deterministic parser for both forms:

Structured (slash commands; the exact form fixed here):
    /mkdir <path> [<path> ...]                    create folder(s)
    /copy <items> to <folder>                     copy
    /move <items> to <folder>                     move (another drive: copy, verify, then recycle the original)
    /rename <item> to <new name>                  rename one file or folder
    /recycle <items>        (alias /delete)       send to the Recycle Bin
    /undo [<task number>]                         undo the latest (or a given) task
    /finish <task number>                         finish an interrupted move to another drive
    /history [clear]                              recent tasks; clear removes the history

Plain language on the fast path, with the same parts: "move 1-3 to D:\\Archive", "copy R2.4 to Desktop",
"delete the second one", "rename 3 to notes-2024.pdf", "create a folder D:\\Projects\\Thesis",
"create folders Maths, Physics and Chemistry in D:\\College", "move the first three from R1 to Documents".

Organising (M6, D-079), the same parts plus a rule:
    sort <folder or items> by type|extension|year|month|size [into <folder>]
    add prefix <text> to <items>        add suffix <text> to <items>
    replace <text> with <text> in <items>
    number <items> [as <name>]          add date to <items>
    gather <items> into <folder>        (a move)

<items> are result references (application/session/references.py) or full paths (quoted when they contain
spaces). <folder> is a full path, a quoted path, or a known folder (Desktop, Documents, Downloads,
Pictures, Music, Videos), optionally followed by a subfolder ("Documents\\Archive").

The parser never executes, approves or guesses: a request it cannot read exactly gets an explanation with
the form to use.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import os
import re

from syami.application.session.references import SelectionPhrase, parse_selection
from syami.domain.organise import RenameRule
from syami.domain.tasks import TaskType

_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+syami[,!]?\s+|syami[,!]?\s+)?"
                     r"(?:(?:actually|wait|sorry|oh|hmm|no,|rather|now|then|so|first)[,!]?\s+)*"
                     r"(?:please\s+|pls\s+|kindly\s+|can you\s+|could you\s+|would you\s+|will you\s+|just\s+)*", re.I)
_VERBS = {"move": TaskType.MOVE, "copy": TaskType.COPY, "rename": TaskType.RENAME, "delete": TaskType.RECYCLE,
          "remove": TaskType.RECYCLE, "recycle": TaskType.RECYCLE, "trash": TaskType.RECYCLE,
          "erase": TaskType.RECYCLE, "bin": TaskType.RECYCLE, "gather": TaskType.MOVE, "collect": TaskType.MOVE,
          "put": TaskType.MOVE, "place": TaskType.MOVE}
_CREATE = re.compile(r"^(?:create|make|mkdir|new)\s+(?:an?\s+|new\s+|the\s+|(?:empty|separate|two|three|four|five|\d+)\s+(?=(?:new\s+)?(?:folders?|directories)\b))*(?:(?P<plural>folders|directories)|folder|directory)?"
                     r"\s*(?:called|named)?\s*(?P<rest>.*)$", re.I)
_DEST = re.compile(r"\s+(?:to|into|in|inside|under)\s+(?P<dest>\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/].*|\\\\.*|~[\\/].*|"
                   r"(?:my\s+|the\s+)?(?:desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?(?:[\\/].*)?)\s*$", re.I)
_RENAME_TO = re.compile(r"(?:\s+(?:to|as)\s+|(?<=\")\s+)(?P<name>\"[^\"]+\"|'[^']+'|\S.*?)\s*$", re.I)
_QUOTED = re.compile(r"\"([^\"]+)\"|'([^']+)'")
_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/])")
_FROM_RESULTS = re.compile(r"\bfrom\s+(?:the\s+|my\s+|these\s+|this\s+)?(?:results?|list|search(?:es)?)\b", re.I)
_RECYCLE_TAIL = re.compile(r"\s+(?:to|into|in)\s+(?:the\s+)?(?:recycle\s*bin|trash|bin)\s*$", re.I)
_RECYCLE_PHRASE = re.compile(
    r"^(?:move|send|put|place|throw|toss|dump)\s+(?P<items>.+?)\s+(?:to|into|in)\s+(?:the\s+)?(?:recycle\s*bin|trash(?:\s*bin)?)$",
    re.I,
)
_KEEP_ORIGINALS = re.compile(
    r"(?:\s*,\s*|\s+(?:but|and)\s+|\s+)"
    r"(?:"
    r"(?:(?:leave|keep|leaving|keeping)\s+(?:the\s+)?(?:originals?|source(?:\s+files?)?)\s*(?:intact|alone|unchanged|as\s+they\s+are|where\s+they\s+are|there)?)|"
    r"(?:(?:leave|keep|leaving|keeping)\s+(?:them|it)\s+(?:intact|alone|unchanged|as\s+they\s+are|where\s+they\s+are|there))|"
    r"without\s+(?:deleting|removing|erasing|touching|modifying|altering)\s+(?:the\s+)?(?:originals?|source(?:\s+files?)?|them|it|anything)"
    r")\s*$",
    re.I,
)
_PRESERVE_CONTENTS = re.compile(
    r"(?:\s*,\s*|\s+(?:but|and)\s+|\s+)"
    r"(?:preserve|keep|preserving|keeping)\s+(?:all\s+)?(?:its|their|the)\s+contents?\s*$",
    re.I,
)
_MOVE_VERB = re.compile(r"^(?:move|put|place|relocate|shift|transfer)\s+(?P<rest>.+)$", re.I)


def _spaced(text: str) -> str:
    """`text` with single spaces, except inside double quotes: a name may hold two, and long runs are slow to match."""
    return re.sub(r'("[^"]*")|\s{2,}', lambda m: m.group(1) or " ", text.strip())


def move_copy_conflict(text: str) -> str | None:
    """When a move-like request also asks to keep/preserve the originals, return the target+destination remainder
    so the caller can ask whether COPY or MOVE was intended; otherwise None."""
    body = _POLITE.sub("", _spaced(text)).strip().rstrip(".!? ")
    body = re.sub(r"[\s,]+instead$", "", body, flags=re.I)
    if (m := _MOVE_VERB.match(body)) and _KEEP_ORIGINALS.search(body):
        return _KEEP_ORIGINALS.sub("", m.group("rest")).strip()
    return None
_UNDO = re.compile(r"^undo(?:\s+(?:task\s+|#)?(?P<id>\d+)|\s+(?:that|it|this|the\s+last\s+(?:task|one|change|thing)|last|"
                   r"what you (?:just )?did))?[\s.!]*$", re.I)
KNOWN = ("desktop", "documents", "downloads", "pictures", "music", "videos")


_DEST_ANY = re.compile(r"^(?P<items>.*\S)\s+(?:to|into|inside|under|in)\s+(?P<dest>.+?)\s*$", re.I | re.S)
# "in the folder called Inbox to Archive" is where the files are; "in a folder called Notes to Self" where they go
_DEST_CALLED = re.compile(r"\s(?:(?:to|into)\s+|(?:in|inside|under)\s+(?=an?\s|new\s))"
                          r"(?P<dest>(?:an?\s+|the\s+)?(?:(?:brand[\s-]+)?new\s+|fresh\s+)?(?:folder|directory)\s+"
                          r"(?:called|named)\s+\S.*)$", re.I | re.S)  # the name runs to the end: "called Notes to Self"
_WORKSPACE_WORDS = re.compile(r"^(?:right\s+)?(?:here|this\s+folder|the\s+current\s+folder|"
                              r"(?:the\s+|my\s+|this\s+|our\s+)?(?:current\s+|active\s+)?workspace(?:'s)?(?:\s+folder)?)$",
                              re.I)
_POINT = (r"(?:(?:all|both|each)\s+of\s+)?(?:these|those|them|this|that|it)"  # files on the screen, and nothing described
          r"(?:\s+(?:files?|documents?|items?|ones?|pdfs?|photos?|images?|notes?))?")
_CHANGE_NAME = re.compile(r"^change\s+(?:the\s+)?name\s+of\s+(?=\S)", re.I)
# Other words for an operation, rewritten to its own verb before any parsing (D-136): a closed list of verbs and verb
# frames, never whole requests. Everything after the verb is parsed and checked as usual.
_SAME_AS = (
    (_CHANGE_NAME, "rename "),
    (re.compile(r"^(?:duplicate|back\s+up|(?:make|create|put)\s+(?:a\s+)?cop(?:y|ies)\s+of)\s+(?=\S)", re.I), "copy "),
    # tidying "by type" sorts; plain "clean up temp" stays the clean-up report
    (re.compile(r"^(?:tidy|clean)(?:\s+up)?\s+(?!out\b)(?=.+\bby\s+(?:file\s+)?(?:type|kind|extension|ext|year|month|date|size)s?$)",
                re.I), "organise "),
    (re.compile(r"^(?:clear|clean)\s+out\s+(?:the\s+|my\s+)?(?=\S)", re.I), "delete the files in "),
    (re.compile(r"^(?:get\s+rid\s+of|throw\s+(?:away|out))\s+(?=\S)|^bin\s+(?=(?:these|those|them|this|that|it|r?\d[\d.,\s-]*)(?:\s+(?:files?|ones?|documents?|items?))?$)",
                re.I), "delete "),
    (re.compile(r"^throw\s+(?P<items>\S.*?)\s+(?:away|out)$", re.I), r"delete \g<items>"),
    # "shift the notes to Archive"; "transfer certificate pdf" says no place and stays a search
    (re.compile(rf"^(?:shift|transfer|relocate|store)\s+(?=(?:{_POINT}|r?\d+(?:(?:[\s,.-]|and|to)+r?\d+)*"
                r"|(?:all|every|the|my)\s+(?:\S+\s+){0,2}(?:files?|documents?|pdfs?|notes?|photos?|pictures?|images?|videos?|slides"
                r"|spreadsheets?|presentations?|ones?|results))\s+(?:to|into|in|inside|under)\s)", re.I), "move "),
    # "I want these in Archive"; "I want all text files in Archive" asks to see them, so only "into" moves those
    (re.compile(r"^(?:i\s+(?:want|need|would\s+like)|i'd\s+like)\s+(?="
                rf"(?:{_POINT}\s+(?:into|(?:in|inside|under)(?=\s.*\bfolder\b))|(?:all\s+of\s+|both\s+of\s+)?(?:these|those|them)"
                r"(?:\s+files)?\s+(?:in|inside|under)|(?:all|every)\b.*\s(?:into|in\s+an?\s+(?:new\s+)?folder))\s)", re.I), "move "),
    (re.compile(r"^(?:(?:add|i\s+(?:want|need))\s+(?=(?:an?\s+)?(?:new\s+)?folder\s+(?:called|named)\b)"
                r"|(?=new\s+folder\s+(?:(?:called|named)\s+\S|[\"']|(?-i:[A-Z0-9])\S*$)))", re.I), "create "),
    (re.compile(r'''^call\s+(?!(?:me|us|you|him|her|it)\b)(?P<a>"[^"]+"|(?:this|that|the)\s+(?:folder|file|one)|\S+)\s+(?P<b>"[^"]+"|\S+)$''', re.I),
     r"rename \g<a> to \g<b>"),
    (re.compile(r"^(?:revert|reverse|roll\s+back)\b", re.I), "undo"),
    (re.compile(r"^take\s+(?P<items>.+?)\s+and\s+(?P<verb>move|copy|put)\s+(?:them|it|those|these)\s+(?=\S)", re.I),
     r"\g<verb> \g<items> "),
    (re.compile(r"^(?!(?:which|what|where|how|why|who|when|whose|should|do|does|can)\b)(?P<items>.+?)\s+should\s+(?:go|be\s+moved)\s+(?=(?:in|into|to)\s)", re.I), r"move \g<items> "),
)


# The user's other ways to say the same thing, as grammar and never as whole requests: every caller (the router, the
# attachments, the preview, the check before the model) reads the one form that comes out.
_STEP = r"(?:move|copy|rename|delete|remove|recycle|trash|erase|bin|sort|organi[sz]e|number|put|place|shift|transfer)"
_AND = r"(?:\s*,\s*(?:and\s+)?(?:then\s+)?|\s+(?:and\s+then|and\s+also|and|then)\s+)"  # between two steps
_THEM = r"(?:(?:all|both|each)\s+of\s+)?(?:these|those|them|it)(?:\s+(?:files?|documents?|items?|ones|all))?"
_QUOTED_NAME = r"\"[^\"]+\"|'[^']+'"
_LEAD_IN = re.compile(rf"^(?:(?:i\s+(?:want|need|would\s+like)|i'd\s+like)\s+(?:you\s+)?to|let'?s|go\s+ahead\s+and)\s+"
                      rf"(?={_STEP}\b|(?:make|create|gather|collect)\b)", re.I)
# "to Archive please", but "called Say Please" is a name
_TAIL = re.compile(r"(?:\s(?-i:please|pls)|\s*,\s*(?:please|pls|thanks|thank\s+you))$", re.I)
_NEW_FOLDER = r"(?:an?\s+|the\s+|one\s+)?(?:(?:(?:brand[\s-]+)?new|fresh|separate|empty|single)\s+)*(?:folder|directory)"
_MAKE = r"(?:(?:create|make|build|add|set\s+up)\s+(?:me\s+)?|(?=(?:a\s+)?new\s+(?:folder|directory)\b))"
# The folder first, then what goes in it: "create a folder called Java Files and move these into it" (also "a Java
# Files folder", and no name at all). The name ends where the next step begins.
def _folder_first(glue: str) -> re.Pattern[str]:
    return re.compile(
        rf"^{_MAKE}(?:{_NEW_FOLDER}(?:\s+(?:called|named))?(?:\s+(?P<name>{_QUOTED_NAME}|(?!(?:and|then)\s)\S.*))?"
        rf"|(?:an?\s+|the\s+)?(?:new\s+)?(?P<name2>{_QUOTED_NAME}|\S.*?)\s+(?:folder|directory))"
        rf"{glue}(?P<verb>move|copy|put|place|add|store|shift|transfer)\s+(?P<items>\S.*?)\s+"
        r"(?:there|(?:in(?:to|side)?|to)\s+(?:it|there|(?:that|this|the)\s+(?:new\s+)?folder))$", re.I)


_FOLDER_FIRST = (_folder_first(_AND), _folder_first(rf"\s+(?=\S+\s+{_THEM}\b)"))  # "make a folder X move them there"
_FIND_THEN = re.compile(
    r"^(?:find|search(?:\s+for)?|look\s+for|locate|get|list|show(?:\s+me)?|select|pick(?:\s+out)?|grab|gather|collect|take)\s+"
    rf"(?:me\s+)?(?P<items>(?!and\b)\S.*?){_AND}(?P<verb>{_STEP})\s+{_THEM}\b(?P<rest>.*)$", re.I)
_TOGETHER = re.compile(rf"^(?:put|place|gather|collect|group|sort|organi[sz]e|arrange|bring)\s+(?P<items>\S.*?)\s+(?:together\s+)?"
                       rf"(?:in|into|inside|under)\s+(?P<dest>{_NEW_FOLDER}\b.*)$", re.I)
_SHOWN = re.compile(r"^(?:all\s+(?:of\s+)?)?(?:the\s+|my\s+)(?:(?:search\s+)?results|selection|(?:whole\s+|entire\s+)?list)$"
                    r"|^everything\s+(?:here|shown|listed|on\s+(?:the\s+)?screen|in\s+(?:the|this)\s+list)$", re.I)
_NAMES = r"(?:the|their|its|all|these|those)\s+(?:file\s*)?names?(?:\s+of\s+(?P<of>\S.*))?"
_PART = rf"(?!(?:something|anything|some|text|words?|an?)\b)(?:{_QUOTED_NAME}|\S+)"  # the text itself, never "something"
_NAME_EDITS = (
    (re.compile(rf"^replace\s+(?P<a>{_PART})\s+with\s+(?P<b>{_PART})\s+in\s+{_NAMES}$", re.I), 'replace {a} with {b} in {of}'),
    (re.compile(rf"^(?:remove|delete|strip|take)\s+(?P<a>{_PART})\s+(?:out\s+of|from)\s+{_NAMES}$", re.I), 'replace {a} with "" in {of}'),
    (re.compile(rf"^(?:put|add|place)\s+(?P<a>{_PART})\s+(?:at|to)\s+the\s+(?:start|beginning|front)\s+of\s+{_NAMES}$", re.I),
     "add prefix {a} to {of}"),
    (re.compile(rf"^(?:put|add|place)\s+(?P<a>{_PART})\s+(?:at|to)\s+the\s+end\s+of\s+{_NAMES}$", re.I), "add suffix {a} to {of}"),
)


def points_at_shown(phrase: str) -> bool:
    """"maybe the first one", "one of these": words for a pick among files shown, so never words to search for."""
    return re.search(r"\b(?:these|those|them|(?:first|second|third|fourth|fifth|last|top|other|next|previous)\s+"
                     r"(?:ones?|two|three|four|five|few|files?|\d+)|(?:one|two|three|some|any|none|most|rest)\s+of)\b", phrase, re.I) is not None


def _says_one(words: list[str]) -> bool:
    """"the text file", "my photo", "pdf": one file of a kind. "The photos" and "my music" are all of that kind."""
    from syami.application.search.planning.vocabulary import type_family

    last = words[-1] if words else ""
    return last in ("file", "document") or (type_family(last) is not None and not last.endswith("s")
                                            and last not in ("music", "audio", "code"))


def names_a_kind(phrase: str) -> bool:
    """`phrase` says which files by kind alone ("java files", "the spreadsheets"): the whole set, never a topic."""
    from syami.application.search.planning.vocabulary import several_kinds, type_family

    phrase = re.sub(r"^(?:the|my|our)\s+", "", phrase.strip(), flags=re.I)
    if several_kinds(phrase):  # "pictures and music", "the .py and .java files"
        return True
    words = re.findall(r"[^\s,]+", phrase.lower())
    if _says_one(words):
        return False  # which one is asked
    words = [w for w in words if w not in ("the", "my", "our", "and", "files", "documents")]
    return bool(words) and all(type_family(w) is not None or re.fullmatch(r"\.[a-z][a-z0-9]{0,9}", w) for w in words)


_FILES_SAID = frozenset("file files document documents doc docs item items stuff things all everything".split())
_NOT_PLURAL = frozenset("physics mathematics maths economics statistics ethics politics news series analysis thesis basis business class canvas "
                        "syllabus census status access process address progress always perhaps".split())


_ORDERED = re.compile(r"^(?:the\s+|my\s+)?(?:(?:top\s+)?(?:\d{1,4}|two|three|four|five|six|seven|eight|nine|ten)\s+)(?:largest|biggest|heaviest|smallest|lightest|"
                      r"oldest|longest|shortest)\s+\S.*$", re.I)  # "the 3 largest files": exactly those, by the files' own details


def describes_several(phrase: str) -> bool:
    """"java related files", "files about java", "my java notes": several files, said by what they are about. Which ones is
    for the user to tick, never one to pick. Not files by name, by number or shown before."""
    words = re.findall(r"[^\s,]+", re.sub(r"^(?:the|my|our)\s+", "", phrase.strip().lower()))
    if not words or points_at_shown(phrase) or re.search(r"[\"'\\\\/*?\d]|\w\.\w", phrase) or not set(words) - _FILES_SAID \
            or re.match(r"(?:all|every|each|this|that|which|any|an?|one|it)$", words[0]) or re.search(r"(?<!related) (?:to|into) ", " ".join(words)):
        return False  # "the same file to scraps" holds where to: it is a whole request, not a set of files
    if re.match(r"(?:files|documents|docs|notes|stuff|things|everything|anything)\s+(?:about|on|for|related\s+to|regarding)\s+\S", " ".join(words)):
        return True
    if _says_one(words):
        return False
    last = words[-1]
    return last in ("stuff", "things") or len(last) > 3 and last.endswith("s") and not last.endswith(("ss", "us", "is")) and last not in _NOT_PLURAL


def one_step(text: str) -> str | None:
    """"find the notes on raft and move them to X" as one change, "move the notes on raft to X"; None for anything else."""
    body = _LEAD_IN.sub("", _TAIL.sub("", _POLITE.sub("", _spaced(text)).strip().rstrip(".!? ")))
    match = _FIND_THEN.match(body)
    return None if match is None else f"{match.group('verb').lower()} {match.group('items').strip()}{match.group('rest')}"


def _points_or_sets(phrase: str) -> bool:
    return (re.match(r"(?:all|every|each)\b", phrase, re.I) is not None or names_a_kind(phrase) or _SHOWN.match(phrase) is not None
            or parse_selection(phrase) is not None)


def find_then(text: str) -> tuple[str, str] | None:
    """("the PDFs about my research", "move 1-3 into Research") for "find ... and move them ...", when the files
    are described by topic: only a search finds them, and which of them is meant is the user's to say."""
    body = _LEAD_IN.sub("", _TAIL.sub("", _POLITE.sub("", _spaced(text)).strip().rstrip(".!? ")))
    match = _FIND_THEN.match(body)
    if match is None or _points_or_sets(match.group("items")):
        return None
    return match.group("items"), f"{match.group('verb').lower()} 1-3{match.group('rest')}"


def _name_first(words: str) -> str:
    """"in Projects called Notes" -> "Notes in Projects"."""
    return re.sub(r"^(?P<where>(?:in|inside|under)\s+\S.*?)\s+(?:called|named)\s+(?P<name>\S.*)$", r"\g<name> \g<where>", words,
                  flags=re.I)


def _same_request(body: str) -> str:
    """`body` in the one form the parser reads: "<verb> <files> to <folder>"."""
    body = re.sub(r"\b(folders?)\s+(?:titled|with\s+the\s+name|by\s+the\s+name\s+of)\s+(?=\S)", r"\1 called ", body, count=1, flags=re.I)
    if match := re.match(r"^(?:in|inside|under)\s+(?P<where>\S.*?),?\s+(?P<make>(?:create|make)\s+\S.*)$", body, re.I):
        body = f"{match.group('make')} in {match.group('where')}"
    if not _MAKE_THEN_TWO.match(body) and (match := next((m for form in _FOLDER_FIRST if (m := form.match(body))), None)):
        verb = "copy" if match.group("verb").lower() == "copy" else "move"
        name = _name_first((match.group("name") or match.group("name2") or "").rstrip(" ,"))
        return f"{verb} {match.group('items')} to a new folder" + (f" called {name}" if name else "")
    if (match := _FIND_THEN.match(body)) and _points_or_sets(match.group("items")):
        body = f"{match.group('verb')} {match.group('items')}{match.group('rest')}"
    if (match := _TOGETHER.match(body)) and _points_or_sets(match.group("items")):
        return f"move {match.group('items')} to {match.group('dest')}"
    for pattern, form in _NAME_EDITS:
        if match := pattern.match(body):
            return form.format(**{**match.groupdict(), "of": match.group("of") or "these"})
    return body


_TWO_STEPS = re.compile(rf"^(?P<a>{_STEP})\s+(?P<how>and(?:\s+(?:then|also))?|or|&|then)\s+(?P<b>{_STEP})\s+(?=\S)", re.I)
_MAKE_THEN_TWO = re.compile(rf"^(?P<a>create|make)\b.*?(?P<how>{_AND})(?P<b>{_STEP})\s+(?:{_THEM}|r?\d[\d.]*)\b.*?{_AND}{_STEP}\s+"
                            rf"(?:{_THEM}|r?\d[\d.]*)\b", re.I)
_THEN_STEP = re.compile(rf"^(?P<a>{_STEP})\b.+?(?P<how>{_AND}|\s+or\s+)(?P<b>{_STEP})\s+"
                        rf"(?:{_THEM}|the\s+(?:originals?|cop(?:y|ies)|rest|others?))\b", re.I)

# "... to Old and then delete the empty folders": the second one has files of its own (it became part of the folder's name, 2026-12-30)
_AFTER_THAT = re.compile(rf"^(?P<a>(?!(?:create|make)\b){_STEP})\b.+?\s(?P<how>(?:and\s+)?(?:then|afterwards)|and(?=\s+{_STEP}\s+(?:the|all|every|any|my)\s))\s+(?P<b>{_STEP})\s+(?=\S)", re.I)


def two_steps(text: str) -> TaskParseError | None:
    """Two operations in one instruction ("delete these and move them to Archive"): never half of it, never a guess."""
    body = _QUOTED.sub("x", task_body(text))
    match = _TWO_STEPS.match(body) or _THEN_STEP.match(body) or _MAKE_THEN_TWO.match(body) or _AFTER_THAT.match(body)
    if match is None or is_empty_out(text):
        return None
    first, second = match.group("a").lower(), match.group("b").lower()
    if match.group("how").strip().lower() == "or":
        return TaskParseError(f"Which one: {first} or {second}? Tell me just that one. Nothing has changed.", settled=True)
    return TaskParseError(f"That's two changes, {first} and then {second}, and I do one at a time, each with its own preview. "
                          "Tell me the first one, then the second. Nothing has changed.", settled=True)


def task_body(text: str) -> str:
    """`text` without politeness or a trailing "instead", its operation said with Syami's own verb."""
    body = _TAIL.sub("", _POLITE.sub("", _spaced(text)).strip().rstrip(".!? "))
    body = re.sub(r"[\s,]+instead$", "", body, flags=re.I)
    body = re.sub(rf"^({_STEP})\s+(?:only|just)\s+(?=\S)", r"\1 ", _LEAD_IN.sub("", body), flags=re.I)  # "copy only the first"
    body = _same_request(body)
    body = _PRESERVE_CONTENTS.sub("", body).strip()
    if not _MOVE_VERB.match(body):
        body = _KEEP_ORIGINALS.sub("", body).strip()
    body = _RECYCLE_PHRASE.sub(r"delete \g<items>", body)
    for pattern, verb in _SAME_AS:
        body = pattern.sub(verb, body, count=1)
    return body


_NEW = r"(?:(?:brand[\s-]+)?new|fresh)\s+"
_NOT_A_NAME = r"(?!(?:in|inside|under|for|with|to|that|which|where|here|and|of|on)\b)"
_FOLDER_CALLED = re.compile(r"^(?:an?\s+|the\s+)?(?:" + _NEW + r")?(?:folder|directory)\s+(?:called|named)\s+(?P<name>.+)$"
                            # "a new folder Unit 2", "a new Unit 2 folder" (D-136): with "new", a name needs no "called"
                            r"|^(?:an?\s+|the\s+)?" + _NEW + r"(?:folder|directory)\s+" + _NOT_A_NAME + r"(?P<name2>\S.*)$"
                            r"|^(?:an?\s+|the\s+)?" + _NEW + r"(?P<name3>\S.*?)\s+(?:folder|directory)$", re.I)
# "a folder", "a new folder for these", "one place": a folder that has no name yet, so its name is asked
_UNNAMED = re.compile(r"^(?:an?|another|some|its\s+own|their\s+own|one)\s+(?:" + _NEW + r"|separate\s+|different\s+|single\s+|"
                      r"empty\s+)*(?:folder|directory)(?:\s+(?:for|with|that|of)\b.*)?$|^" + _NEW + r"(?:folder|directory)$", re.I)
_HERE_TAIL = re.compile(r"\s+(?:here|in\s+(?:here|this\s+folder|(?:the\s+|my\s+|this\s+)?(?:current\s+)?workspace"
                        r"(?:\s+folder)?))$", re.I)


@dataclass(frozen=True)
class Places:
    """Where words like "here", "my workspace" or "the archive" point (D-129): the active workspace's folders.
    Pure: built by the session from its active workspace; the plan's own checks (protected places, collisions)
    still apply to whatever is resolved here, and the preview shows it before any yes."""
    roots: tuple[str, ...] = ()
    shown: bool = True  # whether a list is shown that "everything" can mean; without one it is the workspace

    def folders_named(self, name: str, depth: int = 3, limit: int = 6, files: bool = False) -> list[str]:
        """Existing folders (and with `files`, files) called `name` (any case) inside the workspace, up to `depth`
        levels down."""
        wanted, found = name.casefold(), []
        frontier = [(root, 0) for root in self.roots]
        while frontier and len(found) < limit:
            folder, level = frontier.pop(0)
            try:
                entries = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) and not entry.is_junction():
                    if entry.name.casefold() == wanted:
                        found.append(entry.path)
                    if level + 1 < depth:
                        frontier.append((entry.path, level + 1))
                elif files and entry.is_file(follow_symlinks=False) and entry.name.casefold() == wanted:
                    found.append(entry.path)
        return found


def usable_name(name: str) -> bool:
    """A single folder name: no path separators, no drive, nothing that walks up (D-129: "a folder called ..")."""
    name = name.strip()
    return bool(name) and not re.search(r"[\\/:*?\"<>|]", name) and name not in (".", "..")


def folder_name(words: str) -> str:
    """The name in "folder AP", "a folder AP", 'the folder "AP"', "an AP folder": the word beside it says what AP is.
    Else `words`."""
    match = (re.match(r"^(?:(?:an?|the)\s+)?(?:folder|directory)\s+(?P<name>\S.*)$", words, re.I)
             or re.match(r"^(?:an?|the|my)\s+(?P<name>\S.*?)\s+(?:folder|directory)$", words, re.I))
    return _unquote(match.group("name")).strip() if match is not None else words


def _place(phrase: str, places: Places | None) -> str | TaskParseError | None:
    """The folder `phrase` means in the active workspace, a question when that is unclear, or None (not a
    workspace phrase: the usual rules apply)."""
    if places is None:
        return None
    text = _unquote(phrase).strip()
    if text.endswith(".") and not text.endswith(".."):  # a sentence's full stop, never a ".." name
        text = text[:-1].rstrip()
    roots = places.roots

    def one_root(what: str) -> str | TaskParseError:
        if not roots:
            return TaskParseError(f"There's no active workspace for {what}. Give a full path instead.")
        if len(roots) > 1:
            names = ", ".join(os.path.basename(r.rstrip("\\/")) or r for r in roots)
            return TaskParseError(f"Your workspace has {len(roots)} folders ({names}). Which one? Give its path, for "
                                  f"example {roots[0]}.", text, roots, whose=True)
        return roots[0]
    if _WORKSPACE_WORDS.match(text):
        return one_root(f'"{text}"')
    if match := _FOLDER_CALLED.match(text):
        said = (match.group("name") or match.group("name2") or match.group("name3")).strip()
        name, base = _unquote(said), None
        if name == said and (inner := re.match(r"^(?P<name>\S.*?)\s+(?:in|inside|under)\s+(?P<parent>\S.*)$", said, re.I)):
            # "a new folder called Notes in Projects": inside a folder that is there; else it is part of the name
            parent = _place(inner.group("parent"), places)
            parent = resolve_known(inner.group("parent")) if parent is None else parent
            if isinstance(parent, TaskParseError) and re.search(r"\sinside\s", said, re.I):
                return parent  # "Notes inside University" names a place; "Work in Progress" may be a name
            if isinstance(parent, str):
                name, base = _unquote(inner.group("name")), parent
        name = _unquote(_HERE_TAIL.sub("", name))
        if not usable_name(name):
            return TaskParseError(f"\"{name}\" isn't a folder name Syami can use. Use letters, numbers and spaces.")
        base = base or one_root("a new folder")
        return base if isinstance(base, TaskParseError) else os.path.join(base, name)
    if _UNNAMED.match(text) and not places.folders_named(text):
        return TaskParseError("What should the new folder be called?", phrase, unnamed=True, settled=True)
    bare = re.sub(r"^(?:the|my)\s+|^an?\s+(?=\S.*\sfolder$)", "", text, flags=re.I)  # "a Java Files folder": Java Files
    bare = re.sub(r"\s+folder$", "", bare, flags=re.I).strip()
    if _unquote(phrase) == phrase.strip() and not _ABSOLUTE.match(text) and not places.folders_named(bare):
        either = tuple(_unquote(part) for part in re.split(r"\s*,?\s+or\s+", bare, flags=re.I))
        if len(either) > 1 and all(map(usable_name, either)):  # "to Archive or Projects": the user's choice, never ours
            return TaskParseError(f"Which folder: {' or '.join(either)}?", phrase, either=either, settled=True)
    if bare.lower() in KNOWN or not usable_name(folder_name(bare)) or re.match(r"^[A-Za-z]:", text):
        return None  # a known folder (your real Downloads ...) or a path: the usual rules
    # "into Java Folder" says a name, "into the Java folder" what Java is: so either is looked for first, and then the other
    whole = re.sub(r"^(?:the|my)\s+", "", text, flags=re.I)
    plain = whole == text
    matches = (plain and places.folders_named(whole)) or places.folders_named(bare) or places.folders_named(whole)
    if not matches and (named := folder_name(text if plain else bare)) != bare:  # unless a folder really is called "folder AP"
        bare, matches = named, places.folders_named(named)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        listed = "; ".join(matches[:4])
        return TaskParseError(f'There are {len(matches)} folders called "{bare}" in your workspace ({listed}). Which '
                              "one? Give its full path.", phrase, tuple(matches))
    return TaskParseError(f'There\'s no folder called "{bare}" in your workspace. Give a full path, or say "a new folder '
                          f'called {bare}" to make one.', phrase)


@dataclass(frozen=True)
class ParsedTask:
    task_type: TaskType
    reference: SelectionPhrase | None = None  # result references
    paths: tuple[str, ...] = ()  # explicit full paths
    destination: str | None = None  # folder (copy/move), new name (rename)
    new_paths: tuple[str, ...] = ()  # create folder
    task_number: int | None = None  # undo / finish
    sort_by: str | None = None  # sort
    rename_rule: RenameRule | None = None  # batch rename
    then_remove: str | None = None  # move: the folder to remove once the move has emptied it (D-135)
    but: str = ""  # "except the PDFs": the words for the files that stay as they are


@dataclass(frozen=True)
class TaskParseError:
    message: str
    # D-136: the user's words for a place that could not be settled, so Syami can ask instead of explaining: a folder
    # that is not there (it may be made), or a name with several matches (`candidates`, their full paths).
    phrase: str = ""
    candidates: tuple[str, ...] = ()
    described: bool = False  # the files are described ("the budget spreadsheet"): a search may find them
    either: tuple[str, ...] = ()  # two or more folders named with "or": which one is asked
    unnamed: bool = False  # `phrase` is a new folder without a name: the name is asked
    whose: bool = False  # `candidates` are the workspace's folders: in which of them is asked
    settled: bool = False  # only the user can say what is missing, so the language model is not asked to read it


USAGE = {
    TaskType.MOVE: "move <items> to <folder>, e.g. move 1-3 to D:\\Archive",
    TaskType.COPY: "copy <items> to <folder>, e.g. copy R2.4 to Desktop",
    TaskType.RENAME: "rename <item> to <new name>, e.g. rename 3 to notes-2024.pdf",
    TaskType.RECYCLE: "delete <items>, e.g. delete 2 (it goes to the Recycle Bin)",
    TaskType.CREATE_FOLDER: "create folder <full path>, e.g. create folder D:\\Projects\\Thesis",
    TaskType.SORT: "sort <folder or items> by type|extension|year|month|size, e.g. sort Downloads by type",
    TaskType.BATCH_RENAME: ("add prefix <text> to <items>, add suffix <text> to <items>, replace <text> with <text> "
                            "in <items>, number <items> as <name>, or add date to <items>"),
}


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


def resolve_known(path: str) -> str | None:
    """A full path for a destination: absolute paths as given, known folders through Windows."""
    text = _unquote(path).strip()
    quoted = text != path.strip()
    text = re.sub(r"^(?:my|the)\s+", "", text, flags=re.I)
    if text.startswith("~"):
        text = os.path.expanduser(text)
    if os.path.isabs(text) and re.match(r"^(?:[A-Za-z]:[\\/]|\\\\)", text):
        shorter = re.sub(r"\s+folder$", "", text, flags=re.I)  # "to D:\\Archive folder"; "Java Folder" is a name like any other
        return os.path.normpath(shorter if not quoted and not os.path.isdir(text) and os.path.isdir(shorter) else text)
    text = re.sub(r"\s+folder(?=$|[\\/])", "", text, count=1, flags=re.I)
    head = re.split(r"[\\/]", text, maxsplit=1)[0]
    tail = text[len(head):]
    if head.lower() in KNOWN:
        from syami.infrastructure.filesystem.known_folders import common_locations

        for location in common_locations():
            if location.label.lower() == head.lower():
                return os.path.normpath(location.path + tail)
    return None


def _named(text: str, places: Places | None) -> tuple[None, tuple[str, ...]] | TaskParseError | None:
    """Files or folders named in the workspace ("shopping_list.md", "the Projects_Old folder", "a.txt and b.txt"):
    their paths, a question when a name is ambiguous, or None when a name is not there (D-135)."""
    if places is None or not places.roots:
        return None
    paths: list[str] = []
    parts = re.split(r"\s*,\s*|\s+and\s+", text.strip())
    with_folder = 0
    for part in parts:
        lead = re.match(r"^(?:(?:the|my)\s+)?(?:(file|folder|directory)\s+(?=\S))?", part.strip(), re.I)
        name = part.strip()[lead.end():]
        tail = re.search(r"\s+(folder|directory|file)$", name, re.I)
        name = name[:tail.start()].strip() if tail else name.strip()
        said = (lead.group(1) or (tail.group(1) if tail else "")).lower()  # "the java file" is never the folder Java
        if not usable_name(name):
            return None
        found = [path for path in places.folders_named(name, files=True)
                 if not said or os.path.isdir(path) == (said != "file")]
        if not found and (found := _file_in(part.strip(), places)):
            with_folder += 1
        if not found:
            return None
        if len(found) > 1:
            return TaskParseError(f'There are {len(found)} items called "{name}" in your workspace '
                                  f'({"; ".join(found[:4])}). Which one? Give its full path in quotes.', name, tuple(found))
        paths.append(found[0])
    if with_folder and with_folder != len(parts):  # "plan.txt in Notes and Archive" is not the whole folder Archive, and
        return None  # "a.txt and b.txt in Archive" may mean both there
    return (None, tuple(paths)) if paths else None


def _file_in(text: str, places: Places) -> list[str]:
    """The files "plan.txt in Archive" names: one file by its exact name, directly in a folder of the workspace."""
    split = re.match(r"^(?:(?:the\s+)?file\s+)?(?P<name>\S.*?)\s+(?:in|inside|from)\s+(?:the\s+|my\s+)?(?P<folder>\S.*?)"
                     r"(?:\s+(?:folder|directory))?$", text, re.I)
    if split is None or not usable_name(split.group("name")):
        return []
    return [path for folder in places.folders_named(split.group("folder"))
            if os.path.isfile(path := os.path.join(folder, split.group("name")))]


def _inside(name: str, places: Places | None) -> list[str]:
    """What is called `name`, or lies at the relative path `name`, in the workspace."""
    if places is None:
        return []
    if usable_name(name):
        return places.folders_named(name, files=True)
    if any(part.strip() in ("", ".", "..") for part in re.split(r"[\\/]", name)) or re.search(r'[:*?"<>|]', name):
        return []  # only ever something inside: never the workspace itself, and nothing that walks out of it
    return [path for root in places.roots if os.path.exists(path := os.path.normpath(os.path.join(root, name)))]


def _items(text: str, places: Places | None = None) -> tuple[SelectionPhrase | None, tuple[str, ...]] | TaskParseError:
    text = text.strip()
    quoted = [a or b for a, b in _QUOTED.findall(text)]
    if quoted:
        if _QUOTED.sub(" ", text).replace(",", " ").replace(" and ", " ").strip():
            return TaskParseError("Mix of paths and other words; put each full path in quotes, or use result numbers.")
        paths = []
        for name in quoted:  # a name in quotes is looked for in the workspace, never in the folder Syami runs from
            if _ABSOLUTE.match(name):
                paths.append(os.path.normpath(os.path.expanduser(name)))
                continue
            found = _inside(name, places)
            if len(found) != 1:
                message = (f'There are {len(found)} items called "{name}" in your workspace ({"; ".join(found[:4])}). Which '
                           "one? Give its full path in quotes.") if found else \
                    f'There\'s nothing called "{name}" in your workspace. Give its full path in quotes, or search for it first.'
                return TaskParseError(message, text if len(quoted) == 1 else "", tuple(found), described=not found)
            paths.append(found[0])
        return None, tuple(paths)
    if _SHOWN.match(text):  # "the results", "the selection"
        text = "all of these"
    if _ABSOLUTE.match(text):
        return None, (os.path.normpath(os.path.expanduser(text)),)
    phrase = parse_selection(text)
    if phrase is not None and len(phrase.numbers) > 1 and re.search(r"\bor\b", text, re.I):
        return TaskParseError(f"Which one: {text}? Say just the ones you mean.", settled=True)
    if phrase is None and (named := _named(text, places)) is not None:
        return named
    if phrase is None:
        return TaskParseError(f"I couldn't tell which files \"{text}\" means. Use result numbers (2, 1-3, R2.4) "
                              "or full paths in quotes.", text, described=True)
    return phrase, ()


def parse_task(text: str, places: Places | None = None) -> ParsedTask | TaskParseError | None:
    """`_parse_task`, with "... except X" taken out first and kept beside the task."""
    from syami.application.tasks.everyday import without_exception

    plain, but = without_exception(text)
    parsed = _parse_task(plain, places)
    return replace(parsed, but=but) if but and isinstance(parsed, ParsedTask) else parsed


def _parse_task(text: str, places: Places | None = None) -> ParsedTask | TaskParseError | None:
    """The task in `text`, an explanation of what is missing, or None when `text` is not a task. With `places`
    (the active workspace), "here", "my workspace", "a folder called X" and existing folder names resolve inside it
    (D-129)."""
    if move_copy_conflict(text) is not None:
        return TaskParseError("You asked to move, but also to keep the originals. Should I copy them (keep originals) or move them?")
    if (steps := two_steps(text)) is not None:
        return steps
    body = task_body(text)
    body = re.sub(r"\s+\b(?:that|which)\s+(?:are|were|is)\s+(?=(?:in|inside|under|from|within|modified|created|edited|changed)\b)",
                  " ", body, flags=re.I)
    if not body:
        return None
    if match := _UNDO.match(body):
        return ParsedTask(TaskType.UNDO, task_number=int(match.group("id")) if match.group("id") else None)
    if match := re.match(r"^finish(?:\s+(?:task\s+|#)?(\d+))?$", body, re.I):
        return ParsedTask(TaskType.FINISH, task_number=int(match.group(1)) if match.group(1) else None)
    organised = _parse_organise(body, places)
    if organised is not None:
        return organised
    if (match := _CREATE.match(body)) and (match.group("plural") or re.search(r"\bfolder|director", body, re.I)
                                           or body.lower().startswith("mkdir")):
        return _parse_create(match.group("rest").strip(), bool(match.group("plural")), places)
    verb_match = re.match(r"^(?:send\s+)?(\w+)\s+(.*)$", body, re.I | re.S)
    if verb_match is None:
        return None
    verb, rest = verb_match.group(1).lower(), verb_match.group(2).strip()
    if body.lower().startswith("send ") and _RECYCLE_TAIL.search(body):
        verb = "recycle"
        rest = body[5:]
    task_type = _VERBS.get(verb)
    if task_type is None:
        return None
    if task_type is TaskType.RECYCLE:
        rest = _RECYCLE_TAIL.sub("", rest)
        if _FROM_RESULTS.search(rest):
            return TaskParseError("Do you want to send those files to the Recycle Bin, or only leave them out of the "
                                  "results? To recycle: delete 3 (Syami shows a preview first). To leave out of the "
                                  "results: exclude 3.")
        items = _items(rest, places)
        if isinstance(items, TaskParseError):
            return replace(items, message=f"{items.message} Form: {USAGE[task_type]}.")
        return ParsedTask(task_type, items[0], items[1])
    if task_type is TaskType.RENAME:
        quoted = re.match(r"(?:the\s+)?(?:(?:file|folder)\s+)?\"[^\"]+\"", rest, re.I)
        match = _RENAME_TO.search(rest, quoted.end() if quoted else 0)  # never inside a name such as "Trip to Goa"
        if match is None:
            return TaskParseError(f"Say the new name. Form: {USAGE[task_type]}.")
        items = _items(rest[:match.start()], places)
        if isinstance(items, TaskParseError):
            return replace(items, message=f"{items.message} Form: {USAGE[task_type]}.")
        return ParsedTask(task_type, items[0], items[1], _unquote(match.group("name")))
    match = _DEST_CALLED.search(" " + rest) or _DEST.search(" " + rest)
    items_text = (" " + rest)[:match.start()] if match is not None else None
    if match is None and places is not None and (loose := _DEST_ANY.match(" " + rest)):
        match, items_text = loose, loose.group("items")
    if match is None:
        return TaskParseError(f"Say where to, as a full path or a known folder. Form: {USAGE[task_type]}.")
    destination = _place(match.group("dest"), places)
    if isinstance(destination, TaskParseError):
        which = _items(items_text or "", places)  # the files first: no use asking about a folder for files not understood
        return which if isinstance(which, TaskParseError) and not which.described else destination
    if destination is None:
        destination = resolve_known(match.group("dest"))
    if destination is None:
        return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('dest'))}\". Use a full path, "
                              "e.g. D:\\Archive.")
    items = _items(items_text or "", places)
    if isinstance(items, TaskParseError):
        return replace(items, message=f"{items.message} Form: {USAGE[task_type]}.")
    return ParsedTask(task_type, items[0], items[1], destination)


@dataclass(frozen=True)
class ScopedTask:
    """A task over every file with some file details in a place (D-131): "move all PDFs in Inbox to temp", "delete
    empty files in the workspace", "remove all empty files". Its files come from a complete list of the workspace
    (the same deterministic listing as /list), never from ranked results; the session previews them all."""
    task_type: TaskType
    criteria: str  # the list query: "PDFs in:Inbox", "empty files"
    words: str  # the user's words for the files, for "read as"
    destination: str | None = None  # move/copy
    folder: str | None = None  # the full path of the folder named, or None for the workspace
    stated: bool = True  # a place was stated; without one, a complete list just shown keeps its meaning
    one: bool = False  # "the photo in Trips": one file, so several matches are a question
    then_remove: bool = False  # "... and delete the folder": remove `folder` once the move has emptied it (D-135)
    but: str = ""  # "except the PDFs": the words for the files that stay as they are
    described: bool = False  # "java related files" without "all": only the user can say which ones belong


_SCOPED_VERBS = {"move": TaskType.MOVE, "copy": TaskType.COPY, "delete": TaskType.RECYCLE,
                 "remove": TaskType.RECYCLE, "recycle": TaskType.RECYCLE, "trash": TaskType.RECYCLE,
                 "erase": TaskType.RECYCLE, "put": TaskType.MOVE, "place": TaskType.MOVE,
                 "gather": TaskType.MOVE, "collect": TaskType.MOVE}
# Words that point at shown results: with any of them the files are a result reference, as before.
_RESULT_WORDS = re.compile(r"\b(?:these|those|them|they|it|this|that|its|their|r\d+(?:\.\d+)?|results?|ones|list|"
                           r"first|second|third|fourth|fifth|last|top|previous|earlier|above|shown|found|of\s+them|"
                           r"\d+)\b", re.I)
_WORKSPACE_SCOPE = r"(?:the\s+|my\s+|this\s+|our\s+)?(?:whole\s+|entire\s+|current\s+|active\s+)?workspace(?:\s+folder)?"
_SCOPE_TAIL = re.compile(rf"\s+(?:in|from|across|throughout|inside|within)\s+(?:(?P<workspace>{_WORKSPACE_SCOPE}|here)|"
                         r"(?:the\s+|my\s+)?(?P<folder>\"[^\"]+\"|'[^']+'|[\w.&+-]+(?:\s+[\w.&+-]+){0,2}?)"
                         r"(?:\s+folder)?)\s*$|\s+everywhere\s*$", re.I)


_EMPTY_OUT = re.compile(
    r"^(?:(?:bring|move|take|get|pull)\s+(?:out\s+)?(?:all\s+|every\s*)?(?:of\s+)?(?:the\s+)?"
    r"(?:files|items|things|everything|contents|stuff)\s+(?:out\s+of|from)|empty(?:\s+out)?)\s+"
    r"(?:the\s+|my\s+)?(?P<folder>\"[^\"]+\"|'[^']+'|[\w.&+-]+(?:\s+[\w.&+-]+){0,2}?)(?:\s+folder)?"
    r"(?:\s+(?:in)?to\s+(?P<dest>.+?))?"
    r"(?:\s*,?\s+(?:and|then)\s+(?:then\s+)?(?:delete|remove|recycle|trash|get\s+rid\s+of)\s+"
    r"(?P<gone>it|that|this|the\s+folder|that\s+folder|(?:the\s+)?[\w.&+-]+(?:\s+folder)?))?$", re.I)
_PARENT_WORDS = re.compile(r"^(?:the\s+)?(?:main|parent|outer|top|root|workspace|upper)(?:\s+(?:folder|level|workspace))?$"
                           r"|^(?:here|its\s+parent|the\s+workspace|my\s+workspace)$", re.I)


def is_empty_out(text: str) -> bool:
    """`text` reads as "bring all files out of X (and delete X)" or "empty X into Y / and remove it"."""
    match = _EMPTY_OUT.match(task_body(text))
    return match is not None and bool(match.group("gone") or match.group("dest")
                                      or not match.group(0).lower().startswith("empty"))


def _folders(name: str, places: Places) -> list[str]:
    """The workspace's folders called `name`, or the one written with its full path."""
    found = places.folders_named(name)
    if not found and os.path.isabs(name) and os.path.isdir(name) and any(
            os.path.normcase(os.path.normpath(name) + os.sep).startswith(os.path.normcase(os.path.normpath(root) + os.sep)) for root in places.roots):
        return [os.path.normpath(name)]
    return found


def _empty_out(body: str, places: Places) -> ScopedTask | TaskParseError | None:
    """Every file in a folder moved out of it (to its parent unless a place is named), and the folder removed
    afterwards when asked: one preview, one yes (D-135). The folder is only removed if it is then empty."""
    match = _EMPTY_OUT.match(body)
    if match is None or not is_empty_out(body):
        return None
    name = _unquote(match.group("folder"))
    gone = match.group("gone")
    if gone and not re.match(r"^(?:it|that|this|the\s+folder|that\s+folder)$", gone, re.I):
        if re.sub(r"^the\s+|\s+folder$", "", gone, flags=re.I).casefold() != name.casefold():
            return None  # "... and delete notes": another folder, not this form
    found = _folders(name, places)
    if not found:
        return TaskParseError(f"There's no folder called \"{name}\" in your workspace. /folders tree lists them.")
    if len(found) > 1:
        return TaskParseError(f"There are {len(found)} folders called \"{name}\": {', '.join(found)}. Which one?", name, tuple(found))
    folder = found[0]
    if any(os.path.normcase(folder) == os.path.normcase(root) for root in places.roots):
        return TaskParseError("That is your workspace folder itself; Syami doesn't move everything out of it.")
    destination = os.path.dirname(folder)
    if match.group("dest") and not _PARENT_WORDS.match(match.group("dest").strip()):
        named = _place(match.group("dest"), places) or resolve_known(match.group("dest"))
        if named is None:
            return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('dest'))}\". Use a full path.")
        if isinstance(named, TaskParseError):
            return named
        destination = named
    return ScopedTask(TaskType.MOVE, f'in:"{os.path.basename(folder)}"', f"everything in {name}", destination,
                      folder, True, then_remove=bool(gone))


_BEFORE_LIMIT = re.compile(r"(?:\s*,)?(?:\s+(?:and|but))?(?:\s+(?:that|which))?(?:\s+(?:are|is|were|was|have|has|been))*(?:\s+with\s+(?:a\s+)?size(?:\s+of)?)?"
                           r"(?:\s+(?:last\s+)?(?:modified|created|edited|changed|updated|saved|made|added|downloaded))?(?:\s+(?:from|in|during|within))?\s*$", re.I)


def _limits(items: str, places: Places) -> tuple[str, str]:
    """(the files without their dates and sizes, those dates and sizes): "java files in A" and "modified last month above 50 kb".
    A search reads both; here "last" and "above" would point at the results on screen, and "from last month" name a folder.
    Nothing is taken out when it isn't sure what a limit says: beside a "not" or an "or"."""
    from syami.application.search.planning import QueryPlanner
    from syami.domain.query_plan import DATE_FIELDS, Field

    plan = QueryPlanner().plan(items)
    spans = sorted((c.evidence.span.start, c.evidence.span.end) for c in plan.constraints
                   if c.value is not None and (c.field is Field.SIZE or c.field in DATE_FIELDS))
    if not spans or len(plan.normalised) != len(items) or re.search(r"\b(?:not|or|never|without)\b|n[o'’]t\b", items, re.I):
        return items, ""
    rest, taken, end = "", [], 0
    for start, stop in spans:
        before = items[end:start]
        words = _BEFORE_LIMIT.search(before).group(0)  # type: ignore[union-attr]
        limit = re.sub(r"^(?:in|from|during)\s+(?=\d{4}$)", "", items[start:stop].strip(), flags=re.I)
        if places.folders_named(limit):
            return items, ""  # "photos in 2024", and there is a folder called that
        rest += before[:len(before) - len(words)]
        date = re.search(r"\b(?:modified|created|edited|changed|updated|saved|made|added|downloaded)\b.*$", words, re.I)
        taken.append(f"{date.group(0).strip()} {items[start:stop].strip()}" if date else
                     re.sub(r".*\b(?=(?:from|in|during|within)\s*$)|.+", "", words).strip() + " " + items[start:stop].strip())
        end = stop
    return " ".join((rest + items[end:]).split()), " ".join(" ".join(taken).split())


def without_limits(items: str) -> str:
    """"Screenshots older than a year": "screenshots"."""
    return _limits(items, Places())[0]


def parse_scoped(text: str, places: Places | None) -> ScopedTask | TaskParseError | None:
    """`_parse_scoped`, with "... except X" taken out first and kept beside the task."""
    from syami.application.tasks.everyday import without_exception

    plain, but = without_exception(text)
    scoped = _parse_scoped(plain, places, bool(but))
    return replace(scoped, but=but) if but and isinstance(scoped, ScopedTask) else scoped


def _parse_scoped(text: str, places: Places | None, excepting: bool = False) -> ScopedTask | TaskParseError | None:
    """A task on every file matching file details in the workspace or one of its folders, or None. Only with
    "all"/"every" or a stated place ("in Inbox", "in the workspace", "everywhere") and no word that points at shown
    results ("these", "them", "R3", "the first two"): those keep acting on the results, as before."""
    if places is None or move_copy_conflict(text) is not None:
        return None
    if (steps := two_steps(text)) is not None:
        return steps
    body = task_body(text)
    body = re.sub(r"\s+\b(?:that|which)\s+(?:are|were|is)\s+(?=(?:in|inside|under|from|within|modified|created|edited|changed)\b)",
                  " ", body, flags=re.I)
    emptied = _empty_out(body, places)
    if emptied is not None:
        return emptied
    match = re.match(r"^(\w+)\s+(.+)$", body, re.S)
    if match is None or match.group(1).lower() not in _SCOPED_VERBS:
        return None
    task_type, rest = _SCOPED_VERBS[match.group(1).lower()], match.group(2).strip()
    destination = None
    if task_type is TaskType.RECYCLE:
        rest = _RECYCLE_TAIL.sub("", rest)
        items = rest
    else:
        split = re.match(r"^(?P<items>.*\S)\s+(?:to|into|in(?=\s+(?:(?:a|an|the)\s+)?(?:(?:(?:brand[\s-]+)?new|fresh|separate)\s+folder\b|"
                         r"folder\s+(?:called|named)\b)))\s+(?P<dest>.+?)$", rest, re.I | re.S)
        if called := _DEST_CALLED.search(rest):
            items, destination = rest[:called.start()], called.group("dest")
        elif split is not None:
            items, destination = split.group("items"), split.group("dest")
        elif match.group(1).lower() in ("put", "place") and (put := re.match(r"^(?P<items>.*\S)\s+(?:in|inside|under)\s+(?P<dest>\S.*)$", rest, re.I | re.S)):
            items, destination = put.group("items"), put.group("dest")  # "put all PDFs in Archive"
        else:
            return None
    said = items.strip()
    items, limits = _limits(items, places)
    scope = _SCOPE_TAIL.search(items)
    if scope is not None and scope.group("folder") and re.fullmatch(r"(?:19|20)\d\d", scope.group("folder")) \
            and re.search(r"\b(?:modified|created|edited|changed|updated|saved|made|added)$", items[:scope.start()], re.I):
        scope = None  # "all PDFs modified in 2024": a date, not a folder called 2024 (D-136)
    words = items[:scope.start()] if scope else items
    everything = re.match(r"^(?:all|every|each)\b(?:\s+(?:of\s+)?(?:the|my|our))?\s*", words, re.I)
    whole_kind = (names_a_kind(words)  # "java files": every one of them, unless
                  and not isinstance(_named(words, places), tuple))  # something is really called that
    # with no list shown, "everything" can only be the workspace; deleting it all is never read out of one word
    whole = not places.shown and re.match(r"^(?:all|every)" if excepting else r"^(?:everything|(?:all\s+(?:of\s+)?)?my\s+(?:files|stuff|things|documents))$", words, re.I) is not None \
        and (excepting or task_type is not TaskType.RECYCLE)
    described = not (everything or scope or whole_kind or whole) and describes_several(words) and _named(words, places) is None
    ordered = _ORDERED.match(words) is not None and not places.shown
    if limits and not places.shown and re.fullmatch(r"(?:the\s+|my\s+)?(?:files|documents|items|things)", words, re.I):
        everything = re.match("", words)  # "files older than a year": the limit says which
    if not (everything is not None or scope or whole_kind or whole or described or ordered) or not ordered and _RESULT_WORDS.search(re.sub(r"\b(?:19|20)\d\d\b", "", words)):  # a year is no pick
        return None
    if scope is not None and not everything and isinstance(_named(items, places), tuple):
        return None  # "plan.txt in Archive": one file by its name, not a set
    criteria = words[everything.end():].strip() if everything else words.strip()
    criteria = re.sub(r"^(?:the|my|our)\s+", "", criteria, flags=re.I)
    if re.fullmatch(r"(?:everything|anything|(?:the\s+)?(?:files|items|documents|stuff|things))?", criteria, re.I):
        criteria = "files" if limits else ""  # "everything in Inbox": the folder alone says which files
    if _QUOTED.search(criteria) or _ABSOLUTE.match(criteria):
        return None
    if (kind := re.match(r"^(?P<kind>[\w.+#]+)[\s-]+related\s+files?$", criteria, re.I)) and names_a_kind(kind.group("kind")):
        from syami.application.search.planning.vocabulary import SUBJECT_TOO

        if kind.group("kind").lower() not in SUBJECT_TOO:  # "java related" is a subject: guides and notes, too
            criteria = f"{kind.group('kind')} files"  # "PDF-related files"
    if not criteria and not whole and not (scope is not None and scope.group("folder")):
        return None  # "move all to temp", "delete all files": the results shown, under the usual reference rules
    folder = places.roots[0] if whole and not criteria and scope is None and len(places.roots) == 1 else None
    if scope is not None and scope.group("folder"):
        name = _unquote(scope.group("folder"))
        found = _folders(name, places)
        if not found:
            if resolve_known(name) is not None:
                return TaskParseError(f"{name} is not in your workspace, so its files are not indexed. Add it with "
                                      "/folders add first, or pick files from a search.")
            return TaskParseError(f"There's no folder called \"{name}\" in your workspace. /folders tree lists them.")
        if len(found) > 1:
            return TaskParseError(f"There are {len(found)} folders called \"{name}\": {', '.join(found)}. Which one? "
                                  "Pick the files from /list, or rename one of the folders.", name, tuple(found))
        folder = found[0]
        criteria = f"{criteria} in:\"{os.path.basename(folder)}\"".strip()
    criteria = f"{criteria} {limits}".strip()
    if destination is not None:
        placed = _place(destination, places)
        if isinstance(placed, TaskParseError):
            return placed
        resolved = placed if placed is not None else resolve_known(destination)
        if resolved is None:
            return TaskParseError(f"I couldn't find the folder \"{_unquote(destination)}\". Use a full path, "
                                  "e.g. D:\\Archive.")
        destination = resolved
    return ScopedTask(task_type, criteria, said, destination, folder, scope is not None,
                      one=not (everything is not None or whole_kind or ordered) and _says_one(words.lower().split()), described=described)


def _parse_create(rest: str, plural: bool, places: Places | None = None) -> ParsedTask | TaskParseError:
    if not rest:
        return TaskParseError(f"Name the folder. Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    rest = _name_first(rest)
    if places is not None and not plural and not re.search(r"\s(?:in|inside|under|at)\s", rest, re.I) and (steps := re.fullmatch(r"[^\\/:]+(?:[\\/][^\\/:]+)+", _unquote(rest))):
        parts = [part.strip() for part in re.split(r"[\\/]", steps.group(0))]  # "create folder Projects\\Notes"
        found = places.folders_named(parts[0]) if usable_name(parts[0]) else []
        if all(map(usable_name, parts)) and parts[0].lower() not in KNOWN and (found or "/" not in rest):  # not "AC/DC"
            base = found[0] if len(found) == 1 else _place("here", places)
            if isinstance(base, TaskParseError):
                return base
            return ParsedTask(TaskType.CREATE_FOLDER, new_paths=(os.path.join(base, *parts[1 if len(found) == 1 else 0:]),))
    if places is not None:
        # "create folder Temporary here", "create a temporary folder in my workspace" (D-129); a bare name,
        # "create a folder called Moved", goes in the workspace too when it has one folder (D-134)
        tail = _HERE_TAIL.search(rest)
        bare = (tail is None and places.roots and not _ABSOLUTE.match(_unquote(rest))
                and not re.search(r"\s(?:in|inside|under|at)\s", rest, re.I))
        if tail is not None or bare:
            name = re.sub(r"\s+(?:folder|directory)$", "", rest[:tail.start()] if tail else rest, flags=re.I)
            name = re.sub(r"^(?:called|named)\s+", "", name, flags=re.I).strip()
            names = [_unquote(n) for n in (re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", name) if plural else [name])]
            if (bad := next((n for n in names if not usable_name(n)), None)) is not None:
                return TaskParseError(f'"{bad}" isn\'t a folder name Syami can use. Use letters, numbers and spaces.')
            base = _place("here", places)
            return base if isinstance(base, TaskParseError) else ParsedTask(
                TaskType.CREATE_FOLDER, new_paths=tuple(os.path.join(str(base), n) for n in names))
    quoted = [a or b for a, b in _QUOTED.findall(rest)]
    if quoted and not _QUOTED.sub(" ", rest).strip() and all(_ABSOLUTE.match(q) for q in quoted):
        return ParsedTask(TaskType.CREATE_FOLDER, new_paths=tuple(os.path.normpath(os.path.expanduser(q)) for q in quoted))
    if _ABSOLUTE.match(rest) and not re.search(r"\s(?:in|inside|under)\s", rest, re.I):
        return ParsedTask(TaskType.CREATE_FOLDER, new_paths=(os.path.normpath(os.path.expanduser(_unquote(rest))),))
    match = re.match(r"^(?P<names>.+?)\s+(?:in|inside|under|at)\s+(?P<parent>.+)$", rest, re.I)
    if match is None:
        return TaskParseError("Where should the folder go? Give its full path (create folder D:\\Projects\\Thesis) or "
                              "a parent folder (create folder Thesis in D:\\Projects).")
    placed = _place(match.group("parent"), places)
    if isinstance(placed, TaskParseError):
        return placed
    parent = placed if placed is not None else resolve_known(match.group("parent"))
    if parent is None:
        return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('parent'))}\". Use a full path.")
    names = [n.strip() for n in re.split(r",|\band\b", _unquote(match.group("names"))) if n.strip()]
    names = [_unquote(re.sub(r"^(?:called|named)\s+", "", n, flags=re.I)) for n in names]
    if places is not None and any(not usable_name(n) for n in names):
        return TaskParseError("A folder name can't contain \\, /, : or other special characters, or be \"..\".")
    if not names:
        return TaskParseError(f"Name the folder. Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    return ParsedTask(TaskType.CREATE_FOLDER, new_paths=tuple(os.path.join(parent, n) for n in names))


SLASH_TASKS = {"mkdir": "create folder", "copy": "copy", "move": "move", "rename": "rename", "recycle": "recycle",
               "delete": "recycle", "undo": "undo", "finish": "finish", "sort": "sort", "gather": "gather"}


def from_slash(command: str, args: tuple[str, ...], raw: str, places: Places | None = None) -> ParsedTask | TaskParseError | None:
    """`/move ...` and friends: the same parser, on the words after the command (quotes preserved)."""
    verb = SLASH_TASKS.get(command)
    if verb is None:
        return None
    rest = raw.strip()[1:].split(None, 1)
    tail = rest[1] if len(rest) > 1 else ""
    if command == "mkdir":
        return parse_task(f"create folder {tail}", places) if tail else TaskParseError(f"Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    return parse_task(f"{verb} {tail}".strip(), places)


_SORT = re.compile(r"^(?:sort|organi[sz]e|arrange|group)\s+(?:out\s+)?(?P<items>.+?),?"
                   r"\s+(?:(?:grouping|grouped|sorting|sorted|arranging|arranged)(?:\s+(?:them|it))?\s+)?by\s+(?:file\s+)?"
                   r"(?P<key>type|kind|extension|ext|year|month|date|size)s?"
                   r"(?:\s+(?:into|in|under|inside)\s+(?P<dest>.+))?$", re.I)
_SORT_KEYS = {"type": "type", "kind": "type", "extension": "extension", "ext": "extension", "year": "year",
              "date": "year", "month": "month", "size": "size"}
_TEXT = r"(?:\"[^\"]*\"|'[^']*'|\S+)"
_AFFIX = re.compile(rf"^add\s+(?:a\s+|the\s+)?(?P<kind>prefix|suffix)\s+(?P<text>{_TEXT})\s+to\s+(?P<items>.+)$", re.I)
_AFFIX_WITH = re.compile(rf"^(?P<kind>prefix|suffix)\s+(?P<items>.+?)\s+with\s+(?P<text>{_TEXT})$", re.I)
_REPLACE = re.compile(rf"^replace\s+(?P<old>{_TEXT})\s+with\s+(?P<new>{_TEXT})\s+in\s+(?P<items>.+)$", re.I)
_NUMBER = re.compile(rf"^number\s+(?P<items>.+?)(?:\s+as\s+(?P<text>{_TEXT}|.+))?$", re.I)
_DATE = re.compile(r"^(?:add\s+(?:the\s+)?(?:modified\s+)?dates?\s+to|date[- ]?stamp)\s+(?P<items>.+)$", re.I)


_RENAME_WITH = re.compile(rf"^rename\s+(?P<items>.+?)\s+(?:with|by\s+adding|using)\s+(?:an?\s+|the\s+)?(?P<kind>prefix|suffix)\s+(?P<text>{_TEXT})$", re.I)


_ADD_AT = re.compile(rf"^(?:add|put)\s+(?P<text>{_TEXT})\s+(?:(?P<front>before|in\s+front\s+of|(?:at|to)\s+the\s+(?:start|beginning|front)\s+of)|"
                     rf"after|(?:at|to)\s+the\s+end\s+of)\s+(?:the\s+names?\s+of\s+)?(?P<items>.+)$", re.I)


def renames_a_set(text: str) -> tuple[str, str, str] | None:
    """"add prefix old- to all java files": (the files' words, what stands before them, what stands after), when they are said
    by kind or with "all". None for files pointed at ("these", "3-5") or named."""
    body = task_body(text)
    for pattern in (_AFFIX, _AFFIX_WITH, _REPLACE, _DATE, _RENAME_WITH, _ADD_AT, _NUMBER):
        if (match := pattern.match(body)) is None:
            continue
        items = match.group("items").strip()
        every = re.match(r"^(?:all|every|each)\s+(?:of\s+)?(?:(?:the|my|our)\s+)?", items, re.I)
        what = re.sub(r"(?<=\S)\s+file$", " files", items[every.end():], flags=re.I) if every else items  # "every java file"
        if _RESULT_WORDS.search(what) or re.fullmatch(r"(?:files?|items?|documents?)?", what, re.I) or not (every and pattern is not _ADD_AT) and not names_a_kind(what):
            return None
        if pattern is _RENAME_WITH:
            return what, f"add {match.group('kind')} {match.group('text')} to ", ""
        if pattern is _ADD_AT:  # "add old- before all java files"
            return what, f"add {'prefix' if match.group('front') else 'suffix'} {match.group('text')} to ", ""
        return what, body[:match.start("items")], body[match.end("items"):]
    return None


def is_sort_form(text: str) -> bool:
    """`text` has the sort form "<verb> <items> by <key>" (the items may still fail to resolve)."""
    return _SORT.match(task_body(text)) is not None


def _whole(text: str) -> str:
    """In the organise forms a bare handle ("sort R2 by month") means the whole set; resolution still refuses
    "all" of a ranked search."""
    match = re.fullmatch(r"\s*(?:the\s+)?(r\d+)\s*", text, re.I)
    return f"all of {match.group(1)}" if match else text


def _sort_items(text: str, places: Places | None = None) -> tuple[SelectionPhrase | None, tuple[str, ...]] | TaskParseError:
    """A folder (full path, known folder or one named in the workspace) or result references."""
    from syami.application.tasks.everyday import ALL_FOLDERS

    if text.strip().lower() == ALL_FOLDERS and places is not None and places.roots:
        return None, places.roots  # each is sorted within itself
    text = re.sub(r"^(?:all\s+)?(?:the\s+)?(?:files|items|contents|everything)\s+(?:in|inside|of|from|within)\s+(?=\S)",
                  "", text, flags=re.I)  # "the files in temp" sorts the folder temp
    folder = resolve_known(text)
    if folder is not None:
        return None, (folder,)
    return _items(_whole(text), places)


def _parse_organise(body: str, places: Places | None = None) -> ParsedTask | TaskParseError | None:
    if match := _SORT.match(body):
        items = _sort_items(match.group("items"), places)
        if isinstance(items, TaskParseError):
            return replace(items, message=f"{items.message} Form: {USAGE[TaskType.SORT]}.")
        destination = None
        if match.group("dest"):
            destination = resolve_known(match.group("dest"))
            if destination is None:
                return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('dest'))}\". Use a full path.")
        return ParsedTask(TaskType.SORT, items[0], items[1], destination, sort_by=_SORT_KEYS[match.group("key").lower()])
    if re.match(r"^(?:sort|organi[sz]e|arrange)\b", body, re.I) and not re.search(r"\bby\b", body, re.I):
        return TaskParseError(f"Sort by what? Form: {USAGE[TaskType.SORT]}.")
    rule, items_text = None, None
    if match := (_AFFIX.match(body) or _AFFIX_WITH.match(body)):
        rule, items_text = RenameRule(match.group("kind").lower(), _unquote(match.group("text"))), match.group("items")
    elif match := _REPLACE.match(body):
        rule = RenameRule("replace", _unquote(match.group("old")), _unquote(match.group("new")))
        items_text = match.group("items")
    elif match := _DATE.match(body):
        rule, items_text = RenameRule("date"), match.group("items")
    elif (match := _NUMBER.match(body)) and parse_selection(_whole(match.group("items"))) is not None:
        rule, items_text = RenameRule("number", _unquote(match.group("text") or "")), match.group("items")
    if rule is None:
        return None
    if rule.kind in ("prefix", "suffix", "replace") and not rule.text:
        return TaskParseError(f"Say the text. Form: {USAGE[TaskType.BATCH_RENAME]}.")
    items = _items(_whole(items_text or ""), places)
    if isinstance(items, TaskParseError):
        return replace(items, message=f"{items.message} Form: {USAGE[TaskType.BATCH_RENAME]}.")
    return ParsedTask(TaskType.BATCH_RENAME, items[0], items[1], rename_rule=rule)


# --- instructions about files already pointed at ----------------------------------------------------------------------

_POINTING = frozenset("over across it them this that these those the my all both each every of attached selected picked chosen "
                      "everything".split())
_FILE_WORDS = frozenset("file files document documents doc docs item items one ones attachment attachments".split())
_ONE_FILE = frozenset("file document doc item one attachment".split())
_HOW_MANY = re.compile(r"\b(?:these|those|all)\s+(?P<a>\d+|two|three|four|five|six|seven|eight|nine|ten)\b"
                       r"|\b(?P<b>\d+|two|three|four|five|six|seven|eight|nine|ten)\s+(?:attached\s+|selected\s+)?"
                       r"(?:files|documents|docs|items|attachments)\b", re.I)
_PLACE_WORD = re.compile(r"(?:^|\s)(?P<prep>to|into|in|inside|under)\s+(?=\S)", re.I)
_NAME_WORD = re.compile(r"(?:^|\s)(?:to|as)\s+(?=\S)", re.I)
_RENAME_HOW = re.compile(r"^(?:by|with|using|consistently|properly|nicely|neatly|uniformly|in\s+(?:a|one)\s)", re.I)
_LIKE_A_NAME = re.compile(r"""^(?:"[^"]+"|'[^']+'|(?=\S*[A-Z0-9_.-])[^\W_][\w.()&+-]*)$""")


class OtherCount(Exception):
    """The instruction names a number of files ("these 2 files") other than the number pointed at."""


def _picked(phrase: str, names: tuple[str, ...], by_name: bool = True) -> tuple[int, ...] | None:
    """The positions in `names` that the words for the files mean ("it", "both files", "the attached pdf", nothing at
    all), or None when they name something else."""
    phrase = phrase.strip()
    everything = tuple(range(1, len(names) + 1))
    if len(names) > 1 and re.match(r"(?:any\s+|just\s+|only\s+)?one\s+(?:of|file|document|item)\b", phrase, re.I):
        raise OtherCount(1)
    exact = tuple(n for n, name in enumerate(names, 1) if name.casefold() == _unquote(phrase).casefold())
    if len(exact) == 1 and by_name:
        return exact
    if count := _HOW_MANY.search(phrase):
        word = (count.group("a") or count.group("b")).lower()
        said = int(word) if word.isdigit() else "two three four five six seven eight nine ten".split().index(word) + 2
        phrase = phrase.replace(count.group("a") or count.group("b"), " ")
    words = phrase.lower().replace(",", " ").split()
    left = [w for w in words if w not in _POINTING and w not in _FILE_WORDS]
    several = count is not None or not {"these", "those", "them", "both", "all", "each", "every"}.isdisjoint(words)
    if not left and len(names) > 1 and not several and not _ONE_FILE.isdisjoint(words):
        raise OtherCount(1)  # "the file", "this document": which of them is the user's to say
    found: tuple[int, ...] | None = everything if not left else None
    if len(left) == 1 and words[0] not in ("all", "every", "each"):  # "all pdfs" may be every PDF there is
        from syami.application.search.planning.vocabulary import type_family

        family = type_family(left[0]) or frozenset()
        found = tuple(n for n, name in enumerate(names, 1) if os.path.splitext(name)[1].lower() in family) or None
        if found is not None and len(found) > 1 and not several and _says_one(words):
            raise OtherCount(1)  # "the java file" when two of them are: which one is the user's to say
    if found is None and by_name and words and words[0] in ("the", "this", "that", "my", "attached", "selected"):
        named = tuple(n for n, name in enumerate(names, 1)
                      if set(left) <= set(re.findall(r"[^\W_]+", name.casefold())))  # "the budget report"
        found = named if len(named) == 1 else None
    if found is not None and count and said != len(found):
        raise OtherCount(said)
    return found


def about_files(text: str, handle: str, names: tuple[str, ...]) -> str:
    """`text` with the files the user pointed at (attached, or selected in a list) written in as its object, wherever it
    leaves the object out or only points at it: "rename to Report", "move the attached pdf to Archive", "add prefix old_".
    `handle` lists those files, called `names`, in order. Words that name other files stay as they are: they win. Only
    the words change; the parser, the preview and the yes are the same as for a typed reference."""
    body = task_body(re.sub(r"[`\u201c]([^`\u201c\u201d\"]+)[`\u201d]", r'"\1"', text))

    def files(phrase: str, by_name: bool = True) -> str | None:
        picked = _picked(phrase, names, by_name)
        if picked is None:
            return None
        if len(picked) == len(names) > 1:
            return "these"
        return f"{handle}.{picked[0]}" if len(picked) == 1 else f"{', '.join(map(str, picked))} from {handle}"

    def renamed(phrase: str) -> str | None:
        """"it Report", "the pdf \"New name\"": the longest words that only point at files, then the new name. Not
        "the files that mention raft", which describes files."""
        if re.search(r"\s(?:that|which|about|where|containing|mentioning)\s", _QUOTED.sub("", phrase), re.I):
            return None
        for cut in reversed([m.start() for m in re.finditer(r"\s+(?=\S)", phrase)]):
            name = phrase[cut:].strip()
            if not _RENAME_HOW.match(name) and (these := files(phrase[:cut], by_name=False)) is not None:
                return f"rename {these} to {name}"
        return None

    def filled(form: str, phrase: str | None) -> str:
        these = files(phrase or "")
        return text if these is None else form.format(these)

    if match := re.match(r"^(?:change|set|update)\s+(?:(?:its|their)\s+|(?P<of>\S.*?)(?:'s)?\s+)??(?:(?:file|new)\s*)?name\s+(?:to|as)\s+"
                         r"(?P<name>\S.*)$", body, re.I):
        return filled(f"rename {{}} to {match.group('name')}", match.group("of"))
    if match := re.match(r"^(?:open|show|reveal)(?P<items>(?:\s+.+?)?)(?P<where>\s+in\s+(?:the\s+)?(?:file\s+)?explorer)?$",
                         body, re.I):
        shown = match.group("where")
        return filled(f"open {{}}{shown or ''}", match.group("items")) if shown or re.match("open", body, re.I) else text
    if match := re.match(r"^(?:name|call)\s+(?P<rest>\S.*)$", body, re.I):
        return renamed(re.sub(r"\s+as\s+", " ", match.group("rest"), count=1, flags=re.I)) or text
    if match := re.match(rf"^add\s+(?:an?\s+|the\s+)?(?P<what>(?:prefix|suffix)(?:\s+(?!to\b){_TEXT})?|(?:modified\s+)?dates?)"
                         r"(?:\s+to\s+(?P<items>.+))?$", body, re.I):
        what = match.group("what")
        without = what.lower() in ("prefix", "suffix")  # its text is asked for
        return filled(f"rename {{}} by {what}" if without else f"add {what} to {{}}", match.group("items"))
    if match := re.match(rf"^(?P<what>prefix|suffix)(?:\s+(?P<items>.+?))??\s+with\s+(?P<text>{_TEXT})$", body, re.I):
        return filled(f"{match.group('what')} {{}} with {match.group('text')}", match.group("items"))
    if match := re.match(rf"^(?P<what>replace\s+{_TEXT}\s+with\s+{_TEXT})(?:\s+in\s+(?P<items>.+))?$", body, re.I):
        return filled(f"{match.group('what')} in {{}}", match.group("items"))
    if match := re.match(r"^number(?:\s+(?P<items>.+?))??(?P<name>\s+as\s+.+)?$", body, re.I):
        return filled(f"number {{}}{match.group('name') or ''}", match.group("items"))
    if match := re.match(r"^(?P<verb>sort|organi[sz]e|arrange|group)(?:\s+(?P<items>.+?))??(?P<how>\s+by\s+.+)?$", body, re.I):
        return filled(f"{match.group('verb')} {{}}{match.group('how') or ''}", match.group("items"))
    match = re.match(r"^(?P<verb>\w+)(?:\s+(?P<rest>.*))?$", body, re.S)
    kind = _VERBS.get(match.group("verb").lower()) if match is not None else None
    if match is None or kind is None:
        return text
    verb, rest = match.group("verb"), (match.group("rest") or "").strip()
    if kind is TaskType.RECYCLE:
        return filled(f"{verb} {{}}", _RECYCLE_TAIL.sub("", " " + rest))
    if kind is TaskType.RENAME:
        if at := _NAME_WORD.search(rest):
            return filled(f"rename {{}} to {rest[at.end():]}", rest[:at.start()])
        if _RENAME_HOW.match(rest):
            return filled(f"rename {{}} {rest}", "")
        if (these := files(rest)) is not None:
            return f"rename {these}"
        return renamed(rest) or (f"rename {handle}.1 to {rest}" if len(names) == 1 and _LIKE_A_NAME.match(rest) else text)
    at = _PLACE_WORD.search(rest)
    if at is None:
        return filled(f"{verb} {{}}", rest)
    if at.group("prep").lower() not in ("to", "into") and re.search(r"\s(?:to|into)\s", _QUOTED.sub("", rest[at.end():])):
        return text  # "the pdf in Inbox to Archive": it says where its files are
    return filled(f"{verb} {{}} {rest[at.start():].strip()}", rest[:at.start()])
