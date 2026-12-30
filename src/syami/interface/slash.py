"""The "/" list in the command line: commands under the input, and after one is chosen what is still to be written, behind the
cursor, with what is asked for now marked. What it says comes from application/commands.py, as in the window. Without a "/", Tab completes the first word: "mo" to "move"."""
from __future__ import annotations

from collections.abc import Callable, Iterable
import logging
from typing import Any

from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition, has_completions
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.processors import AfterInput

logger = logging.getLogger(__name__)

STYLE = {"completion-menu": "bg:#1c1b20 #cccccc", "completion-menu.completion": "bg:#1c1b20 #dddddd", "completion-menu.completion.current": "noreverse bg:#3A2160 #ffffff",
         "completion-menu.meta.completion": "bg:#1c1b20 #8a8a8a", "completion-menu.meta.completion.current": "bg:#3A2160 #ffffff",
         "scrollbar.background": "bg:#2b2a30", "scrollbar.button": "bg:#6b6b6b",
         "syami.later": "#8a8a8a", "syami.now": "bg:#3A2160 #ffffff"}


class Slash(Completer):
    def __init__(self, suggest: Callable[[str], dict[str, Any] | None]):
        self._suggest = suggest
        self._for, self._last = "", None

    def of(self, text: str) -> dict[str, Any] | None:
        if not text.startswith("/") and not (2 <= len(text) < 12 and text.isalpha()):
            return None
        if text != self._for:
            try:
                self._for, self._last = text, self._suggest(text)
            except Exception as error:  # a courtesy: never in the way of typing
                logger.debug("No suggestions (%s).", type(error).__name__)
                self._for, self._last = text, None
        return self._last

    def get_completions(self, document: Document, complete_event: CompleteEvent) -> Iterable[Completion]:
        found = self.of(document.text) if document.is_cursor_at_the_end else None
        for row in (found or {}).get("rows") or (found or {}).get("picks") or ():
            yield Completion(row["insert"], start_position=-len(document.text), display=f"/{row['name']}" if "does" in row else row["name"],
                             display_meta=row.get("does") or row.get("where"))

    def bind(self, keys: KeyBindings) -> None:
        typing = Condition(lambda: _text().startswith("/"))

        @keys.add("tab", filter=typing)
        def _(event) -> None:
            buffer, found = event.current_buffer, self.of(event.current_buffer.text) or {}
            rows = found.get("rows") or found.get("picks")
            if buffer.complete_state is not None and buffer.complete_state.current_completion is not None:
                return buffer.complete_next()  # one is written already: the one after it
            if text := rows[0]["insert"] if rows else found.get("next"):
                buffer.document = Document(text)
                buffer.start_completion()

        @keys.add("tab", filter=Condition(lambda: bool((self.of(_text()) or {}).get("rest"))))
        def _(event) -> None:  # "mo" is "move "
            event.current_buffer.insert_text(self.of(event.current_buffer.text)["rest"])

        @keys.add("enter", filter=typing & Condition(lambda: (self.of(_text()) or {}).get("wait", False)))
        def _(event) -> None:  # "/move ": there is more to write
            event.current_buffer.complete_state = None
            event.current_buffer.start_completion()

        @keys.add("escape", filter=typing & has_completions, eager=True)
        def _(event) -> None:
            event.current_buffer.cancel_completion()

    def options(self) -> dict[str, Any]:
        """For PromptSession. The space for the list is only there while there is one."""
        return {"completer": self, "complete_in_thread": False, "input_processors": [AfterInput(self._ghost)],
                "complete_while_typing": Condition(lambda: bool((found := self.of(_text())) and (found.get("rows") or found.get("picks"))))}

    def _ghost(self) -> list[tuple[str, str]]:
        """What is still to be written, behind the cursor: " to which folder"."""
        found = self.of(_text())
        if found and found.get("rest"):
            return [("class:syami.later", found["rest"].rstrip() + "   Tab")]
        if not found or "form" not in found:
            return []
        parts, now = [], next(i for i, p in enumerate(found["form"]) if p["state"] == "now")
        for part in found["form"][now + (not found["empty"]):]:
            style = "class:syami.now" if part["state"] == "now" else "class:syami.later"
            parts += [("", " ")] * bool(parts or not found["empty"] and not _text().endswith(" ")) + [(style, part["text"])]
        if found["empty"] and found["hint"]:
            parts.append(("class:syami.later", "   " + found["hint"].replace("**", "")))
        elif found["next"]:
            parts.append(("class:syami.later", "   Tab: next part"))
        return parts


def _text() -> str:
    from prompt_toolkit.application import get_app

    return get_app().current_buffer.text
