"""Follow-up questions for an incomplete task (M1 of the assistant plan, 2026-12-07). Deterministic; no model.

When the user's words name a task and its files but leave out one thing that changes what would happen, Syami
asks for exactly that thing instead of explaining the command form:
- a sort without its key ("organise my Downloads folder") -> how to sort (type, year, month, extension, size);
- a rename of several items without a rule ("rename these consistently") -> which convention, then its text;
- a rename of one item without the new name ("rename 3") -> the new name;
- a move, copy or gather without a destination ("move 1-3", "move these into a separate folder") -> where to.

Each question keeps the user's own words with a gap. The answer fills the gap, and the completed command is read
by the same parser (application/tasks/syntax.py) as a typed one: the preview, the explicit yes, the journal and
undo are unchanged. Nothing is ever guessed: no default key, rule, name or destination is filled in.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import os
import re

from syami.application.session.references import parse_selection
from syami.application.tasks import syntax

SORT_KEYS = (
    ("type", "by file type (Documents, Images, Audio, ...)", ("type", "types", "kind", "kinds", "file type",
                                                             "file types", "category", "kism", "prakar")),
    ("year", "by year (modified)", ("year", "years", "date", "dates", "year modified", "saal", "saalon", "sal")),
    ("month", "by month (modified)", ("month", "months", "mahina", "mahine", "mahino")),
    ("extension", "by extension (.pdf, .jpg, ...)", ("extension", "extensions", "ext", "file extension")),
    ("size", "by size", ("size", "sizes", "big", "bigger", "large", "small")),
)
RENAME_RULES = (
    ("number", "number them (Trip 01, Trip 02, ...)", ("number", "numbers", "numbering", "number them", "numbered")),
    ("date", "add the modified date to each name", ("date", "dates", "add date", "add the date", "dated")),
    ("prefix", "add the same text at the start", ("prefix", "add prefix", "add a prefix", "start", "beginning",
                                                  "front", "aage")),
    ("suffix", "add the same text at the end", ("suffix", "add suffix", "add a suffix", "end", "peeche")),
    ("replace", "replace some text in the names", ("replace", "replace text", "replacing", "swap out")),
)
OP_CHOICE = (
    ("copy", "copy (keep the originals)", ("copy", "duplicate", "keep", "keep originals", "keep the originals", "1")),
    ("move", "move (remove from original location)", ("move", "relocate", "remove", "delete originals", "2")),
)
# The rename form for each rule, and the text it still needs (slot name, question).
_RENAME_FORMS = {
    "number": ("number {items} as {text}", (("text", "Number them as what? (e.g. Trip gives Trip 01, Trip 02, ...)"),)),
    "date": ("add date to {items}", ()),
    "prefix": ("add prefix {text} to {items}", (("text", "What text should go at the start of each name?"),)),
    "suffix": ("add suffix {text} to {items}", (("text", "What text should go at the end of each name?"),)),
    "replace": ("replace {old} with {new} in {items}", (("old", "Which text should be replaced?"),
                                                         ("new", "And what should replace it?"))),
}
_MANNER = re.compile(r"\s+(?:consistently|properly|nicely|neatly|uniformly|in\s+(?:a|one)\s+(?:consistent|standard|"
                     r"uniform|proper)\s+(?:way|format|style)|(?:using|with|to\s+follow|following)\s+(?:a\s+|the\s+|one\s+)?"
                     r"(?:consistent\s+|proper\s+|standard\s+|uniform\s+|common\s+)?(?:naming\s+)?"
                     r"(?:convention|scheme|pattern|format|style))\s*$", re.I)
_VAGUE_PLACE = re.compile(r"\s+(?:to|into|in)\s+(?:a|an|another|some|its\s+own|their\s+own|one)\s+(?:separate\s+|new\s+|"
                          r"different\s+|single\s+)?folder\s*$", re.I)
_SORT_NO_KEY = re.compile(r"^(?:sort|organi[sz]e)\s+(?P<items>.+)$", re.I)
# A rename whose rule is known but whose text is not ("rename R2 by numbering", "add a prefix to R2"): only the
# text is asked. The interpreter produces these forms when the model names a rule without its text (M3).
_RENAME_BY = re.compile(r"^rename\s+(?P<items>.+?)\s+(?:by|with|using)\s+(?:a\s+|an\s+|the\s+)?(?P<rule>numbering|"
                        r"numbers?|dates?|prefix(?:es)?|suffix(?:es)?|replac(?:e|ing))$", re.I)
_ADD_AFFIX = re.compile(r"^add\s+(?:a\s+|the\s+)?(?P<rule>prefix|suffix)\s+to\s+(?P<items>.+)$", re.I)
_RULE_WORDS = {"numbering": "number", "number": "number", "numbers": "number", "date": "date", "dates": "date",
               "prefix": "prefix", "prefixes": "prefix", "suffix": "suffix", "suffixes": "suffix", "replace": "replace",
               "replacing": "replace"}
_RENAME = re.compile(r"^rename\s+(?P<items>.+)$", re.I)
_PLACE = re.compile(r"^(?P<verb>move|copy|gather|collect|put|place)\s+(?P<items>.+)$", re.I)
# "create a folder containing all Markdown files", "make a folder including all named MD_TEST" (D-135): a new
# folder with files in it is a move into a new folder; its name is asked when it is not given.
_FOLDER_WITH = re.compile(
    r"^(?:create|make|build|set\s+up)\s+(?:me\s+)?(?:an?\s+|the\s+)?(?:new\s+)?(?:folder|directory)"
    r"(?:\s+(?:called|named)\s+(?P<name>\"[^\"]+\"|'[^']+'|\S+))?"
    r"\s+(?:containing|with|including|holding|that\s+(?:has|contains|holds)|to\s+(?:hold|keep|store)|"
    r"for(?=\s+(?:all\s+of\s+)?(?:these|those|them)\b))\s+(?P<items>.+?)"
    r"(?:\s*,?\s+(?:and\s+)?(?:called|named|call\s+it|name\s+it)\s+(?P<name2>.+))?$", re.I)
# Words around a name given as an answer ("I want you to name the folder MD TEST", "call it All_PDFs").
_NAME_LEAD = re.compile(r"^(?:(?:i\s+(?:want|would\s+like|'d\s+like)\s+(?:you\s+)?to\s+|please\s+|let'?s\s+|just\s+)?"
                        r"(?:name|call)\s+(?:it|the\s+(?:new\s+)?folder|that|this|them)\s+(?:as\s+)?"
                        r"|(?:it\s+should\s+be\s+|make\s+it\s+|let\s+it\s+be\s+)?(?:called|named)\s+"
                        r"|(?:the\s+)?name\s+(?:is|should\s+be|will\s+be)\s+)", re.I)


@dataclass(frozen=True)
class Slot:
    name: str
    prompt: str
    options: tuple[tuple[str, str, tuple[str, ...]], ...] = ()  # (value, label, accepted words); empty = free text
    makes: bool = False  # the only answer is to make the missing folder: where the plan itself shows it, nothing is asked


@dataclass(frozen=True)
class TaskQuestion:
    """An incomplete task: the user's words, the command form with gaps, and the gaps still to fill (the first
    is the one being asked)."""
    text: str
    template: str
    slots: tuple[Slot, ...]
    values: tuple[tuple[str, str], ...] = ()
    problem: str | None = None  # why the last answer could not be used (shown with the question again)

    @property
    def slot(self) -> Slot:
        return self.slots[0]


_WHERE_TO = Slot("dest", "Which folder should they go to? A full path (D:\\Archive) or a known folder (Documents, Pictures\\Trips, ...).")


def _body(text: str) -> str:
    return syntax.task_body(text)


def _said(items: str) -> str:
    """How a question calls the files: a folder by its name, not its whole path."""
    path = syntax._unquote(items)
    return os.path.basename(path.rstrip("\\/")) or path if path != items.strip() and os.path.isabs(path) else items


def _items_ok(text: str, folders: bool = False, places: syntax.Places | None = None) -> bool:
    from syami.application.tasks.everyday import without_exception

    text = without_exception(f"sort {text}")[0].removeprefix("sort ") if folders else without_exception(text)[0]
    if folders:
        return not isinstance(syntax._sort_items(text, places), syntax.TaskParseError)
    return not isinstance(syntax._items(syntax._whole(text), places), syntax.TaskParseError)


def _single(items: str) -> bool:
    """One item: a single number or R2.4, or one path."""
    phrase = parse_selection(syntax._whole(items))
    if phrase is None:
        parsed = syntax._items(items)
        return not isinstance(parsed, syntax.TaskParseError) and len(parsed[1]) == 1
    return len(phrase.numbers) == 1 and not (phrase.all_items or phrase.first or phrase.last)


def clarify(text: str, places: syntax.Places | None = None) -> TaskQuestion | str | None:
    """The question to ask for an incomplete task in `text`, or None when nothing (or more than one thing) is
    missing, or the files themselves cannot be read: then the parser's explanation stands. A rule that needs no
    text ("rename R2 by date") gives its complete command instead."""
    if (rest := syntax.move_copy_conflict(text)) is not None:
        match = syntax._DEST.search(" " + rest)
        items = (" " + rest)[:match.start()].strip() if match is not None else rest
        return TaskQuestion(
            text,
            f"{{op}} {rest}",
            (Slot("op", "You asked to move, but also to keep the originals. Should I copy them (keep originals) or move them?", OP_CHOICE),),
            (("items", items),) if items else (),
        )
    if syntax.two_steps(text) is not None:
        return None  # which of the two is the user's to say, not a missing part
    body = _body(text)
    if re.fullmatch(r"(?:create|make|new|mkdir)(?:\s+(?:me|a|an|the|new|empty|separate))*\s+(?:folder|directory)", body, re.I):
        return TaskQuestion(text, "create folder {name}", (Slot("name", "What should the new folder be called?"),))
    if match := (_RENAME_BY.match(body) or _ADD_AFFIX.match(body)):
        items, rule = match.group("items").strip(), _RULE_WORDS[match.group("rule").lower()]
        if _items_ok(items, places=places):
            template, more = _RENAME_FORMS[rule]
            if not more:
                return template.format(items=items)
            return TaskQuestion(text, template, tuple(Slot(name, prompt) for name, prompt in more), (("items", items),))
    if (match := _SORT_NO_KEY.match(body)) and not re.search(r"\bby\b", body, re.I):
        items = re.sub(r"^out\s+", "", match.group("items"), flags=re.I)
        if _items_ok(items, folders=True, places=places):
            escaped = items.replace("{", "{{").replace("}", "}}")
            return TaskQuestion(text, f"sort {escaped} by {{key}}",
                                (Slot("key", f"How should I sort {_said(items)}?", SORT_KEYS),), (("items", items),))
    if (match := _RENAME.match(body)) and not syntax._RENAME_TO.search(match.group("items")):
        items = _MANNER.sub("", match.group("items")).strip()
        if items and _items_ok(items, places=places):
            if _single(items):
                return TaskQuestion(text, "rename {items} to {name}",
                                    (Slot("name", "What should the new name be?"),), (("items", items),))
            return TaskQuestion(text, "", (Slot("rule", "How should I rename them?", RENAME_RULES),),
                                (("items", items),))
    if (match := _PLACE.match(body)) and syntax._DEST.search(" " + match.group("items")) is None:
        vague = _VAGUE_PLACE.search(match.group("items"))
        items = _VAGUE_PLACE.sub("", match.group("items")).strip()
        verb = "copy" if match.group("verb").lower() == "copy" else "move"
        if items and places is not None and places.roots and isinstance(
                syntax.parse_scoped(f'{verb} {items} to "{places.roots[0]}"', places), syntax.ScopedTask):  # "move all PDFs": where to?
            escaped = items.replace("{", "{{").replace("}", "}}")
            return TaskQuestion(text, f"{verb} {escaped} to {{dest}}", (_WHERE_TO,))
        if items and _items_ok(items, places=places):
            if vague and re.search(r"\b(?:new|fresh)\b", vague.group(0), re.I):
                return TaskQuestion(text, f"{verb} {{items}} to a new folder called {{name}}",
                                    (Slot("name", "What should the new folder be called?"),), (("items", items),))
            return TaskQuestion(text, f"{verb} {{items}} to {{dest}}",
                                (_WHERE_TO,), (("items", items),))
    return None


_MAKE_IT = ("make a new one", "make one", "make it", "create it", "create one", "new one", "new folder", "a new folder",
            "make a new folder", "create a new folder", "create a new one", "create the folder", "make the folder",
            "create that folder", "make that folder", "create it please", "yes", "yes please", "sure", "ok", "okay")


def which_folder(text: str, places: syntax.Places) -> TaskQuestion | None:
    """"sort this workspace" with several folders: all of them, each within itself, or one."""
    from syami.application.tasks.everyday import ALL_FOLDERS

    if ALL_FOLDERS not in text or len(places.roots) < 2:
        return None
    before, after = (part.replace("{", "{{").replace("}", "}}") for part in text.split(ALL_FOLDERS, 1))
    options = [(ALL_FOLDERS, "The whole workspace, each folder within itself", ("all", "whole", "everything", "each", "every", "all of them", "whole workspace"))]
    options += [(f'"{root}"', name := os.path.basename(root.rstrip("\\/")) or root, (name.lower(), root.lower())) for root in places.roots]
    slots = (Slot("place", "Which folder should I sort?", tuple(options)),)
    if not re.search(r"\bby\b", after, re.I):
        after, slots = f"{after} by {{key}}", (*slots, Slot("key", "How should I sort it?", SORT_KEYS))
    return TaskQuestion(text, f"{before}{{place}}{after}", slots)


def unsettled(text: str, error: syntax.TaskParseError, roots: tuple[str, ...]) -> TaskQuestion | None:
    """A question for a place the parser could not settle (D-136), or None: a destination folder that is not there
    (make it, a new folder by that name: D-129 asks, never creates unasked), or a name with several matches (which
    one, answered by a folder in its path: "the one in Inbox"). The answer completes the user's own words, read by the
    same parser: the preview and the yes are unchanged."""
    if not error.phrase:
        return None
    if error.whose:  # in which of the workspace's folders
        options = tuple((f'"{root}"', name := os.path.basename(root.rstrip("\\/")) or root, (name.lower(), root.lower())) for root in error.candidates)
        said = re.search(rf"(?<!\w){re.escape(error.phrase)}(?!\w)", text, re.I)
        before, after = (text[:said.start()], text[said.end():]) if said else (f"{text.rstrip(' .!')} in ", "")
        if re.fullmatch("here", error.phrase, re.I) and said:
            before += "in "
        before, after = (part.replace("{", "{{").replace("}", "}}") for part in (before, after))
        return TaskQuestion(text, f"{before}{{place}}{after}", (Slot("place", "In which folder of your workspace?", options),))
    hit = re.search(rf"(?<![\w.-]){re.escape(error.phrase)}(?![\w.-])", text, re.I)
    at = hit.start() if hit is not None else text.lower().rfind(error.phrase.lower())
    if at < 0:
        return None
    escaped = [part.replace("{", "{{").replace("}", "}}") for part in (text[:at], text[at + len(error.phrase):])]
    template = escaped[0] + "{place}" + escaped[1]
    name = syntax._unquote(error.phrase)
    if error.unnamed:
        return TaskQuestion(text, escaped[0] + "a new folder called {name}" + escaped[1],
                            (Slot("name", "What should the new folder be called?"),))
    if error.either:
        return TaskQuestion(text, template, (Slot("place", "Which folder?", tuple(
            (choice, choice, (choice.lower(), syntax.folder_name(choice).lower())) for choice in error.either)),))
    if error.described and not error.candidates:
        return None  # files described but none found: the parser's explanation stands
    if not error.candidates:
        name = syntax.folder_name(name)
        if not syntax.usable_name(name) or not roots:
            return None
        return TaskQuestion(text, template, (Slot("place", f'There\'s no folder called "{name}" in your workspace. Make '
                                                          "a new one?", ((f'a new folder called "{name}"',
                                                                          f"make a new folder called {name}", _MAKE_IT),), makes=True),))
    options = []
    for path in error.candidates[:6]:
        root = next((r for r in roots if os.path.normcase(path).startswith(os.path.normcase(r.rstrip("\\/")) + os.sep)), "")
        parts = os.path.relpath(os.path.dirname(path), root).split(os.sep) if root else []
        words = tuple(p.lower() for p in parts if p not in (".", ""))
        words = (words or ("workspace",)) + ((os.path.splitext(os.path.basename(path))[0].lower(),) if error.described else ())
        options.append((f'"{path}"', os.path.relpath(path, root) if root else path, words))
    prompt = f'Which file do you mean by "{name}"?' if error.described else f'There are {len(options)} called "{name}". Which one?'
    return TaskQuestion(text, template, (Slot("place", prompt,
                                              tuple(options)),))


def folder_with(text: str, places: syntax.Places | None = None) -> TaskQuestion | str | None:
    """A new folder holding files: the completed move command when the name is given, the name question when it
    is not, or None (not this form, or the files can't be read: the usual rules apply)."""
    match = _FOLDER_WITH.match(_body(text))
    if match is None:
        return None
    items = re.sub(r"\s+(?:in|inside)\s+it$", "", match.group("items").strip(), flags=re.I)
    if not (re.match(r"^(?:all|every)\b", items, re.I) or parse_selection(syntax._whole(items)) is not None):
        return None  # "a folder with a long name": not files
    name = match.group("name") or match.group("name2")
    if name:
        value = _text_value(name)
        return f"move {items} to a new folder called {value}" if value else None
    return TaskQuestion(text, f"move {items} to a new folder called {{name}}",
                        (Slot("name", "What should the new folder be called?"),), (("items", items),))


def _normal(reply: str) -> str:
    text = re.sub(r"[.!?,]+$", "", reply.strip().lower())
    text = re.sub(r"^(?:just\s+|please\s+|pls\s+|ok\s+|okay\s+)*(?:sort\s+|do\s+it\s+|organi[sz]e\s+)?(?:them\s+|it\s+)?",
                  "", text)
    return re.sub(r"^by\s+(?:the\s+)?", "", text).strip()


def choose(slot: Slot, reply: str) -> str | None:
    """The option a reply picks: its number, or its words ("by type", "type", "2"), also inside an informal
    answer ("hmm, maybe by date I guess", "saal ke hisaab se") when exactly one option is named. None if it picks
    none or names two."""
    text = _normal(reply)
    for value, label, _ in slot.options:
        if reply.strip().casefold() == label.casefold():
            return value
    if text.isdigit():
        number = int(text)
        return slot.options[number - 1][0] if 1 <= number <= len(slot.options) else None
    for value, _, words in slot.options:
        if text in words:
            return value
    named = {value for value, _, words in slot.options
             if any(re.search(rf"\b{re.escape(word)}\b", reply, re.I) for word in words)}
    return named.pop() if len(named) == 1 else None


def _just_the_answer(slot: Slot, reply: str) -> bool:
    """A reply about the place asked for ("Archive", "the one in Inbox", "put them in Archive"), not a new instruction or
    search that happens to name it ("delete old.txt in Archive", "find raft in Archive")."""
    from syami.application.session.router import task_word

    if _normal(reply) in {word for _, label, words in slot.options for word in (*words, _normal(label))}:
        return True
    reply = re.sub(r"^no\b[\s,]+(?=\S)", "", reply.strip(), flags=re.I)  # "no, the Inbox one"
    reply = re.sub(r"^(?:please\s+|just\s+)*(?:put|move)\s+(?:them|it|these|those)\s+(?=(?:to|into|in)\s)", "", reply, flags=re.I)
    return task_word(reply) is None and not re.match(
        r"^(?:no\b|not\b|find|search|look|show|list|open|what|where|who|why|how|tell|undo|help"
        r"|delete|remove|recycle|trash|erase|rename)\b", reply, re.I)


def accepts(question: TaskQuestion, reply: str) -> bool:
    """Whether `reply` is meant as the answer (else it is routed as a new request and the question dropped).
    A choice needs a matching option or a number; free text takes anything that is not a command, a yes or
    no, or a new task request."""
    from syami.application.session.router import task_word

    stripped = reply.strip()
    if not stripped or stripped.startswith("/"):
        return False
    if question.slot.options:  # "by colour" is a wrong answer (asked again), not a new search
        if question.slot.name == "op" and task_word(stripped) is not None and not re.match(
            r"^(?:just\s+|please\s+)?(?:copy|move)(?:\s+(?:it|them|these|those))?[\s.!]*$", stripped, re.I
        ):
            return False
        if question.slot.name == "place" and not _just_the_answer(question.slot, stripped):
            return False
        return (choose(question.slot, stripped) is not None or stripped.isdigit()
                or re.match(r"^(?:just\s+|sort\s+(?:them\s+|it\s+)?)?by\s+\w", stripped, re.I) is not None)
    lowered = stripped.lower().rstrip(".!")
    if lowered in ("yes", "y", "no", "n", "cancel", "never mind", "nevermind", "stop", "forget it"):
        return False
    from syami.application.preferences import read_instructions

    return task_word(stripped) is None and not read_instructions(stripped)


def _text_value(reply: str) -> str | None:
    """Free text for a command: quoted when it has spaces. A double quote inside cannot be passed on."""
    value = _NAME_LEAD.sub("", reply.strip()).strip()
    value = syntax._unquote(re.sub(r"(?<=\S)[.!?]+$", "", value).strip())  # a sentence's end is never part of a name
    if not value or '"' in value:
        return None
    return f'"{value}"' if re.search(r"\s", value) else value


def answer(question: TaskQuestion, reply: str) -> TaskQuestion | str:
    """The next question, or the completed command. An answer that cannot be used returns the same question with
    `problem` set."""
    slot = question.slot
    if slot.options:
        value = choose(slot, reply)
        if value is None:
            labels = ", ".join(f"{n} {label.split(' (')[0]}" for n, (_, label, _) in enumerate(slot.options, 1))
            return replace(question, problem=f"Pick one by number or name: {labels}.")
    elif slot.name == "dest":  # always quoted: the parser then checks it as one folder name or path
        value = syntax._unquote(re.sub(r"^(?:(?:put|move|copy)\s+(?:them|it|these|those)\s+)?(?:to|into|in|inside)\s+(?=\S)", "",
                                       reply.strip(), flags=re.I))  # "into a folder called AP"
        if not value or '"' in value:
            return replace(question, problem="Name a folder (a full path or a known folder), or say cancel.")
        value = f'"{value}"'
    else:
        value = _text_value(reply)
        if value is None:
            return replace(question, problem="That text can't be used (no double quotes); try again, or say cancel.")
    values = question.values + ((slot.name, value),)
    template, rest = question.template, question.slots[1:]
    if slot.name == "rule":
        template, more = _RENAME_FORMS[value]
        rest = tuple(Slot(name, prompt) for name, prompt in more) + rest
    if rest:
        return TaskQuestion(question.text, template, rest, values)
    return template.format(**dict(values))
