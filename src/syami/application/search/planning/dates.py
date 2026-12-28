"""Date phrases (QUERY_ARCHITECTURE §9; D-010, D-011, D-029). Pure: text and reference time in,
cues out. Ranges are inclusive calendar dates in the reference time zone.

- Calendar periods: today, yesterday, this/last week (Monday–Sunday), month, year; "in March"
  (the most recent March not in the future), "in March 2025", "in 2024", ISO dates and months.
- Trailing windows only for explicit phrases: "last 7 days", "in the past week", "in the last week"
  (D-029: the trailing seven days). A window covers [reference − N units, reference] in whole dates.
- An open side: "older than a year", "more than 2 weeks ago", "newer than a month", "files before 2024", "modified after March"
  (a year or month only right after a file word or a date word: "europe after 1945" is a topic).
- Recency words ("recently", "latest files") are a soft signal with no window.
- Vague periods ("a while ago", "last semester", and "over a year ago", which is how people remember a file) make no constraint.
- A bare year ("2024 election") is reported separately: it is ambiguous, never a constraint.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import re

from syami.application.search.planning.vocabulary import MONTHS, NUMBER_WORDS, VAGUE_PERIODS
from syami.domain.query_plan import DateRange


EARLIEST = date(1601, 1, 1)  # the Windows file-time epoch: an open start


@dataclass(frozen=True)
class DateCue:
    start: int
    end: int
    kind: str  # "range" | "recency" | "vague" | "bare_year"
    value: DateRange | None
    rule: str


_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_UNIT = r"(day|week|month|year)s?"
_COUNT = r"(\d{1,3}|" + "|".join(k for k in NUMBER_WORDS if k not in ("a", "an")) + ")"
_ISO_DAY = r"(\d{4})-(\d{1,2})-(\d{1,2})"
_ISO_MONTH = r"(\d{4})-(\d{1,2})"

_AGE_COUNT = _COUNT[:-1] + "|an?)"
_PERIOD = (rf"(?:(?:this|last)\s+(?:week|month|year)|yesterday|today|{_ISO_DAY}|{_ISO_MONTH}|(?:19|20)\d{{2}}|(?:{_MONTH})(?:\s*,?\s*(?:19|20)\d{{2}})?)"
           r"(?![\w-])")
_DATED = (r"(?:files?|folders?|documents?|docs?|pdfs?|photos?|pictures?|images?|videos?|screenshots?|spreadsheets?|presentations?|slides?|notes?|"
          r"everything|anything|modified|changed|edited|updated|created|made|saved|added|taken|dated|from|are|is)")

_PATTERNS: list[tuple[str, str]] = [
    ("age", rf"\b(?P<than>older|newer)\s+than\s+{_AGE_COUNT}\s+{_UNIT}(?:\s+(?:ago|old))?\b|"
            rf"(?:^\s*|\b{_DATED}\s+)(?P<more>more\s+than|less\s+than|(?:over|under)(?=.*?\sold\b))\s+{_AGE_COUNT}\s+{_UNIT}\s+(?:ago|old)\b"),
    ("side", rf"(?:^\s*|\b{_DATED}\s+)(?P<side>before|prior\s+to|after)\s+(?P<period>{_PERIOD})|"
             rf"\b(?P<side2>older\s+than|newer\s+than)\s+(?P<period2>{_PERIOD})"),
    ("iso_range", rf"\b(\d{{4}}-\d{{1,2}}(?:-\d{{1,2}})?)\s*\.\.\s*(\d{{4}}-\d{{1,2}}(?:-\d{{1,2}})?)\b"),
    ("month", rf"\b(in|during|from|since|of|on)\s+(?:the\s+month\s+of\s+)?({_MONTH})\b"
              rf"(?:\s+(?:of\s+)?(this|last)\s+year|\s*,?\s*((?:19|20)\d{{2}})\b)?"),
    ("month_year", rf"\b({_MONTH})\s+((?:19|20)\d{{2}})\b"),
    ("trailing_n", rf"\b(?:(?:in|over|during|within)\s+)?(?:the\s+)?(?:last|past|previous)\s+{_COUNT}\s+{_UNIT}\b"),
    ("trailing_few", r"\b(?:(?:in|over|during|within)\s+)?the\s+(?:last|past)\s+(?:few|couple(?:\s+of)?)\s+(?:days|weeks)\b"),
    ("trailing_1", rf"\b(?:(?:in|over|during|within)\s+the\s+(?:last|past)|(?:the\s+)?past)\s+{_UNIT}\b"),
    ("this_period", r"\b(?:earlier\s+)?this\s+(week|month|year)\b"),
    ("last_period", r"\b(?:last|previous)\s+(week|month|year)\b"),
    ("today", r"\btoday\b"),
    ("yesterday", r"\byesterday\b"),
    ("year", r"\b(in|during|from|since)\s+(?:the\s+year\s+)?((?:19|20)\d{2})\b(?!-\d)"),
    ("iso_day", rf"\b{_ISO_DAY}\b"),
    ("iso_month", rf"\b{_ISO_MONTH}\b"),
    ("recency", r"\b(?:recently|lately|just\s+now)\b"),
    ("vague", r"\b(?:" + "|".join(VAGUE_PERIODS) + r")\b"),
    ("bare_year", r"\b(?:(?:the\s+)?year\s+)?((?:19|20)\d{2})\b(?!-\d)"),
]
_COMPILED = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _PATTERNS]


def find_dates(text: str, reference: datetime, taken: list[tuple[int, int]]) -> list[DateCue]:
    """Date cues in `text`, earliest pattern first; a match overlapping `taken` or an earlier cue is
    skipped. `taken` is not modified."""
    today = reference.date()
    occupied = list(taken)
    cues: list[DateCue] = []
    for name, pattern in _COMPILED:
        for match in pattern.finditer(text):
            span = (_start(name, match), match.end())
            if any(span[0] < end and start < span[1] for start, end in occupied):
                continue
            cue = _interpret(name, match, reference, today)
            if cue is None:
                continue
            cues.append(cue)
            occupied.append(span)
    return sorted(cues, key=lambda c: c.start)


def parse_date_value(value: str, reference: datetime) -> DateRange | None:
    """The range named by a `created:` / `modified:` operator value: a date, month, year, an ISO
    range `a..b`, or a calendar phrase ("yesterday", "last-week"); with `<`, `<=`, `>` or `>=` in front, the open
    range before, up to, after or from it (`modified:<2024`, documented since M4 but not read until D-131)."""
    bound = re.match(r"^(<=?|>=?)\s*(.+)$", value.strip())
    if bound is not None:
        inner = parse_date_value(bound.group(2), reference)
        if inner is None:
            return None
        op, day = bound.group(1), timedelta(days=1)
        if op.startswith("<"):
            end = inner.end if op == "<=" else inner.start - day
            return DateRange(EARLIEST, end)
        start = inner.start if op == ">=" else inner.end + day
        return DateRange(start, reference.date()) if start <= reference.date() else None
    value = value.strip().replace("_", " ").replace("-", " ") if not re.match(r"^\d", value.strip()) else value.strip()
    if re.fullmatch(r"(?:19|20)\d{2}", value):
        year = int(value)
        return _clip(DateRange(date(year, 1, 1), date(year, 12, 31)), reference.date())
    for cue in find_dates(value, reference, []):
        if cue.kind == "range" and cue.start == 0 and cue.end == len(value):
            return cue.value
    return None


def _start(name: str, match: re.Match) -> int:
    """Where the date itself starts: the word it follows ("files before 2024") is not part of it."""
    lead = {"age": "more", "side": "side"}.get(name)
    return match.start(lead) if lead and match.group(lead) else match.start()


def _interpret(name: str, m: re.Match, reference: datetime, today: date) -> DateCue | None:
    def cue(value: DateRange | None, kind: str = "range") -> DateCue | None:
        if kind == "range" and value is None:
            return None
        rule = "age" if name == "side" and m.group("side2") else name
        return DateCue(_start(name, m), m.end(), kind, _clip(value, today) if value else None, rule)

    if name == "age":
        words = (m.group("than") or m.group("more")).lower()
        count, unit = (m.group(2), m.group(3)) if m.group("than") else (m.group(5), m.group(6))
        window = _trailing(1 if count.lower() in ("a", "an") else _count(count) or 1, unit.lower(), reference)
        return cue(window if words.startswith(("newer", "less", "under")) else DateRange(EARLIEST, window.start - timedelta(days=1)))
    if name == "side":
        side, period = (m.group("side") or m.group("side2")).lower(), m.group("period") or m.group("period2")
        inner = parse_date_value(period, reference) or parse_date_value(f"in {period}", reference)
        if inner is None:
            return None
        if side in ("after", "newer than"):
            start = inner.end + timedelta(days=1)
            return cue(DateRange(start, today)) if start <= today else None
        return cue(DateRange(EARLIEST, inner.start - timedelta(days=1)))
    if name == "iso_range":
        first, last = _iso(m.group(1)), _iso(m.group(2))
        if first is None or last is None or first.start > last.end:
            return None
        return cue(DateRange(first.start, last.end))
    if name == "trailing_n":
        count = _count(m.group(1))
        return cue(_trailing(count, m.group(2).lower(), reference)) if count else None
    if name == "trailing_few":
        return cue(None, "recency")
    if name == "trailing_1":
        return cue(_trailing(1, m.group(1).lower(), reference))
    if name == "this_period":
        return cue(_calendar(m.group(1).lower(), 0, today))
    if name == "last_period":
        return cue(_calendar(m.group(1).lower(), 1, today))
    if name == "today":
        return cue(DateRange(today, today))
    if name == "yesterday":
        day = today - timedelta(days=1)
        return cue(DateRange(day, day))
    if name == "month":
        preposition, month = m.group(1).lower(), MONTHS[m.group(2).lower()]
        relative, year = (m.group(3) or "").lower(), m.group(4)
        if m.group(2).lower() in ("may", "mar", "jun", "jan", "dec") and preposition in ("of", "on") and not (relative or year):
            return None  # "of may", "on mar..." are too often not dates
        if year:
            chosen = int(year)
        elif relative == "last":
            chosen = today.year - 1
        elif relative == "this":
            chosen = today.year
        else:  # the most recent such month that is not in the future (D-029)
            chosen = today.year if month <= today.month else today.year - 1
        value = _month(chosen, month)
        if preposition == "since":
            value = DateRange(value.start, today)
        return cue(value)
    if name == "month_year":
        return cue(_month(int(m.group(2)), MONTHS[m.group(1).lower()]))
    if name == "year":
        year = int(m.group(2))
        value = DateRange(date(year, 1, 1), date(year, 12, 31))
        if m.group(1).lower() == "since":
            value = DateRange(value.start, today)
        return cue(value)
    if name == "iso_day" or name == "iso_month":
        return cue(_iso(m.group(0)))
    if name == "recency":
        return cue(None, "recency")
    if name == "vague":
        return cue(None, "vague")
    if name == "bare_year":
        return cue(None, "bare_year")
    raise AssertionError(name)


def _clip(value: DateRange | None, today: date) -> DateRange | None:
    """A period that includes today ends today; a period entirely in the future is kept as written."""
    if value is None:
        return None
    if value.start <= today < value.end:
        return DateRange(value.start, today)
    return value


def _count(word: str) -> int | None:
    word = word.lower()
    if word.isdigit():
        return int(word) or None
    return NUMBER_WORDS.get(word)


def _month(year: int, month: int) -> DateRange:
    return DateRange(date(year, month, 1), date(year, month, monthrange(year, month)[1]))


def _iso(text: str) -> DateRange | None:
    parts = [int(p) for p in text.split("-")]
    try:
        if len(parts) == 3:
            day = date(*parts)
            return DateRange(day, day)
        if len(parts) == 2 and 1 <= parts[1] <= 12:
            return _month(parts[0], parts[1])
    except ValueError:
        return None
    return None


def _calendar(unit: str, back: int, today: date) -> DateRange:
    if unit == "week":
        monday = today - timedelta(days=today.weekday()) - timedelta(weeks=back)
        return DateRange(monday, monday + timedelta(days=6))
    if unit == "month":
        year, month = today.year, today.month - back
        if month < 1:
            year, month = year - 1, month + 12
        return _month(year, month)
    year = today.year - back
    return DateRange(date(year, 1, 1), date(year, 12, 31))


def _trailing(count: int, unit: str, reference: datetime) -> DateRange:
    today = reference.date()
    if unit == "day":
        start = today - timedelta(days=count)
    elif unit == "week":
        start = today - timedelta(weeks=count)
    else:
        months = count * (12 if unit == "year" else 1)
        year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
        month += 1
        start = date(year, month, min(today.day, monthrange(year, month)[1]))
    return DateRange(start, today)
