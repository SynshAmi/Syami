"""Closed word lists used by the planner (QUERY_ARCHITECTURE §6–§12, D-012, D-029, D-055).

Everything here is a fixed vocabulary. Topic words are never listed: a word missing from these
lists stays in the topic text (PRINCIPLES 6).
"""
import re

from syami.domain.document import FORMAT_FAMILIES, EXTENSIONS_ADDED_IN_S7B

# --- file types (§10, D-012, D-029) -----------------------------------------------------------------

PDF = (".pdf",)
WORD = (".docx", ".doc")
PRESENTATION = (".pptx", ".ppt")
TEXT = (".txt",)
MARKDOWN = (".md",)
SPREADSHEET = (".xlsx", ".xls", ".csv")
EXCEL = (".xlsx", ".xls")
PYTHON = (".py",)
NOTEBOOK = (".ipynb",)
HTML = (".html", ".htm")
# M3 (D-098): the image family. Common raster and vector image formats a type cue or filter may name.
IMAGE = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".svg")

FAMILY_NAMES: dict[tuple[str, ...], str] = {PDF: "pdf", WORD: "word", PRESENTATION: "presentation", TEXT: "text", MARKDOWN: "markdown",
                SPREADSHEET: "spreadsheet", EXCEL: "excel", PYTHON: "python", NOTEBOOK: "notebook", HTML: "html",
                IMAGE: "image"}

# Extensions a type cue or a filename may name: every content-indexed extension as of S6 (D-051)
# plus common document, data, media and archive types. A type constraint on a type without content
# extraction is still valid (§10). Extensions that gained extraction in S7b are deliberately not
# added here (D-058): extraction must not change planner semantics ("org", "tf" or "v" would become
# type cues). Their files are still found by `type:<ext>`, `name:` and filename words.
KNOWN_EXTENSIONS = frozenset(e.lstrip(".") for e in FORMAT_FAMILIES if e not in EXTENSIONS_ADDED_IN_S7B) | frozenset({
    "doc", "ppt", "xlsx", "xls", "csv", "tsv", "odt", "ods", "odp", "epub", "msg", "zip", "rar", "7z",
    "tar", "gz", "png", "jpg", "jpeg", "gif", "bmp", "svg", "webp", "tif", "tiff", "heic", "mp3", "wav",
    "flac", "m4a", "mp4", "mov", "avi", "mkv", "webm", "exe", "msi", "iso", "pages", "key", "numbers",
})

# Value of an extension or format word, as used by `type:` and bare extension tokens. A family's
# main extension stands for the family (gold-plan convention: `type:docx` means Word documents).
EXTENSION_VALUES: dict[str, tuple[str, ...]] = {
    "pdf": PDF, "docx": WORD, "doc": WORD, "word": WORD, "pptx": PRESENTATION, "ppt": PRESENTATION,
    "powerpoint": PRESENTATION, "slides": PRESENTATION, "presentation": PRESENTATION, "txt": TEXT,
    "text": TEXT, "md": MARKDOWN, "markdown": MARKDOWN, "xlsx": EXCEL, "xls": EXCEL, "excel": EXCEL,
    "spreadsheet": SPREADSHEET, "csv": (".csv",), "py": PYTHON, "python": PYTHON, "ipynb": NOTEBOOK,
    "html": HTML, "htm": HTML, "image": IMAGE, "images": IMAGE,
    # languages whose files end otherwise than they are called
    "kotlin": (".kt", ".kts"), "ruby": (".rb",), "rust": (".rs",), "perl": (".pl", ".pm"), "latex": (".tex",), "matlab": (".m",),
    "javascript": (".js", ".mjs", ".cjs", ".jsx"), "typescript": (".ts", ".tsx"),
}

# Format words. Strong words name a format on their own (an extension or a product name); weak
# words are ordinary English words that name a format only in a file frame.
STRONG_FORMAT_WORDS: dict[str, tuple[tuple[str, ...], str]] = {
    "pdf": (PDF, "explicit"), "pdfs": (PDF, "explicit"),
    "docx": (WORD, "explicit"), "pptx": (PRESENTATION, "explicit"), "ppt": (PRESENTATION, "explicit"),
    "powerpoint": (PRESENTATION, "explicit"), "powerpoints": (PRESENTATION, "explicit"),
    "txt": (TEXT, "explicit"), "xlsx": (EXCEL, "explicit"), "xls": (EXCEL, "explicit"),
    "excel": (EXCEL, "explicit"), "csv": ((".csv",), "explicit"), "ipynb": (NOTEBOOK, "explicit"),
    "slides": (PRESENTATION, "descriptive"), "decks": (PRESENTATION, "descriptive"),
    "presentations": (PRESENTATION, "descriptive"), "spreadsheets": (SPREADSHEET, "descriptive"),
}
WEAK_FORMAT_WORDS: dict[str, tuple[tuple[str, ...], str]] = {
    "word": (WORD, "explicit"), "text": (TEXT, "explicit"), "markdown": (MARKDOWN, "explicit"),
    "md": (MARKDOWN, "explicit"), "python": (PYTHON, "explicit"), "html": (HTML, "explicit"),
    "presentation": (PRESENTATION, "descriptive"), "deck": (PRESENTATION, "descriptive"),
    "slide": (PRESENTATION, "descriptive"), "spreadsheet": (SPREADSHEET, "descriptive"),
    "notebook": (NOTEBOOK, "explicit"), "notebooks": (NOTEBOOK, "explicit"),
    # M3 (D-098): image words are weak (a file frame is needed: "my photos", "screenshots from last week"), so
    # "image processing notes" and "parsing scanned images" stay topics. "in Pictures" is the folder,
    # read before these.
    "image": (IMAGE, "descriptive"), "images": (IMAGE, "descriptive"), "photo": (IMAGE, "descriptive"),
    "photos": (IMAGE, "descriptive"), "picture": (IMAGE, "descriptive"), "pictures": (IMAGE, "descriptive"),
    "screenshot": (IMAGE, "descriptive"), "screenshots": (IMAGE, "descriptive"),
    "pic": (IMAGE, "descriptive"), "pics": (IMAGE, "descriptive"),
}

# Nouns that make a format word name a file: "Word document", "text files", "python scripts".
FILE_NOUNS = frozenset({
    "file", "files", "document", "documents", "doc", "docs", "script", "scripts", "presentation",
    "presentations", "slides", "deck", "decks", "sheet", "sheets", "spreadsheet", "spreadsheets",
    "notebook", "notebooks", "page", "pages", "version", "copy", "export", "attachment",
})
# Formats whose files are themselves notes (D-136): "Markdown notes", "text notes" name the files; "python notes" stays
# a topic.
NOTE_FORMAT_WORDS = frozenset({"markdown", "md", "text", "txt"})
# File nouns that are also a format: after a format word they join its cue ("PowerPoint slides").
GENERIC_FILE_NOUNS = frozenset({"file", "files", "document", "documents", "doc", "docs", "notes", "note",
                                "thing", "things", "stuff", "item", "items"})

# --- frames (§6.1) -----------------------------------------------------------------------------------

# A cue right after one of these is part of the topic ("notes about PDF parsing").
TOPIC_PREPOSITIONS = frozenset({
    "about", "on", "regarding", "re", "concerning", "of", "for", "discussing", "explaining", "describing",
    "covering", "mentioning", "containing", "into", "vs", "versus", "between", "like", "explain",
    "explains", "describes", "covers", "discusses", "mentions", "contains", "comparing", "compare", "per",
})
# Words after which a format word at the end of a clause names the file ("a PDF", "maybe markdown").
PRE_FILE_WORDS = frozenset({"a", "an", "the", "my", "our", "that", "this", "its", "it's", "only", "just", "maybe",
                            "probably", "perhaps", "possibly", "likely", "was", "is", "think", "strictly"})
# A format word followed by one of these (or by the end of a clause) names the file.
FRAME_FOLLOWERS = frozenset({
    "about", "on", "regarding", "re", "concerning", "discussing", "explaining", "describing", "covering",
    "containing", "mentioning", "with", "that", "which", "where", "from", "in", "inside", "under",
    "within", "created", "modified", "edited", "changed", "updated", "made", "saved", "written", "wrote",
    "downloaded", "last", "this", "larger", "bigger", "smaller", "over", "less", "more", "i", "maybe",
    "probably", "perhaps", "only", "named", "called", "titled", "for", "of",
    "including", "showing", "featuring", "depicting", "having",  # D-135: "all images including a car"
})
STRONG_FRAME_FOLLOWERS = FRAME_FOLLOWERS | {"and", "or"}
DETERMINERS = frozenset({"a", "an", "the", "my", "our", "some", "that", "this", "those", "these", "its", "it's"})

RESTRICTIVE_WORDS = frozenset({"only", "just", "strictly", "exclusively", "solely"})
# Words that may stand between a restrictive word and the cue it restricts ("only the PDFs",
# "only files from last week").
RESTRICTIVE_GAP = DETERMINERS | GENERIC_FILE_NOUNS | {"from", "in", "inside", "under", "during", "created",
                                                       "modified", "edited", "made", "changed", "updated"}

# Hedges (§6.2): stance, not topic. Phrases are matched on lower-case token sequences.
HEDGE_PHRASES: tuple[tuple[str, ...], ...] = (
    ("i", "think"), ("i", "believe"), ("i", "guess"), ("i", "suppose"), ("maybe",), ("probably",),
    ("perhaps",), ("possibly",), ("might",), ("could", "be"), ("could", "have", "been"), ("pretty", "sure"),
    ("fairly", "sure"), ("not", "sure"), ("not", "certain"), ("if", "i", "remember"), ("iirc",),
    ("was", "it"), ("or", "something"), ("i", "reckon"), ("likely",),
)

NEGATIONS = frozenset({"not", "no", "except", "excluding", "without", "never", "isn't", "wasn't", "aren't",
                       "weren't", "nor", "minus"})

# --- topic text (§5 invariant; D-055) ---------------------------------------------------------------

# Closed-class words that never carry a topic: articles, pronouns, auxiliaries, prepositions,
# conjunctions, question words, request verbs and generic file nouns. All-capitals tokens (IT, AI)
# are acronyms and always kept.
NON_TOPIC_WORDS = frozenset({
    "a", "an", "the", "this", "that", "these", "those", "my", "mine", "our", "your", "his", "her", "their",
    "its", "it", "it's", "i", "i'm", "im", "i've", "i'd", "me", "we", "you", "he", "she", "they", "them",
    "us", "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "have", "has",
    "had", "having", "will", "would", "could", "should", "can", "to", "of", "in", "on", "at", "by", "for",
    "with", "about", "from", "into", "onto", "as", "than", "then", "and", "or", "but", "so", "if",
    "because", "while", "where", "when", "which", "who", "whom", "whose", "what", "how", "why", "there",
    "here", "some", "any", "something", "anything", "regarding", "concerning", "discussing",
    "explaining", "describing", "covering", "containing", "mentioning", "talking", "talks", "discusses",
    "explains", "describes", "covers", "contains", "mentions", "related", "relating", "through", "please",
    "including", "includes", "showing", "shows", "featuring", "depicting", "having",
    "find", "show", "locate", "located", "look", "looking", "need", "want", "help", "saved", "wrote",
    "written", "put", "placed", "kept", "stored", "remember", "recall", "think", "believe",
    "guess", "maybe", "probably", "perhaps", "possibly", "might", "likely", "just", "only",
    "also", "really", "very", "content", "named", "called", "titled", "again", "that's", "inside",
    "within", "under",
    "all", "every", "each", "last",  # D-136: "PDFs, all of them", "pdfs last changed in 2025"
}) | GENERIC_FILE_NOUNS

# Leading request wording removed as a command prefix (§5 invariant).
COMMAND_PREFIX = (
    r"^(?:(?:hey|ok|okay)[,\s]+)?(?:please\s+)?"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:help\s+me\s+)?|help\s+me\s+)?"
    r"(?:find(?:\s+me)?|search(?:\s+for)?|look\s+for|show(?:\s+me)?|locate|get\s+me|fetch|pull\s+up|bring\s+up"
    r"|give(?:\s+me)?|list(?:\s+out)?(?!\s+of\b)|display|i\s+(?:need|want)(?:\s+to\s+(?:find|see|locate|get|open))?"
    r"|i'?m\s+(?:looking|searching)\s+for|looking\s+for|searching\s+for"
    r"|where\s+(?:is|are|was|were)|where\s+did\s+i\s+(?:put|save|keep|store|leave|write|find))\b"
)

# A leading exhaustive quantifier ("all", "every", "all of my"), right after the command prefix. It is not a
# topic word; a metadata-only query that carries it asks for a complete set (D-100).
QUANTIFIER = r"\s*(?:all|every)(?:\s+single)?(?:\s+one)?(?:\s+(?:of\s+)?(?:the|my|our))?\b"

# --- dates (§9, D-010, D-011) -----------------------------------------------------------------------

MODIFIED_WORDS = frozenset({"modified", "changed", "edited", "updated", "revised"})
# "not modified since X" (M3, D-098): negated auxiliaries and the verb forms that name a modification.
NEGATED_AUXILIARIES = frozenset({"haven't", "hasn't", "hadn't", "didn't", "don't", "doesn't", "havent", "hasnt",
                                 "didnt", "dont", "doesnt"})
MODIFIED_VERB_FORMS = frozenset({"modify", "change", "edit", "update", "revise", "touched", "touch", "saved", "save"})
# Access history (opened, used, viewed) is not recorded reliably by Windows: never turned into a condition.
ACCESS_WORDS = frozenset({"opened", "open", "used", "use", "accessed", "access", "viewed", "view", "seen", "looked",
                          "read", "played", "watched", "checked"})
CREATED_WORDS = frozenset({"created", "made", "added"})
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "twelve": 12}
# Recency words that are a soft signal on their own ("updated recently").
RECENCY_ADVERBS = frozenset({"recently", "lately"})
RECENCY_ADJECTIVES = frozenset({"recent", "latest", "newest", "new"})
# Vague periods (D-010): no window is invented and no constraint is made; the words stay topic.
VAGUE_PERIODS = (
    r"a\s+while\s+(?:ago|back)", r"some\s+time\s+ago", r"long\s+ago", r"(?:a\s+few|several|some)\s+(?:days|weeks|months|years)\s+(?:ago|back)",
    r"(?:over\s+)?(?:a|one|two|few)\s+years?\s+ago", r"the\s+other\s+day", r"back\s+then",
    r"(?:last|this|next)\s+(?:semester|term|summer|winter|spring|fall|autumn|quarter)", r"earlier",
)

# --- sizes (§7) -------------------------------------------------------------------------------------

SIZE_UNITS = {"b": 1, "byte": 1, "bytes": 1, "kb": 1024, "kib": 1024, "mb": 1024 ** 2, "mib": 1024 ** 2,
              "gb": 1024 ** 3, "gib": 1024 ** 3}
VAGUE_SIZE_WORDS = {"large": ">", "big": ">", "huge": ">", "massive": ">", "small": "<", "tiny": "<"}

# Words around an order that are not about anything: "which one takes the most space on this computer".
ORDER_WORDS = frozenset({"one", "ones", "size", "sizes", "sized", "space", "disk", "storage", "drive", "list", "results", "result",
                         "computer", "laptop", "pc", "workspace", "takes", "take", "taking", "up", "most", "top", "get", "give",
                         "tell", "list", "sort", "sorted", "order", "ordered", "single", "by", "actually", "currently", "now",
                         "right", "among", "out", "whole", "entire", "overall", "item", "items"})

# --- folders (§11, D-013) ---------------------------------------------------------------------------

# Well-known Windows folders, recognised without the word "folder" ("in my Downloads").
KNOWN_FOLDERS = frozenset({"downloads", "desktop", "documents", "pictures", "videos", "music", "onedrive"})

# --- result filters (M3: "only the pdfs in R2", /filter R2 images) ---------------------------------------

IMAGE_FILTER = IMAGE + (".heif", ".ico", ".raw", ".cr2", ".nef", ".arw", ".dng")  # filters may be broader
AUDIO = (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".wma", ".opus")
VIDEO = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v", ".flv")
ARCHIVE = (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz")
MEDIA_WORDS: dict[str, tuple[str, ...]] = {
    "image": IMAGE_FILTER, "images": IMAGE_FILTER, "photo": IMAGE_FILTER, "photos": IMAGE_FILTER,
    "picture": IMAGE_FILTER, "pictures": IMAGE_FILTER,
    "pic": IMAGE_FILTER, "pics": IMAGE_FILTER, "screenshot": IMAGE_FILTER, "screenshots": IMAGE_FILTER,
    "audio": AUDIO, "song": AUDIO, "songs": AUDIO, "music": AUDIO, "recording": AUDIO, "recordings": AUDIO,
    "video": VIDEO, "videos": VIDEO, "movie": VIDEO, "movies": VIDEO,
    "archive": ARCHIVE, "archives": ARCHIVE, "zip": ARCHIVE, "zips": ARCHIVE,
}
# Words that are a subject as much as a file type: "java" alone asks for what is about Java, .java files among it; a
# type is meant when the words say so (".java", "java files", "type:java").
SUBJECT_TOO = frozenset({"java", "python", "sql", "go", "swift", "html", "css", "markdown", "kotlin", "scala", "perl", "ruby", "php",
                         "rust", "dart", "lua", "json", "xml", "yaml", "bash", "r", "tex", "latex", "matlab", "javascript", "typescript"})
# The ones a search takes as a type too, in a file frame ("videos from 2024"; "music theory" is a topic).
PLAYED_WORDS = frozenset(word for word, family in MEDIA_WORDS.items() if family in (AUDIO, VIDEO))


_KINDS_JOINED = re.compile(r"(?<![\w.])(?P<kinds>\.?[\w+#]+(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|&)\s+)\.?[\w+#]+)+)(?P<files>\s+(?:files?|documents?|docs?))?(?!\w)", re.I)


def several_kinds(phrase: str) -> tuple[str, ...] | None:
    """The extensions of "python and java files", ".txt, .md and .pdf", "pictures and music": two or more kinds joined. None for
    anything else. A language alone is a subject ("python and java"), and a kind only with a dot or "files"."""
    whole = _KINDS_JOINED.fullmatch(re.sub(r"\s+files?(?=\s*,|\s+(?:and|or|&)\s)", "", re.sub(r"((?:,|\b(?:and|or|&))\s+)(?:the|my|our|all)\s+", r"\1", phrase.strip(), flags=re.I), flags=re.I))
    if whole is None:
        return None
    words = [w for w in re.split(r"\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|&)\s+", whole["kinds"].lower()) if w]
    families = [type_family(w) for w in words]
    if None in families or not whole["files"] and any(w in SUBJECT_TOO for w in words):
        return None
    return tuple(sorted(set().union(*(f for f in families if f is not None))))


def spelled_out(text: str) -> str:
    """The same request with what no single type word says put as details: several kinds joined are one set of them, and
    screenshots are the pictures called so, never every picture. Quoted names stay as they are."""
    def details(part: str) -> str:
        def kinds(match: re.Match[str]) -> str:
            found = several_kinds(match[0])
            return f"type:{','.join(e.lstrip('.') for e in found)}" if found else match[0]
        plain = re.sub(r"\s+files?(?=\s*,\s*\S|\s+(?:and|or|&)\s)|(?<=and )(?:the|my|our|all) ", "", part, flags=re.I)
        part = put if (put := _KINDS_JOINED.sub(kinds, plain)) != plain else part  # nothing was read: the words stay as they are
        return re.sub(r"(?<![\w:.])screen\s?shots?(?:\s+(?:files?|images?|pictures?))?(?!\w)",
                      f"type:{','.join(e.lstrip('.') for e in IMAGE_FILTER)} name:screenshot", part, flags=re.I)
    return "".join(piece if n % 2 else details(piece) for n, piece in enumerate(re.split(r'(\S*"[^"]*")', text)))


def type_family(word: str) -> frozenset[str] | None:
    """The extensions a type word names in a result filter ("pdfs", "slides", "images", "xlsx"), or None.
    A deterministic lookup in the closed lists above; an unknown word is never guessed."""
    text = word.strip().lower().lstrip(".")
    for candidate in (text, text[:-1] if text.endswith("s") else text):
        if candidate in MEDIA_WORDS:
            return frozenset(MEDIA_WORDS[candidate])
        for table in (STRONG_FORMAT_WORDS, WEAK_FORMAT_WORDS):
            if candidate in table:
                return frozenset(table[candidate][0])
        if candidate in EXTENSION_VALUES:
            return frozenset(EXTENSION_VALUES[candidate])
        if candidate in KNOWN_EXTENSIONS:
            return frozenset({"." + candidate})
    return None
