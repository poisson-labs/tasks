"""The pretty style: the same facts in the same order as the plain style, drawn with Rich, with
questionary for `init`'s two menus (`docs/cli-look.md`, rule 16).

Colour has four meanings and no others: green, the command did what was asked (`ok`, `done`,
`passed`); yellow, it stopped short or cannot say (`stopped`, `refused`, `note:`); red, an
error or a failed check (`error:`, `not ready`); dim, secondary text.  A verdict word that is
neither good nor bad (`plan`) is bold with no colour, and a number is never coloured.  Only the
terminal's sixteen named colours, bold and dim are used, so the user's theme decides the shades.
A command printed for the user to copy is never hard-wrapped.  Questions and progress stay on
stderr, and a live display is removed when the work ends.  A table too wide for the terminal
moves a unit every cell repeats into its header, with nothing dropped.

`poisson_tasks.cli.main` makes this renderer only when the switch allows it (stdout and stderr
both terminals, `NO_COLOR` unset or empty, `CI` unset, `TERM` not `dumb`, a UTF-8 stdout, and
neither `--json` nor `--plain`), so nothing here needs a fallback of its own.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.padding import Padding
from rich.panel import Panel
from rich.progress import BarColumn, Progress, TextColumn
from rich.table import Table
from rich.text import Text

from poisson_tasks.cli import _format, _wrap
from poisson_tasks.cli._plain import command_width, continued_command
from poisson_tasks.cli._result import Bullets, Command, Levels, Part, Result, Row

TONE = {"good": "bold green", "neutral": "bold", "warn": "bold yellow", "bad": "bold red"}
MARK = {"ok": ("✓", "green"), "bad": ("✗", "bold red"), "warn": ("!", "yellow"),
        "note": ("·", "dim"), "refused": ("!", "yellow")}
WIDTH = 104
"""The widest the pretty style draws, so a wide terminal does not stretch its lines."""
SEPARATOR = " · "
"""What joins the items of a row such as `run` or `made with`: a line breaks only here."""


def print_wrapped(console: Console, prefix: Text, text: str, indent: int, *, style: str = "",
                  prog: str | None = None, keep: Sequence[str] = ()) -> None:
    """`prefix`, then `text` broken by `_wrap`'s rule at the console's width, each later line
    `indent` spaces in, in `style`: a note, an error or a line of the dialogue keeps its indent
    when it wraps, and no path, URL, command or quoted value in it is split."""
    lines = _wrap.lines(text, console.width, first=len(prefix.plain), indent=indent, prog=prog,
                        keep=keep) or [""]
    console.print(Text.assemble(prefix, (lines[0], style)), soft_wrap=True)
    for line in lines[1:]:
        console.print(Text(line, style=style), soft_wrap=True)


def make_console(stream: Any, *, stderr: bool = False) -> Console:
    console = Console(file=stream, stderr=stderr, color_system="standard", highlight=False,
                      emoji=False, legacy_windows=False)
    if console.width > WIDTH:
        console.width = WIDTH
    return console


class Pretty:
    pretty = True
    leave: type[BaseException] | None = None
    """In the guided session, what the word `quit` raises at a question (as `PlainUI.leave`)."""

    def __init__(self, prog: str, *, out: Console, err: Console) -> None:
        self.prog = prog
        self.stdout = out
        self.stderr = err
        self._session: Any = None
        self._output: Any = None

    # -- results --------------------------------------------------------------------------

    def show(self, result: Result) -> None:
        out = self.stdout
        # the verdict line wraps as the plain look's does, at its hanging indent (the word and
        # two spaces), never inside a path, a command or a quoted value
        print_wrapped(out, Text.assemble((result.verdict, TONE.get(result.tone, "bold")), "  "),
                      result.sentence, len(result.verdict) + 2, prog=self.prog)
        marked = any(isinstance(row, Row) and row.status for row in result.rows)
        width = out.width

        def one_line(row: Any) -> bool:
            # a label longer than 12 heads its own line, unless its value is short enough to
            # sit beside it: `as one command  <prog> doctor --show-command prints it`
            if len(row.label) <= 12:
                return True
            if isinstance(row, Bullets) or "\n" in row.value:
                return False
            return len(row.label) + 4 + (3 if marked else 0) + len(row.value) <= width

        # a row that stands apart takes two spaces after its label and widens no other row
        labels = [row.label for row in result.rows if isinstance(row, (Row, Bullets))
                  and one_line(row) and not (isinstance(row, Row) and row.apart)]
        label_width = max((len(label) for label in labels), default=0)

        def items(part: str, room: int) -> list[str]:
            # a value made of items joined by " · " breaks only between items, the separator
            # ending the line; an item longer than the line is wrapped on its own.  A line another
            # item may follow keeps room for the separator's mark
            lines: list[str] = []
            parts = part.split(SEPARATOR)
            for index, item in enumerate(parts):
                mark = 0 if index == len(parts) - 1 else len(SEPARATOR.rstrip())
                if lines and len(lines[-1]) + len(SEPARATOR) + len(item) + mark <= room:
                    lines[-1] += SEPARATOR + item
                    continue
                if lines:
                    lines[-1] += SEPARATOR.rstrip()
                lines += _wrap.lines(item, room - mark, prog=self.prog) or [""]
            return lines

        def emit(prefix: Text, value: str, indent: int, style: str = "") -> None:
            # wrapped at spaces, never inside a path, a URL or a quoted value; a word longer
            # than the line is left whole for the terminal to fold; the row's indent is kept
            room = max(10, width - indent)
            lines: list[str] = []
            for part in value.split("\n"):
                if SEPARATOR in part and len(part) > room:
                    lines += items(part, room)
                    continue
                lines += _wrap.lines(part, room, prog=self.prog) or [""]
            first = Text.assemble(prefix, (lines[0], style))
            out.print(first, soft_wrap=True)
            for line in lines[1:]:
                out.print(Text.assemble(" " * indent, (line, style)), soft_wrap=True)

        for row in result.rows:
            if isinstance(row, (Row, Bullets)) and not one_line(row):
                out.print(Text("  " + row.label, style="bold"))
                if isinstance(row, Row):
                    emit(Text("    "), row.value, 4)
                else:
                    for item in row.items:
                        emit(Text.assemble("    ", ("•", "dim"), " "), item, 6)
            elif isinstance(row, Row):
                prefix = Text("  ")
                if marked:
                    mark, style = MARK.get(row.status or "ok", MARK["ok"])
                    prefix.append(mark, style=style)
                    prefix.append("  ")
                prefix.append(row.label if row.apart else row.label.ljust(label_width),
                              style="dim")
                prefix.append("  ")
                value = row.value.replace(", ", "\n") if row.label == "wrote" else row.value
                emit(prefix, value, len(prefix.plain), "bold" if row.status == "bad" else "")
            elif isinstance(row, Bullets):
                prefix = Text("  " + ("   " if marked else ""))
                prefix.append(row.label.ljust(label_width), style="dim")
                prefix.append("  ")
                indent = len(prefix.plain)
                for index, item in enumerate(row.items):
                    head = prefix if index == 0 else Text(" " * indent)
                    emit(Text.assemble(head, ("•", "dim"), " "), item, indent + 2)
            elif isinstance(row, Levels):
                out.print()
                out.print(Padding(levels_table(row.cells, width=out.width - 2), (0, 0, 0, 2)))
                out.print()
            elif isinstance(row, Command):
                out.print(Text("  " + row.label, style="dim"))
                out.print(Text("\n".join(continued_command(row.argv, width=command_width(width)))),
                          soft_wrap=True)
        for part in result.document:
            out.print()
            if part.kind == "document":
                out.print(Text(str(part.body).rstrip("\n")), soft_wrap=True)
                continue
            out.print(Text(part.title, style="bold"))
            self._part(part)
        if result.next and (result.document or len(result.rows) > 3):
            out.print()
        for command in result.next:
            out.print(Text.assemble(("next: ", "dim"), (command, "bold")), soft_wrap=True)

    @staticmethod
    def _value(row: Row) -> Text:
        value = row.value
        if row.label == "wrote" and ", " in value:
            value = value.replace(", ", "\n")
        text = Text(value)
        if row.status == "bad":
            text.stylize("bold")
        return text

    def _part(self, part: Part) -> None:
        """A part of a result, each of its lines wrapped by `_wrap`'s rule at its own indent: a
        call, a JSON reply or a quoted value breaks between its members or not at all."""
        out = self.stdout
        width = out.width
        if part.kind == "quote":
            body = str(part.body).split("\n")
            inner = width - 2 - 4
            lines = [line for text in body for line in (_wrap.lines(text, inner) or [""])]
            if all(len(line) <= inner for line in lines):
                out.print(Padding(Panel(Text("\n".join(lines), no_wrap=True), box=box.ROUNDED,
                                        border_style="dim", padding=(0, 1)), (0, 0, 0, 2)))
            else:
                # a piece too long for the box is not cut to fit one: the lines go unboxed
                for text in body:
                    print_wrapped(out, Text("  "), text, 2)
        elif part.kind in ("text", "code", "lines"):
            body = (str(part.body).split("\n") if part.kind != "lines"
                    else [str(line) for line in part.body])
            for text in body:
                print_wrapped(out, Text("  "), text, 2, style="dim" if part.kind == "code" else "")
        elif part.kind == "tools":
            names = max((len(name) for name, _, _ in part.body), default=0)
            for name, params, needed in part.body:
                prefix = Text.assemble("  ", ("●" if needed else " "), "  ",
                                       (name.ljust(names), "bold" if needed else "dim"), "  ")
                print_wrapped(out, prefix, f"({params})", len(prefix.plain), style="dim")
            out.print(Text("  ● the reference solution calls it", style="dim"))
        elif part.kind == "steps":
            for index, (name, arguments, returns) in enumerate(part.body, 1):
                head = f"{index}."
                print_wrapped(out, Text(f"  {head} "), f"{name}({arguments})", 3 + len(head))
                print_wrapped(out, Text(" " * (3 + len(head)) + "→ ", style="dim"), str(returns),
                              5 + len(head), style="dim")
        elif part.kind == "answers":
            what_width = max((len(what) for what, _, _ in part.body), default=0)
            outcome_width = max((len(outcome) for _, outcome, _ in part.body), default=0)
            beside = 2 + what_width + 3 + outcome_width + 3
            for what, outcome, extra in part.body:
                prefix = Text.assemble("  ", what.ljust(what_width), "   ",
                                       (outcome.ljust(outcome_width),
                                        "bold green" if outcome == "passed" else "bold"))
                if not extra:
                    out.print(prefix)
                elif width - beside >= 24:
                    print_wrapped(out, prefix + Text("   "), extra, beside, style="dim")
                else:
                    # too narrow for a third column: the explanation goes under its row
                    out.print(prefix)
                    print_wrapped(out, Text("    "), extra, 4, style="dim")

    def help(self, parser: Any) -> None:
        """The same help argparse prints, from the same parser: the usage, the description,
        each group of flags with its help, then the examples and the exit codes."""
        import argparse

        out = self.stdout
        plain = argparse.HelpFormatter(parser.prog, width=out.width)
        usage = Text(parser.format_usage().rstrip())
        usage.stylize("dim", 0, len("usage:"))
        out.print(usage, soft_wrap=True)
        out.print()
        out.print(Text(" ".join(str(parser.description or "").split())))

        def block(title: str, rows: list[tuple[str, str]], strong: bool = True) -> None:
            out.print()
            out.print(Text(title, style="bold"))
            grid = Table.grid(padding=(0, 3))
            grid.add_column(no_wrap=True, style="bold" if strong else "")
            grid.add_column(overflow="fold")
            for left, right in rows:
                text = Text(right)
                at = right.rfind("(default")
                if at >= 0:
                    text.stylize("dim", at)
                grid.add_row(left, text)
            out.print(Padding(grid, (0, 0, 0, 2)))

        for group in parser._action_groups:
            rows: list[tuple[str, str]] = []
            for action in group._group_actions:
                if action.help is argparse.SUPPRESS:
                    continue
                if isinstance(action, argparse._SubParsersAction):
                    rows += [(choice.dest, choice.help or "") for choice in action._choices_actions]
                else:
                    rows.append((plain._format_action_invocation(action),
                                 " ".join(str(action.help or "").split())))
            if rows:
                block(f"{group.title}:", rows)
        for chunk in str(parser.epilog or "").strip().split("\n\n"):
            title, *lines = chunk.splitlines()
            rows = []
            for line in lines:
                left, _, right = line.strip().partition("  ")
                rows.append((left, right.strip()))
            block(title, rows, strong=title.startswith("examples"))

    def json(self, result: Result) -> None:
        sys.stdout.write(result.as_json())
        sys.stdout.flush()

    def raw(self, text: str) -> None:
        self.stdout.print(Text(text), soft_wrap=True)

    def error(self, message: str, next: Sequence[str] = ()) -> None:
        print_wrapped(self.stderr, Text.assemble(("error:", "bold red"), " "), message, 2,
                      prog=self.prog)
        for command in next:
            self.stderr.print(Text.assemble(("  next: ", "dim"), (command, "bold")),
                              soft_wrap=True)

    def note(self, message: str) -> None:
        print_wrapped(self.stderr, Text.assemble(("note:", "yellow"), " "), message, 2,
                      prog=self.prog)

    # -- the dialogue (all of it on stderr) --------------------------------------------------

    def _prompt_session(self) -> Any:
        if self._session is None:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.output import create_output

            self._output = create_output(stdout=sys.stderr)
            self._session = PromptSession(output=self._output)
        return self._session

    def _line(self, tokens: list[tuple[str, str]]) -> str:
        """One typed line, on stderr.  Ctrl-C raises, so the caller prints the stop line."""
        try:
            answer: str = self._prompt_session().prompt(tokens, style=_style())
        except EOFError:
            raise KeyboardInterrupt from None
        answer = answer.strip()
        if self.leave is not None and answer == "quit":
            raise self.leave
        return answer

    def intro(self, text: str) -> None:
        first, _, rest = text.partition(". ")
        wrapped = "\n".join(_wrap.lines(text, self.stderr.width, prog=self.prog))
        shown = Text(wrapped)
        if len(wrapped) == len(text):
            # each break took the place of one space, so the sentence's span is where it was
            bold = len(first) + (1 if rest else 0)
            shown.stylize("bold", 0, bold)
            shown.stylize("dim", bold)
        self.stderr.print(shown, soft_wrap=True)

    def gap(self) -> None:
        self.stderr.print()

    def say(self, text: str, status: str | None = None) -> None:
        if status in MARK:
            mark, style = MARK[status]
            print_wrapped(self.stderr, Text(f"   {mark} ", style=style), text, 5, prog=self.prog)
            return
        for line in text.split("\n"):
            if line:
                print_wrapped(self.stderr, Text("   "), line, 3, style="dim", prog=self.prog)
            else:
                self.stderr.print()

    def confirm(self, question: str, default: bool, *, indent: str = "") -> bool:
        preface, _, ask = question.rpartition(". ")
        if preface:
            print_wrapped(self.stderr, Text(indent), preface.replace("\n", " ") + ".",
                          len(indent), prog=self.prog)
        tokens = [("class:question", f"{indent}{ask} "),
                  ("class:instruction", "[Y/n] " if default else "[y/N] ")]
        while True:
            answer = self._line(tokens).lower()
            if not answer:
                return default
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            print_wrapped(self.stderr, Text(indent), "Answer y or n.", len(indent),
                          style="yellow")

    def choice(self, number: int | None, question: str, options: Sequence[tuple[str, str]],
               default: int) -> int:
        """A menu answered with the arrow keys; up to nine options each also take its number,
        as a single key.  questionary refuses a tenth single-key shortcut, so a longer menu (a
        run's episodes on setup's defaults, a card's sections, a tool file's tools) has none,
        and each option carries its number in its own words instead, as the plain look's do."""
        import questionary

        self.stderr.print()
        keyed = len(options) <= 9
        width = len(str(len(options)))
        choices = []
        for index, (label, note) in enumerate(options):
            title = label if keyed else f"{index + 1:>{width}}) {label}"
            choices.append(questionary.Choice(title, value=index,
                                              shortcut_key=str(index + 1) if keyed else False,
                                              description=note.replace("\n", " ") or None))
        self._prompt_session()
        menu = questionary.select(
            question, choices=choices, default=choices[default],
            qmark=f"{number}." if number is not None else "", pointer="❯", use_shortcuts=keyed,
            style=_question_style(),
            instruction=(f"(arrow keys or 1-{len(options)}, then Enter)" if keyed
                         else "(arrow keys, then Enter)"),
            output=self._output,
        )
        if self.leave is not None:
            self._quit_keys(menu.application)
        answer: int = menu.unsafe_ask()
        return answer

    def _quit_keys(self, menu: Any) -> None:
        """A menu has no line to type on, so in the session the four keys of `quit` leave it."""
        from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings

        keys = KeyBindings()

        @keys.add("q", "u", "i", "t")
        def leave(event: Any) -> None:
            event.app.exit(exception=self.leave)

        menu.key_bindings = merge_key_bindings([menu.key_bindings, keys])
        menu.timeoutlen = None  # however slowly they are typed

    def ask(
        self,
        number: int | None,
        question: str,
        default: str | None,
        *,
        hint: str | None = None,
        shown: str | None = None,
        validate: Callable[[str], str | None] | None = None,
    ) -> str:
        self.stderr.print()
        bracket = ([("class:instruction", f"[{shown if shown is not None else default}] ")]
                   if default is not None else [])
        head = f"{number}. {question}" if number is not None else f"   {question}"
        shown_bracket = bracket[0][1] if bracket else ""
        if hint or len(head) + 1 + len(shown_bracket) > self.stderr.width:
            # a question that does not fit beside its answer is printed above it, wrapped at
            # its indent, and the answer is asked on a line of its own
            print_wrapped(self.stderr, Text(""), head, 3, style="bold", prog=self.prog)
            for line in (hint or "").split("\n") if hint else []:
                if line:
                    print_wrapped(self.stderr, Text("   "), line, 3, style="dim", prog=self.prog)
                else:
                    self.stderr.print()
            tokens = [("class:question", "   › ")] + bracket
        else:
            tokens = [("class:question", head + " ")] + bracket
        while True:
            answer = self._line(tokens) or (default or "")
            problem = validate(answer) if validate else None
            if problem is None:
                return answer
            print_wrapped(self.stderr, Text("   "), problem, 3, style="yellow", prog=self.prog)
            tokens = [("class:question", "   › ")] + bracket

    @contextlib.contextmanager
    def status(self, text: str) -> Iterator[None]:
        with self.stderr.status(Text(text, style="dim"), spinner="dots", spinner_style="default"):
            yield

    def progress(self, *, total: int, arms: Sequence[tuple[str, int, int]],
                 folder: str) -> _Progress:
        return _Progress(self, total=total, arms=arms, folder=folder)


def _style() -> Any:
    from prompt_toolkit.styles import Style

    return Style([("question", "bold"), ("instruction", ""), ("", "")])


def _question_style() -> Any:
    import questionary

    # questionary's defaults colour the mark, the answer and the default option; none of those
    # colours means anything here, so each is set back to the terminal's own text colour.
    return questionary.Style([
        ("qmark", "fg:default bold"), ("question", "fg:default bold"),
        ("answer", "fg:default nobold"), ("pointer", "fg:default bold"),
        ("highlighted", "fg:default bold"), ("selected", "fg:default bg:default noreverse"),
        ("instruction", "fg:default"), ("text", "fg:default"), ("disabled", "fg:default"),
    ])


# ---------------------------------------------------------------------------
# the card's levels, and the over-wide table rule
# ---------------------------------------------------------------------------


BAR_WIDTH = 17


def _bar(estimate: float, low: float, high: float, width: int = BAR_WIDTH) -> Text:
    """The interval on a 0-to-1 track, so a wide interval looks wide."""
    def at(value: float) -> int:
        return round(value * (width - 1))

    point, start, end = at(estimate), at(low), at(high)
    text = Text()
    for index in range(width):
        if index == point:
            text.append("●", style="bold")
        elif index == start:
            text.append("├")
        elif index == end:
            text.append("┤")
        elif start < index < end:
            text.append("─")
        else:
            text.append("·", style="dim")
    return text


def _levels_table(cells: Sequence[Mapping[str, Any]], *, units_in_cells: bool) -> Table:
    table = Table(box=box.SIMPLE_HEAD, pad_edge=False, header_style="dim", border_style="dim",
                  show_edge=False)
    table.add_column("level", no_wrap=True)
    table.add_column("strict pass@1", justify="right", no_wrap=True)
    table.add_column("95% interval", no_wrap=True)
    table.add_column("0 " + "·" * (BAR_WIDTH - 4) + " 1", no_wrap=True)
    table.add_column("leaky", justify="right", no_wrap=True)
    table.add_column("overshoot", justify="right", no_wrap=True)
    table.add_column("tasks" if units_in_cells else "tasks × attempts", no_wrap=True)
    for cell in cells:
        planned = int(cell["tasks_planned"])
        attempts = int(cell.get("attempts") or 1)
        if cell["state"] == "not run":
            times = f"0 of {planned}" + (" tasks" if units_in_cells else "")
            table.add_row(str(cell["arm_id"]), "", "", "", "", "",
                          Text(f"{times}\nnot run", style="yellow"))
            continue
        tasks = int(cell["tasks"])
        if units_in_cells:
            times = (f"{tasks} of {planned} tasks" if cell["state"] == "incomplete"
                     else _format.plural(tasks, "task"))
            times += f" × {_format.plural(attempts, 'attempt')}"
        else:
            times = (f"{tasks} of {planned}" if cell["state"] == "incomplete" else str(tasks))
            times += f" × {attempts}"
        times_cell: Any = times
        if cell["state"] == "incomplete":
            times_cell = Text(f"{times}\nincomplete", style="yellow")
        low, high = cell["interval"]
        table.add_row(
            str(cell["arm_id"]), Text(_format.rate(cell["pass_at_1"]), style="bold"),
            _format.interval(low, high), _bar(cell["pass_at_1"], low, high),
            _format.rate(cell["leaky_at_1"]), _format.rate(cell["overshoot"]), times_cell,
        )
    return table


def _natural_width(table: Table, width: int) -> int:
    """How wide the table draws when nothing in it is wrapped or cut."""
    with open(os.devnull, "w") as sink:
        measured = Console(width=max(width, 20), file=sink, color_system=None)
        return int(table.__rich_measure__(measured, measured.options).maximum)


def levels_table(cells: Sequence[Mapping[str, Any]], *, width: int) -> Any:
    """The card's levels for a terminal `width` columns wide.  When the table with its units in
    every cell (`10 tasks × 1 attempt`) would be wider than the terminal, the units move into the
    header (`tasks × attempts`) and the figures stay; when even that is
    wider, the levels are printed as the plain style prints them, one wrapped line each, so
    nothing is cut."""
    table = _levels_table(cells, units_in_cells=True)
    if _natural_width(table, width) <= width:
        return table
    table = _levels_table(cells, units_in_cells=False)
    if _natural_width(table, width) <= width:
        return table
    from poisson_tasks.cli._plain import level_line

    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column(overflow="fold")
    for cell in cells:
        grid.add_row(str(cell["arm_id"]), level_line(cell))
    return grid


# ---------------------------------------------------------------------------
# progress: one bar per level, the passes counted, removed when the run ends
# ---------------------------------------------------------------------------


class _Progress:
    """One bar per arm and one summary line, drawn on stderr and removed when the run ends, so
    what stays on screen is the plan and then the verdict.  Each arm's passes are counted from
    its `traces.jsonl` as lines are appended."""

    def __init__(self, ui: Pretty, *, total: int, arms: Sequence[tuple[str, int, int]],
                 folder: str) -> None:
        self.ui = ui
        self.total = max(1, total)
        self.folder = Path(folder)
        self.started = time.monotonic()
        self.bars = Progress(
            TextColumn("  {task.description}"),
            BarColumn(bar_width=30, style="dim", complete_style="default",
                      finished_style="default"),
            TextColumn("{task.completed:>3.0f}/{task.total:.0f}"),
            TextColumn("{task.fields[passed]}", style="dim"),
            console=ui.stderr,
        )
        self.tasks: dict[str, Any] = {}
        self.offsets: dict[str, int] = {}
        self.passed: dict[str, int] = {}
        self.done: dict[str, int] = {}
        for arm, count, kept in arms:
            self.done[arm] = kept
            self.passed[arm] = 0
            self.tasks[arm] = self.bars.add_task(arm, total=count, completed=kept, passed="")
        self.so_far = ""
        self.live = Live(Group(self.bars, self), console=ui.stderr, transient=True,
                         refresh_per_second=12)

    def __rich__(self) -> Text:
        """The summary line, its clock read each time the display is drawn, so it goes on while
        no attempt ends."""
        return Text(f"  {self.so_far} · {_format.duration(time.monotonic() - self.started)}",
                    style="dim")

    def __enter__(self) -> _Progress:
        for arm in self.tasks:
            self._count(arm)
        self._summarise(0)
        self.live.start()
        return self

    def _count(self, arm: str) -> None:
        """The passes recorded in the arm's traces since the last look."""
        name = arm.replace("/", "-").replace(":", "-").replace("@", "-")
        path = self.folder / name / "traces.jsonl"
        try:
            size = path.stat().st_size
        except OSError:
            return
        offset = self.offsets.get(arm, 0)
        if size < offset:
            offset, self.passed[arm] = 0, 0
        with path.open("rb") as handle:
            handle.seek(offset)
            chunk = handle.read()
        lines = chunk.split(b"\n")
        whole = lines[:-1]
        self.offsets[arm] = offset + sum(len(line) + 1 for line in whole)
        for line in whole:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or not row.get("ok"):
                continue
            traces = row.get("traces") or []
            if not traces:
                continue
            reward = (traces[0].get("rewards") or {}).get("strict")
            score = reward.get("score") if isinstance(reward, dict) else reward
            if score == 1:
                self.passed[arm] += 1

    def _summarise(self, done: int, spent: str = "") -> None:
        self.so_far = f"{done}/{self.total} episodes{spent}"

    def advance(self, event: Mapping[str, Any]) -> None:
        arm = str(event.get("arm", ""))
        if arm in self.tasks:
            self.done[arm] += 1
            self._count(arm)
            passed = self.passed[arm]
            self.bars.update(self.tasks[arm], completed=self.done[arm],
                             passed=f"{passed} passed" if passed else "")
        self._summarise(int(event.get("episodes_done", 0)), _format.used_so_far(event))

    def __exit__(self, *exc: object) -> None:
        self.live.stop()

