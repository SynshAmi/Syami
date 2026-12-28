"""Words that point at the files on screen: "largest file here", "which of these mention bayes", "only the pdfs from this
list". With files attached or selected every line is about them; without, only a line that points is about the open list."""
from __future__ import annotations

import re

_FILES = r"(?:files?|documents?|docs?|results?|ones|matches|items)"
_IN = r"(?:(?:out\s+)?of|from|in|inside|within|among(?:st)?|between|over|through)"
_NEXT = (r"(?=\s*[?,.!]*\s*$|\s+(?:mentions?|talks?|discuss(?:es)?|contains?|covers?|says?|are|is|were|was|have|has|that|which|about|on|from|"
         r"to|modified|created|edited|changed|with|over|above|under|below|larger|bigger|smaller|by|named|called)\b)")
_LIST = (rf"(?:(?:this|that)\s+(?:list|search|tab|selection|set)|the\s+(?:list|results|selection)|"
         rf"(?:the\s+|my\s+)?(?:attached|selected|open|shown)\s+{_FILES}|these\s+\d+(?:\s+{_FILES})?)")
_POINT = re.compile(rf"\b(?:{_IN}\s+(?:all\s+(?:of\s+)?)?(?:{_LIST}|(?:these|those|them)(?:\s+{_FILES})?{_NEXT})|{_LIST}|"
                    rf"(?:these|those)\s+{_FILES}|(?:these|those|them){_NEXT}|(?:in\s+)?here{_NEXT})", re.I)
_WHOLE = re.compile(r"\b(?:everywhere|all\s+(?:of\s+)?my\s+(?:files|documents|folders)|(?:the\s+|my\s+)?(?:whole|entire|full)\s+(?:workspace|computer|pc|"
                    r"laptop|disk|drive)|(?:in|across|from|search)\s+(?:the\s+|my\s+|this\s+)?workspace)\b", re.I)
_IN_WHOLE = re.compile(r"\b(?:in|across|from|through(?:out)?|on)\s+(?:the\s+|my\s+|this\s+)?(?:(?:whole|entire|full)\s+(?:workspace|computer|pc|laptop)|workspace)\b"
                       r"(?=\s*[?.!]*\s*$)", re.I)
_SAYS = r"(?:mentions?|talks?\s+(?:about|of)|discuss(?:es)?|says?(?:\s+(?:something|anything))?(?:\s+about)?|contains?|covers?|(?:are|is)\s+about|about)"
# What comes before the details or the subject once the files are settled: "which mention", "keep only", "filter to"
_LEAD = re.compile(rf"^(?:(?:please|now|ok|okay|and|so|then),?\s+)*(?:(?:keep|filter|narrow)(?:\s+(?:it|down|to|by|only|for|out))*\s+|"
                   rf"(?:(?:find|show|list|give|tell|me|which|what|any|the|only|just|all|ones?|files?|documents?|that)\s+)*{_SAYS}\s+)", re.I)


def points_here(text: str) -> bool:
    """Whether a line speaks of the list on screen."""
    return _POINT.search(text) is not None and not whole_workspace(text)


def whole_workspace(text: str) -> bool:
    """Whether a line asks for the whole workspace in its own words, whatever is attached."""
    return _WHOLE.search(text) is not None


def without_place(text: str) -> str:
    """Without "in the whole workspace", which says where to look and not for what."""
    return " ".join(_IN_WHOLE.sub(" ", text).split()) or text


def without_pointing(text: str) -> str:
    """The details or the subject left of a line about given files: "which of these mention bayes" -> "bayes"."""
    said = " ".join(_POINT.sub(" ", text).split()).strip(" ,.?!")
    return _LEAD.sub("", said, count=1).strip(" ,.?!") or said


__all__ = ["points_here", "whole_workspace", "without_place", "without_pointing"]
