"""M1 spike 4: a disposable conversational REPL mock-up using Rich only (already installed as a
transitive dependency; prompt_toolkit is not installed and was not added). Not product code:
no search, no file operations, canned data only.

Shows: a conversational turn, a clarification with numbered choices, a result set with a handle
(R1), a reference follow-up, an operation preview, a typed confirmation, progress, a report.

Interactive (try it in Windows Terminal and in the legacy console):
    .venv\\Scripts\\python spikes\\m1\\cli\\rich_repl_demo.py
Scripted (records the rendered session to spikes/m1/results/cli_demo.{txt,html}):
    .venv\\Scripts\\python spikes\\m1\\cli\\rich_repl_demo.py --script
"""
from __future__ import annotations

import io
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich.text import Text

SCRIPT = ["find my notes about transformers", "1", "move the first two to Archive\\ML", "yes", "/exit"]
RESULTS = Path(__file__).resolve().parents[1] / "results"

FILES = [
    ("Transformers notes.md", r"D:\Study\ML", "modified 2026-11-28", "content"),
    ("attention-is-all-you-need.pdf", r"D:\Study\Papers", "created 2026-10-02", "content"),
    ("transformer_lab.ipynb", r"D:\Study\ML\labs", "modified 2026-09-15", "content"),
    ("[red]not markup[/] notes.txt", r"D:\Study\Odd [names]", "created 2026-08-01", "name"),  # hostile name
]


class Session:
    def __init__(self, console: Console, scripted: bool):
        self.c = console
        self.scripted = scripted
        self.inputs = iter(SCRIPT)
        self.handles: dict[str, list[tuple]] = {}

    def ask(self, prompt: str) -> str:
        if self.scripted:
            answer = next(self.inputs)
            self.c.print(Text(prompt, style="bold cyan") + Text(answer))
            return answer
        return self.c.input(Text(prompt, style="bold cyan"))

    def assistant(self, text: str) -> None:
        self.c.print(Text("syami ", style="bold magenta") + Text.from_markup(text))

    def run(self) -> None:
        self.c.print(Panel.fit("Syami (spike mock-up)  ·  local only  ·  /help  /undo  /exit", style="dim"))
        while True:
            line = self.ask("you › ").strip()
            if line in ("/exit", "exit", ""):
                self.assistant("Bye.")
                return
            if line.startswith("find"):
                self.clarify_and_search()
            elif line.startswith("move"):
                self.preview_and_run()
            else:
                self.assistant("I can search and organise files. Try: find my notes about transformers")

    def clarify_and_search(self) -> None:
        self.assistant("Do you mean when the notes were [bold]created[/] or last [bold]modified[/]? It changes the results.")
        for i, opt in enumerate(["Any date (no date filter)", "Created recently", "Modified recently"], 1):
            self.c.print(f"   [bold]{i}[/] {opt}")
        choice = self.ask("you › ")
        self.assistant(f"Searching: [italic]notes about transformers[/]  (choice {choice})")
        table = Table(title=f"R1 · {len(FILES)} results · ranked by relevance (not a complete list)", title_justify="left", expand=False)
        table.add_column("#", justify="right")
        table.add_column("Name", style="bold", overflow="fold")
        table.add_column("Folder", overflow="fold")
        table.add_column("Date")
        table.add_column("Matched")
        for i, (name, folder, date, how) in enumerate(FILES, 1):
            table.add_row(str(i), escape(name), escape(folder), date, how)  # filenames are data, never markup
        self.c.print(table)
        self.handles["R1"] = FILES

    def preview_and_run(self) -> None:
        picked = self.handles.get("R1", [])[:2]
        table = Table(title="Plan T1 · move 2 files · nothing has changed yet", title_justify="left")
        table.add_column("#", justify="right")
        table.add_column("From", overflow="fold")  # a preview never truncates a path
        table.add_column("To", overflow="fold")
        table.add_column("Check")
        for i, (name, folder, *_rest) in enumerate(picked, 1):
            table.add_row(str(i), escape(f"{folder}\\{name}"), escape(f"D:\\Archive\\ML\\{name}"), "[green]ok[/]")
        self.c.print(table)
        self.c.print("   [dim]Creates folder D:\\Archive\\ML. Same drive: each move is a single rename. Undo: /undo.[/]")
        answer = self.ask("Type [yes] to run plan T1, anything else cancels › ")
        if answer.strip().lower() != "yes":
            self.assistant("Cancelled. Nothing was changed.")
            return
        with Progress(TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn(),
                      console=self.c, transient=not self.scripted) as progress:
            task = progress.add_task("Moving", total=len(picked))
            for _ in picked:
                time.sleep(0.4)
                progress.advance(task)
        self.assistant("[green]Done.[/] 2 moved, 0 skipped, 0 failed. Undo with /undo (task T1).")


def main() -> None:
    scripted = "--script" in sys.argv
    if scripted:
        console = Console(record=True, width=100, force_terminal=True, color_system="truecolor", file=io.StringIO())
    else:
        console = Console()
    Session(console, scripted).run()
    if scripted:
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / "cli_demo.txt").write_text(console.export_text(clear=False), encoding="utf-8")
        (RESULTS / "cli_demo.html").write_text(console.export_html(), encoding="utf-8")
        print("recorded:", RESULTS / "cli_demo.txt")
    else:
        console.print(f"[dim]terminal: legacy_windows={console.legacy_windows} color={console.color_system} "
                      f"encoding={console.encoding} size={console.size}[/]")


if __name__ == "__main__":
    main()
