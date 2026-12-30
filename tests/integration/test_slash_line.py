"""The "/" list in the command line, typed into a real prompt; what is read is the screen it draws."""
import threading
import time

from prompt_toolkit import PromptSession
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.styles import Style
import pytest

from syami.interface import slash
from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


class Wide(DummyOutput):
    def get_size(self):
        return Size(rows=30, columns=100)


@pytest.fixture
def line(coordinator, desktop):  # noqa: F811  `desktop` opens the workspace
    commands, keys = slash.Slash(lambda text: coordinator.suggest(text, chat=False)), KeyBindings()
    commands.bind(keys)
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=Wide(), key_bindings=keys, **commands.options())
        sent = []
        thread = threading.Thread(target=lambda: sent.append(session.prompt("> ", style=Style.from_dict(slash.STYLE))), daemon=True)
        thread.start()

        class Line:
            text = property(lambda self: session.default_buffer.text)
            result = sent

            def screen(self):
                drawn = session.app.renderer.last_rendered_screen
                return [] if drawn is None else ["".join(drawn.data_buffer[y][x].char for x in range(100)).rstrip() for y in range(drawn.height)]

            def type(self, text, until):
                pipe.send_text(text)
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    if until(self):
                        return self
                    time.sleep(0.02)
                raise AssertionError((self.text, self.screen()))
        yield Line()
        if thread.is_alive():
            session.app.loop.call_soon_threadsafe(lambda: session.app.exit(result=""))
            thread.join(3)


def on_screen(*words):
    return lambda line: all(any(word in row for row in line.screen()) for word in words)


def test_a_whole_instruction_is_put_together_and_sent(line):
    line.type("/", on_screen("/move", "Move files to a folder", "/copy", "/duplicates"))
    line.type("mo", lambda one: on_screen("/models")(one) and not on_screen("/copy")(one))
    line.type("\t", lambda one: one.text == "/move ")
    line.type("all markdown files", on_screen("all markdown files to which folder   Tab: next part"))
    line.type("\t", lambda one: one.text == "/move all markdown files to " and on_screen("Archive", "in files", "which folder   Pick a folder")(one))
    line.type("Ar\t", lambda one: one.text == "/move all markdown files to Archive")
    line.type("\r", lambda one: one.result == ["/move all markdown files to Archive"])


def test_enter_sends_what_is_written_and_a_picked_command_that_needs_more_stays(line):
    line.type("/mo\t", lambda one: one.text == "/move ")
    line.type("\rx to Arch", on_screen("Archive"))
    assert line.result == []
    line.type("\r", lambda one: one.result == ["/move x to Arch"])


def test_a_plain_line_has_no_list(line):
    line.type("notes about / kalman", lambda one: one.text == "notes about / kalman")
    assert len([row for row in line.screen() if row]) == 1


def test_tab_completes_the_first_word_without_a_slash(line):
    line.type("mo", lambda l: any("move   Tab" in row for row in l.screen()))
    line.type("\t", lambda l: l.text == "move ")
