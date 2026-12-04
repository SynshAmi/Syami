"""The structured application request (ASSISTANT_TASKS_MODELS §4).

Every route produces one: the deterministic fast path and slash commands now, the local LLM later
(D-061, D-089). Deterministic session code validates and executes it; nothing here does I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class RequestKind(str, Enum):
    SEARCH = "search"
    REFINE_SEARCH = "refine_search"
    TASK = "task"
    REFERENCE_ACTION = "reference_action"
    ANSWER = "answer"
    APPROVE = "approve"
    REJECT = "reject"
    CANCEL = "cancel"
    UNDO = "undo"
    COMMAND = "command"
    OUT_OF_SCOPE = "out_of_scope"
    CHAT = "chat"


class Source(str, Enum):
    """Where the request came from. Every source passes the same validation (T9)."""
    COMMAND = "command"  # a slash command
    FAST_PATH = "fast_path"  # the deterministic router
    LLM = "llm"


@dataclass(frozen=True)
class Request:
    kind: RequestKind
    source: Source
    text: str = ""  # the user's words, unchanged
    search_text: str | None = None  # SEARCH and REFINE_SEARCH: what the planner plans (§5.4)
    command: str | None = None  # COMMAND: the command name without "/" (help, status, folders, ...)
    args: tuple[str, ...] = ()  # COMMAND arguments; REFERENCE_ACTION: the action and item numbers
    answers: tuple[int, ...] = ()  # ANSWER: the chosen option (1-based) for each pending question
    task: str | None = None  # TASK: the action word the user used (move, copy, delete, ...)
    everywhere: bool = False  # SEARCH: across every workspace, asked for explicitly (D-094); else the active one
    free_form: bool = False  # SEARCH from the fast path that is not certainly a plain search: the interpreter reads it
