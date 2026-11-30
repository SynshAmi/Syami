"""Whitelisted, typed LanceDB filter expressions (S4 task 5; D-028 item 4, D-049).

Callers never pass SQL text. Each condition names a whitelisted column, an operator and a typed
value; the builder renders escaped literals. Searches always prefilter (the store enforces it).
"""
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import math
from typing import Any

# Column -> Python type of its values. Folder paths are not filterable here: folder filters
# resolve to a document-id set in SQLite (D-049).
FILTERABLE: dict[str, type] = {
    "document_id": int,
    "extension": str,
    "size": int,
    "created_at": float,
    "modified_at": float,
}
OPERATORS = {"eq": "=", "ge": ">=", "le": "<=", "gt": ">", "lt": "<", "in": "IN"}


class FilterError(ValueError):
    """A condition names an unknown column or operator, or has a value of the wrong type."""


class MatchesNothing(Exception):
    """The filter can match no row (an empty IN set); the search returns no results without running."""


@dataclass(frozen=True)
class Condition:
    column: str
    op: str
    value: Any


def _literal(column: str, value: Any) -> str:
    kind = FILTERABLE[column]
    if isinstance(value, bool):
        raise FilterError(f"{column}: booleans are not valid values")
    if kind is int:
        if not isinstance(value, int):
            raise FilterError(f"{column}: expected an integer, got {type(value).__name__}")
        return str(int(value))
    if kind is float:
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise FilterError(f"{column}: expected a finite number")
        return repr(float(value))
    if not isinstance(value, str) or "\x00" in value:
        raise FilterError(f"{column}: expected text")
    return "'" + value.replace("'", "''") + "'"


_COMPARE = {
    "eq": lambda a, b: a == b, "ge": lambda a, b: a >= b, "le": lambda a, b: a <= b,
    "gt": lambda a, b: a > b, "lt": lambda a, b: a < b,
}


def holds(conditions: Sequence[Condition], values: dict[str, Any]) -> bool:
    """Evaluate the conditions on authoritative values (SQLite), with the same meaning as render().

    Extensions compare case-insensitively, as they are stored in lower case in LanceDB.
    """
    for condition in conditions:
        if condition.column not in FILTERABLE or condition.op not in OPERATORS:
            raise FilterError(f"unsupported condition {condition}")
        actual = values.get(condition.column)
        if actual is None:
            return False
        if condition.column == "extension":
            actual = str(actual).lower()
        if condition.op == "in":
            wanted = {str(v).lower() if condition.column == "extension" else v for v in condition.value}
            if actual not in wanted:
                return False
            continue
        expected = condition.value.lower() if condition.column == "extension" else condition.value
        if not _COMPARE[condition.op](actual, expected):
            return False
    return True


def render(conditions: Sequence[Condition]) -> str | None:
    """The conditions joined by AND, or None when there are none. Raises MatchesNothing for an empty IN."""
    parts = []
    for condition in conditions:
        if condition.column not in FILTERABLE:
            raise FilterError(f"column {condition.column!r} is not filterable")
        if condition.op not in OPERATORS:
            raise FilterError(f"operator {condition.op!r} is not supported")
        if condition.op == "in":
            values = list(condition.value) if isinstance(condition.value, Iterable) and \
                not isinstance(condition.value, (str, bytes)) else None
            if values is None:
                raise FilterError(f"{condition.column}: 'in' needs a collection of values")
            if not values:
                raise MatchesNothing(condition.column)
            rendered = ", ".join(_literal(condition.column, v) for v in dict.fromkeys(values))
            parts.append(f"{condition.column} IN ({rendered})")
        else:
            parts.append(f"{condition.column} {OPERATORS[condition.op]} {_literal(condition.column, condition.value)}")
    return " AND ".join(parts) or None
