"""The command's parser: ten verbs, help a stranger can act on, abbreviations refused.

Every verb's help gives a description, help on every argument and at least one example that starts
with the prog (`docs/cli-look.md`, rule 2).  Building the parser imports no module that needs the
tokenizer file or `verifiers`, so `--help` works in any environment.  `init`'s settings flags are
the library's own table (`config.INIT_FLAGS`), each recorded in the order it was typed and handed to
the library as typed, so a value the library refuses is refused in the library's words.
"""

from __future__ import annotations

import argparse
import difflib
import inspect
import math
import re
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from poisson_tasks import cards, config
from poisson_tasks.cli._result import Usage

_UI: list[Any] = []
"""The renderer `main` chose, read by `print_help`; empty before `main` runs."""

VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "holdout",
         "doctor")


def _port(text: str) -> int:
    """`serve --port`: a whole number from 0 to 65535."""
    try:
        value = int(text)
    except ValueError:
        value = -1
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError(f"takes a port, a whole number from 0 to 65535, not "
                                         f"{text}")
    return value


def _one_or_more(text: str) -> int:
    """`test`'s counts (`--attempts`, `--jobs`, `--tasks-per-level`): a whole number, 1 or
    more."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"takes a whole number, 1 or more, not {text}")
    return value


def _share(text: str) -> str:
    """`test --require`: a share from 0 to 1, written as a decimal.  The text is kept as typed,
    so the gate compares the decimal itself and never a float of it."""
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite() or not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"takes a share from 0 to 1, as 0.9, not {text}")
    return text


def _seconds(text: str) -> float:
    """`test --timeout`: a number of seconds above 0."""
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"takes a number of seconds above 0, as 300, not {text}")
    return value


def _change(text: str) -> float:
    """`export --accept`: a change above 0 and below 1."""
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if not 0 < value < 1:
        raise argparse.ArgumentTypeError(f"takes a change between 0 and 1, as 0.10, not {text}")
    return value


def set_ui(ui: Any) -> None:
    _UI[:] = [ui]


class _Formatter(argparse.HelpFormatter):
    """argparse's own formatter, except that the examples and the exit codes are kept as
    written, one per line."""

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        if text.lstrip().startswith(("examples:", "exit codes:")):
            return "\n".join(indent + line for line in text.splitlines())
        return super()._fill_text(text, width, indent)


class Parser(argparse.ArgumentParser):
    """A command-line mistake is one `error:` line, exit 2; the help is drawn by the renderer."""

    def error(self, message: str) -> Any:
        raise Usage(_plain_words(message))

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> Any:
        """argparse's own, once the words are read for an option there is none of: argparse says
        first which required option is missing, and never that one was misspelled."""
        words = list(sys.argv[1:] if args is None else args)
        self._refuse_unknown(words)
        return super().parse_known_args(words, namespace)

    def _refuse_unknown(self, words: Sequence[str]) -> None:
        """Refuse the first `--word` that is not an option here, with the one it is closest to.  A
        word with a space in it is a value to argparse, and so is every word after `--`; the words
        after a verb are the verb's own parser's to read."""
        known = self._option_string_actions
        for word in words:
            if word == "--" or (self._subparsers is not None and not word.startswith("-")):
                return
            name = word.partition("=")[0]
            if not word.startswith("--") or " " in word or name in known:
                continue
            close = difflib.get_close_matches(name, known, n=1)
            self.error(f"{name} is not an option of {self.prog}; " + (
                f"did you mean {close[0]}?" if close else f"{self.prog} --help lists them"))

    def print_help(self, file: Any = None) -> None:
        # either look draws the help on stdout: the plain look's is argparse's own text, which it
        # wraps only on a terminal
        if _UI and file in (None, sys.stdout):
            _UI[0].help(self)
        else:
            super().print_help(file)


def _plain_words(message: str) -> str:
    """argparse's message in plain words: no quoted Python list of choices."""
    match = re.match(r"argument (\S+): invalid choice: '(.*)' \(choose from (.*)\)$", message)
    if match:
        where, given, choices = match.groups()
        names = [choice.strip().strip("'") for choice in choices.split(",")]
        what = "a command" if where == "command" else f"a value {where} takes"
        return f'"{given}" is not {what}; it is one of ' + _listed(names)
    return message


def _listed(names: Sequence[str]) -> str:
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]


_OPPOSITES = (("--controls", "--no-controls"), ("--fetch", "--no-fetch"),
              ("--check-key", "--no-check-key"))


def _refuse_opposite(parser: Any, option: str, given: Sequence[str]) -> None:
    """Refuse an option beside the one that says the opposite, whichever comes first: one of the
    two would be ignored."""
    for pair in _OPPOSITES:
        if option in pair and any(other in pair and other != option for other in given):
            parser.error(f"{pair[0]} and {pair[1]} say opposite things; give one of them")


class _YesNo(argparse.Action):
    """An option and the one that says the opposite: `True` and `False` under one name."""

    def __call__(self, parser: Any, namespace: Any, values: Any, option_string: Any = None) -> None:
        (yes, no), = [pair for pair in _OPPOSITES if option_string in pair]
        held = getattr(namespace, self.dest)
        if held is not None:
            _refuse_opposite(parser, str(option_string), [yes if held else no])
        setattr(namespace, self.dest, option_string == yes)


class _Setting(argparse.Action):
    """One of init's settings flags, recorded in the order typed as `(flag, value)`."""

    def __call__(self, parser: Any, namespace: Any, values: Any, option_string: Any = None) -> None:
        settings = getattr(namespace, "settings", None)
        if settings is None:
            settings = []
            namespace.settings = settings
        _refuse_opposite(parser, str(option_string), [flag for flag, _ in settings])
        settings.append((option_string, None if self.nargs == 0 else values))


_SETTING_HELP: dict[str, str] = {
    "--provider": "the provider: openai, anthropic, ollama, vllm or openai-compatible",
    "--model": "the model's name, as the provider spells it",
    "--base-url": "the endpoint; required for openai-compatible, else the preset's",
    "--api-key-env": 'the variable that holds the key; "" for none',
    "--allow-plain-http-key": "send the key over plain http to another machine",
    "--price": "the price, dollars per million tokens: input, cached input, output",
    "--price-read-on": "the date the prices were read, as 2026-09-25",
    "--no-price": "no price: the cap is then in tokens",
    "--recipe": "what to measure: first-look, card or custom, or a recipe your tools reach",
    "--measure": "an alias of --recipe, kept for one release",
    "--knob": "with --recipe custom: depth, distractor, timeouts, ratelimits or baddata",
    "--levels": "with --recipe custom: the levels, comma-separated",
    "--dial": "with --recipe custom, in place of --knob and --levels: DIAL=LEVEL,LEVEL, one dial "
              "of a plan of several and its levels; repeatable",
    "--controls": "with --recipe custom: add the control arms",
    "--no-controls": "with --recipe custom: no control arms",
    "--strictness": "with --recipe custom: strict or leaky",
    "--tasks-per-level": "how many tasks per level",
    "--seeds": "the tasks' seeds, as 1-300,404, instead of --tasks-per-level",
    "--split": "which tasks: eval to test on, or train to train on",
    "--attempts": "how many attempts at each task",
    "--generator-version": "the label that enters every task id",
    "--temperature": "the decoding's temperature",
    "--top-p": 'the decoding\'s top-p, or "not sent"',
    "--reasoning-effort": 'the decoding\'s reasoning effort, or "not sent"',
    "--max-tokens": 'the decoding\'s token limit per reply, or "not sent"',
    "--spend-cap": "stop the run once it has spent this many dollars",
    "--token-cap": "stop the run once it has used this many tokens",
    "--max-model-calls": "the model calls allowed per episode",
    "--concurrency": "how many episodes run at once",
    "--runs-dir": "where runs are kept",
    "--tasks-dir": "where generate writes its files",
    "--own-file": "your own tools: the tool file, an OpenAI tools file, an MCP tool list or an "
                  "OpenAPI document, beside tasks.toml",
    "--own-format": "with --own-file: auto, openai, mcp or openapi",
    "--own-name": "with --own-file: the set's name, shown on the card",
    "--own-read": "with --own-file: a tool whose effect the file does not say is a read; "
                  "repeatable",
    "--own-write": "with --own-file: a tool whose effect the file does not say is a write; "
                   "repeatable",
    "--own-intent": "with --own-file: TOOL=TEXT, what a request says instead of the tool's "
                    "name; repeatable",
    "--own-flow": "with --own-file: FROM.FIELD:TO.PARAM, a value from one tool's output into "
                  "another's input, which depth and shape need; repeatable",
}
_OWN_METAVARS = {"--own-file": "PATH", "--own-format": "NAME", "--own-name": "NAME",
                 "--own-read": "TOOL", "--own-write": "TOOL", "--own-intent": "TOOL=TEXT",
                 "--own-flow": "FROM.FIELD:TO.PARAM"}


_SWITCH_DEFAULTS: dict[str, str] = {
    "--allow-plain-http-key": "refuse",
    "--no-price": "the price table's, for a model it holds; else none",
    "--controls": "no control arms",
    "--no-controls": "no control arms",
}
"""What happens without each of init's switches.  A negative switch names its positive's
default."""


def _default_words(flag: Any) -> str:
    if flag.flag in config.INIT_FLAG_ALIASES:
        return f" (default: {config.INIT_FLAG_ALIASES[flag.flag]}'s)"
    if flag.type == "switch":
        return f" (default: {_SWITCH_DEFAULTS[flag.flag]})"
    if flag.flag == "--own-name":
        return " (default: the file's name)"
    if flag.flag.startswith("--own-"):
        return " (default: none)" if flag.default is None else f" (default: {flag.default})"
    if flag.default is None:
        if flag.flag in ("--model", "--base-url", "--api-key-env"):
            return " (default: the preset's; no default for openai-compatible)"
        if flag.flag == "--levels":
            return " (default: every level of the knob)"
        if flag.flag == "--spend-cap":
            return " (default: the larger of $1.00 and twice the estimate)"
        if flag.flag == "--token-cap":
            return " (default: 2,000,000 without a price)"
        if flag.flag == "--price":
            return " (default: the price table's, for a model it holds; else none)"
        return " (default: none)"
    return f" (default: {flag.default})"


def _add_setting_flags(parser: Parser) -> None:
    for flag in config.INIT_FLAGS:
        help_text = _SETTING_HELP.get(flag.flag, flag.key) + _default_words(flag)
        if flag.type == "switch":
            parser.add_argument(flag.flag, action=_Setting, nargs=0, help=help_text)
        else:
            metavar = {"integer": "N", "number": "X", "integers": "L,L,…", "prices": "I,C,O",
                       "dials": "DIAL=L,L", "seeds": "S,S-S,…",
                       "date": "DATE", "choice": "NAME", "text": "TEXT"}.get(flag.type, "VALUE")
            if flag.flag == "--base-url":
                metavar = "URL"
            parser.add_argument(flag.flag, action=_Setting, metavar=metavar, help=help_text)
    for flag in config.OWN_INIT_FLAGS:
        help_text = _SETTING_HELP.get(flag.flag, flag.key) + _default_words(flag)
        parser.add_argument(flag.flag, action=_Setting, metavar=_OWN_METAVARS[flag.flag],
                            help=help_text)
    parser.add_argument("--mcp-command", metavar="CMD", default=None,
                        help="your own tools from an MCP server: the command that starts it over "
                             "stdio; it is started once, with your consent (--yes is consent), to "
                             "list its tools into tools.mcp.json beside tasks.toml, and stopped; "
                             "the command itself is kept nowhere (default: none)")


def _common(parser: Parser, *, top: bool) -> None:
    """The flags every verb takes, before or after the verb.  On a verb they are
    set only when given, so a value given before the verb survives."""
    default: Any = None if top else argparse.SUPPRESS
    parser.add_argument("--config", metavar="PATH", default=default,
                        help="the settings file to read, or to write (default: ./tasks.toml)")
    parser.add_argument("--json", action="store_true", default=False if top else argparse.SUPPRESS,
                        help="print the result as one JSON document on stdout (default: text)")
    parser.add_argument("--plain", action="store_true", default=False if top else argparse.SUPPRESS,
                        help="the plain style, text only, even on a terminal (default: pretty on "
                             "a terminal, plain in a pipe, under NO_COLOR or CI, or with --json)")
    parser.add_argument("--debug", action="store_true", default=False if top else argparse.SUPPRESS,
                        help="on an unexpected failure, print the traceback as well as writing it "
                             "to the log (default: the log only)")


def _published_names() -> list[str]:
    try:
        return [card.name for card in (*cards.published(), *cards.archived())]
    except (OSError, ValueError):
        return []


def _takes_color() -> bool:
    """Whether this Python's `ArgumentParser` takes `color` (3.14 and later, where it is on by
    default).  There argparse colours its own help and usage on a terminal with escape sequences,
    which the plain style must not print and which both styles would measure as width.  The
    renderer draws the help, so every parser is built with it off and help reads as on 3.13."""
    try:
        return "color" in inspect.signature(argparse.ArgumentParser.__init__).parameters
    except (TypeError, ValueError):
        return False


def build_parser(prog: str) -> argparse.ArgumentParser:
    """The command's parser, every usage line and command it names starting with `prog`."""
    common: dict[str, Any] = {"formatter_class": _Formatter, "allow_abbrev": False}
    if _takes_color():
        common["color"] = False
    parser = Parser(
        prog=prog, **common,
        description="Generates seeded tasks and simulated tools from your OpenAI tools file, MCP "
                    "tool list or OpenAPI spec.",
        epilog=(
            "examples:\n"
            f"  {prog}             on a terminal, with no command: a guided session\n"
            f"  {prog} init        answer a few questions; writes tasks.toml and spends nothing\n"
            f"  {prog} run         show the plan and its cost, ask, then run\n"
            f"  {prog} card        what each level was worth to the model\n"
            f"  {prog} run --help  one command's flags, defaults and examples\n"
            "\n"
            "exit codes:\n"
            "  0    done: the result is printed, whatever it says\n"
            "  1    refused: nothing was spent; nothing was written, except a refused\n"
            "       card's records and the files init fetched or listed first\n"
            "  2    the command line is wrong\n"
            "  3    stopped or failed after work started; what was kept is printed\n"
            "  4    a check you asked for did not pass\n"
            "  130  interrupted\n"
        ),
    )
    parser.add_argument("--version", action="store_true",
                        help="print the version of this package, verifiers and Python, and exit")
    _common(parser, top=True)
    sub = parser.add_subparsers(dest="verb", metavar="command", title="commands")
    sub.required = False

    def verb(name: str, summary: str, description: str, examples: Sequence[str]) -> Parser:
        made: Parser = sub.add_parser(
            name, help=summary, description=description, **common,
            epilog="examples:\n" + "\n".join(f"  {prog} {example}" for example in examples),
        )
        _common(made, top=False)
        return made

    p = verb(
        "init", "ask what to test and write tasks.toml; spends nothing",
        "A guided setup. It asks what to test (a model on the built-in tasks, or on your own "
        "tools), which model, which environment variable holds its key (it records the "
        "variable's name, never the key), what to measure and when to stop, then writes "
        "tasks.toml; doctor --show-command prints the same setup as one command. It fetches "
        "the tokenizer file first if it is missing. It spends nothing.",
        ["init", "init --yes --provider openai --spend-cap 1.00", "init --force",
         "init --yes --recipe custom --knob depth --levels 1,3 --no-check-key",
         "init --own-file tools.json --own-flow get_order.order_id:refund_order.order_id",
         "init --yes --mcp-command 'python my_server.py'"],
    )
    p.add_argument("--yes", action="store_true",
                   help="no questions: every answer from a flag or its default (default: ask)")
    p.add_argument("--force", action="store_true",
                   help="replace an existing settings file (default: refuse)")
    p.add_argument("--fetch", dest="fetch", action=_YesNo, nargs=0, default=None,
                   help="fetch the tokenizer file if it is missing (default: ask, then fetch)")
    p.add_argument("--no-fetch", dest="fetch", action=_YesNo, nargs=0, default=None,
                   help="do not fetch the tokenizer file; the file is still written, with no "
                        "estimate (default: ask, then fetch)")
    p.add_argument("--check-key", dest="check_key", action=_YesNo, nargs=0, default=None,
                   help="check the key with one free request (default: ask, then check)")
    p.add_argument("--no-check-key", dest="check_key", action=_YesNo, nargs=0, default=None,
                   help="make no network call (default: ask, then check)")
    _add_setting_flags(p)
    p.set_defaults(settings=[])

    p = verb(
        "generate", "make the plan's tasks with no model and no network, or show one",
        "Generates the plan's tasks with no model and no network, checks the contrast through "
        "the pin ledger, and writes them as files, one per level, in the form other runners "
        "read. With --show it prints one task the way a model would see it, with its reference "
        "solution and the verdict on every wrong answer it ships with.",
        ["generate", "generate --arm depth:d3 --show --task 7",
         "generate --knob depth --levels 1,3 --tasks-per-level 5 --print"],
    )
    p.add_argument("--arm", metavar="ID", action="append", default=None,
                   help="an arm to generate, as depth:d3; repeatable (default: the settings "
                        "file's plan)")
    p.add_argument("--knob", metavar="NAME", default=None,
                   help="instead of --arm: the knob, depth, distractor, timeouts, ratelimits or "
                        "baddata; on your own tools, any knob the set reaches (default: none)")
    p.add_argument("--levels", metavar="L,L,…", default=None,
                   help="with --knob: the levels, comma-separated (default: every level)")
    p.add_argument("--controls", dest="controls", action=_YesNo, nargs=0, default=None,
                   help="with --knob: add the control arms (default: no)")
    p.add_argument("--no-controls", dest="controls", action=_YesNo, nargs=0, default=None,
                   help="with --knob: no control arms (default: no)")
    p.add_argument("--tasks-per-level", metavar="N", type=int, default=None,
                   help="how many tasks per level, the published seeds' first N (default: 10, or "
                        "the settings file's)")
    p.add_argument("--seeds", metavar="S,S-S,…", default=None,
                   help="the tasks' seeds, as 1-300,404, instead of --tasks-per-level "
                        "(default: none)")
    p.add_argument("--split", metavar="NAME", default=None, choices=("eval", "train"),
                   help="which tasks: eval to test on, or train to train on (default: the "
                        "settings file's, or eval)")
    p.add_argument("--strictness", metavar="NAME", default=None, choices=("strict", "leaky"),
                   help="strict or leaky (default: strict, or the settings file's)")
    p.add_argument("--generator-version", metavar="V", default=None,
                   help="the label that enters every task id (default: the package's)")
    p.add_argument("--out", metavar="DIR", default=None,
                   help="where the files go (default: the settings file's tasks folder, or "
                        "./tasks/)")
    p.add_argument("--print", action="store_true",
                   help="write the tasks to stdout as JSON Lines instead of files; not with "
                        "--json (default: write files)")
    p.add_argument("--show", action="store_true",
                   help="print one task in full, with one arm; writes nothing (default: write "
                        "files)")
    p.add_argument("--task", metavar="N", type=int, default=None,
                   help="with --show: the task's place in the plan, counting from 1 (default: 1)")
    p.add_argument("--seed", metavar="S", type=int, default=None,
                   help="with --show: one of the plan's seeds, instead of --task (default: none)")
    p.add_argument("--force", action="store_true",
                   help="write over files already there (default: refuse)")

    p = verb(
        "run", "show the plan and its cost, ask, then run the tasks against the model",
        "Reads the settings file, generates the tasks, checks the key with a free request, "
        "prints the plan with the expected calls and cost and the cap, asks, then runs every "
        "episode, stopping at the cap and resuming an interrupted run when started again.",
        ["run", "run --yes", "run --dry-run --offline", "run --spend-cap 2.00",
         "run --again"],
    )
    p.add_argument("--yes", action="store_true", help="start without asking (default: ask)")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and exit 0; the free key check still runs unless "
                        "--offline (default: run)")
    p.add_argument("--offline", action="store_true",
                   help="skip the key check; only with --dry-run (default: check the key)")
    p.add_argument("--spend-cap", metavar="USD", type=float, default=None,
                   help="stop at this many dollars, for this run (default: the settings file's)")
    p.add_argument("--token-cap", metavar="N", type=int, default=None,
                   help="stop at this many tokens, for this run (default: the settings file's)")
    p.add_argument("--again", action="store_true",
                   help="start a second run of the same plan instead of resuming or reporting "
                        "it complete (default: resume or report)")
    p.add_argument("--run", metavar="NAME", default=None,
                   help="resume or report the run folder of that name (default: the plan's own)")
    p.add_argument("--concurrency", metavar="N", type=int, default=None,
                   help="how many episodes run at once (default: the settings file's)")

    names = _published_names()
    listed = _listed(names) if names else "none in this install"
    p = verb(
        "card", "what each level was worth, from a run",
        "Builds the card from a run folder: the per-episode records, the machine-readable "
        "artifact and the document, and prints the verdict, a line per level, and the card's "
        "plain statement of what it means and what it does not claim.",
        ["card", "card runs/first-look-my-model", "card --published",
         "card --published " + (names[0] if names else "gpt-5-nano"), "card --print",
         "card runs/first-look-my-model --compare runs/first-look-my-model-2"],
    )
    p.add_argument("run", metavar="RUN", nargs="?", default=None,
                   help="a run folder (default: the settings file's newest run)")
    p.add_argument("--print", action="store_true",
                   help="print the whole card document after the summary (default: the summary "
                        "only)")
    p.add_argument("--published", metavar="NAME", nargs="?", const="", default=None,
                   help=f"recompute a card shipped with the package from its records, by the "
                        f"model's short name ({listed}), or every one (default: the run's card)")
    p.add_argument("--page", action="store_true",
                   help="write the one page for every published card, plus this run's card "
                        "when it was measured the same way (default: no page)")
    p.add_argument("--out", metavar="FILE", default=None,
                   help="with --page: where to write it (default: calibration.md)")
    p.add_argument("--compare", metavar="WHAT", default=None,
                   help="put this run's card beside the published ones (--compare published) "
                        "or beside another run's (--compare OTHER_RUN) (default: none)")
    p.add_argument("--check", metavar="PATH", default=None,
                   help="recompute a card folder, or a calibration bundle .zip, from its records "
                        "and compare it with its artifact; exit 4 on any difference (default: "
                        "none)")
    p.add_argument("--force", action="store_true",
                   help="write over a card already there (default: refuse)")

    p = verb(
        "verify", "judge an answer with the task's own verifier, with no model",
        "Runs the verifier a task was generated with. With --self-check, the reference solution "
        "passes and each wrong answer the task ships with earns the outcome it is named for. "
        "With --transcript, your own agent's attempt at the task is judged: OpenAI chat "
        "messages, one row of a verifiers traces.jsonl, or this tool's own turns, as a list or in "
        "an object that also says whether the turn limit was hit. Exit 0 when the verdict is "
        "passed, 4 otherwise.",
        ["verify --arm depth:d3 --task 7 --self-check",
         "verify --arm depth:d3 --task 7 --transcript attempt.json",
         "verify --tasks tasks/depth-d3.jsonl --task 2 --self-check"],
    )
    p.add_argument("--arm", metavar="ID", default=None,
                   help="the task's arm, as depth:d3 (default: none; or --tasks)")
    p.add_argument("--task", metavar="N", type=int, default=None,
                   help="the task's place in the plan, counting from 1: the settings file's "
                        "seeds, or the published sixty (default: 1)")
    p.add_argument("--seed", metavar="S", type=int, default=None,
                   help="one of the plan's seeds, instead of --task (default: none)")
    p.add_argument("--tasks", metavar="FILE", default=None,
                   help="a file generate wrote; --task N counts in it (default: none)")
    p.add_argument("--self-check", action="store_true",
                   help="check the task's own answers: the reference solution and each wrong one "
                        "(default: off)")
    p.add_argument("--transcript", metavar="FILE", default=None,
                   help="your agent's attempt, in one of those forms (default: none)")
    p.add_argument("--hit-turn-limit", action="store_true",
                   help="the attempt was cut off by a turn limit, when the form cannot say "
                        "(default: it was not)")
    p.add_argument("--reply", metavar="TEXT", default=None,
                   help="your agent's final reply, for a transcript that does not hold one "
                        "(default: none)")

    p = verb(
        "serve", "serve one task's simulated tools over MCP to your own agent",
        "Serves one task made from your own tools over MCP, so your own agent can attempt it: "
        "the task's simulated tools, over standard input and output, or with --http over "
        "Streamable HTTP on 127.0.0.1 only. It calls no model and no backend of yours. With "
        "--record it writes the attempt's tool calls when it ends, for verify --transcript "
        "FILE --reply TEXT to judge. The client closing standard input ends it with 0, "
        "SIGTERM with 0, Ctrl-C with 130.",
        ["serve --arm depth:d2 --task 1",
         "serve --arm depth:d2 --task 1 --http --record attempt.json",
         "serve --tasks tasks/depth-d2.jsonl --task 3 --show-request"],
    )
    p.add_argument("--arm", metavar="ID", default=None,
                   help="the task's arm, as depth:d2 (default: none; or --tasks)")
    p.add_argument("--task", metavar="N", type=int, default=None,
                   help="the task's place in the plan, counting from 1 (default: 1)")
    p.add_argument("--seed", metavar="S", type=int, default=None,
                   help="one of the plan's seeds, instead of --task (default: none)")
    p.add_argument("--tasks", metavar="FILE", default=None,
                   help="a file generate wrote; --task N counts in it (default: none)")
    p.add_argument("--http", action="store_true",
                   help="serve Streamable HTTP at http://127.0.0.1:PORT/mcp (default: standard "
                        "input and output)")
    p.add_argument("--port", metavar="N", type=_port, default=None,
                   help="with --http: the port, 0 to 65535 (default: 0, the system picks a free "
                        "one)")
    p.add_argument("--record", metavar="FILE", default=None,
                   help="write the attempt's tool calls to FILE when serving ends (default: "
                        "none)")
    p.add_argument("--force", action="store_true",
                   help="write over the record's file if it is there (default: refuse)")
    p.add_argument("--show-request", action="store_true",
                   help="print the task's system text and request on stderr before serving "
                        "(default: off)")

    p = verb(
        "test", "run your own agent on every task and gate on how many pass",
        "Runs your own agent on every task made from your own tools. For each attempt it serves "
        "the task's simulated tools over MCP on 127.0.0.1 and starts your command with the "
        "server's address in POISSON_TASKS_MCP_URL and the request on standard input; what the "
        "command prints is its reply, and the attempt is judged by code. It writes a report, "
        "and with --junit a JUnit file your CI reads. It calls no model and no backend of "
        "yours, so it asks nothing: it prints its plan and starts. Exit 0 when the gate is met, "
        "4 when it is not.",
        ["test --agent 'python my_agent.py'",
         "test --agent 'python -m poisson_tasks.agent_example' --junit results.xml",
         "test --agent 'python my_agent.py' --attempts 3 --require 0.9 --jobs 4"],
    )
    p.add_argument("--agent", metavar="CMD", required=True,
                   help="the command that runs your agent once, split as a shell splits it and "
                        "run without one (default: none; it is required)")
    p.add_argument("--attempts", metavar="K", type=_one_or_more, default=1,
                   help="attempts at each task, 1 or more (default: 1)")
    p.add_argument("--require", metavar="SHARE", type=_share, default="1",
                   help="the share of all attempts that must pass, 0 to 1 (default: 1, every "
                        "attempt)")
    p.add_argument("--timeout", metavar="SECONDS", type=_seconds, default=300.0,
                   help="how long one attempt may take, above 0 (default: 300)")
    p.add_argument("--jobs", metavar="N", type=_one_or_more, default=1,
                   help="attempts run at once, 1 or more (default: 1)")
    p.add_argument("--arm", metavar="ID", action="append", default=[],
                   help="only this arm of the plan, as depth:d2; repeatable (default: every arm "
                        "of the plan)")
    p.add_argument("--tasks-per-level", metavar="N", type=_one_or_more, default=None,
                   help="how many tasks per level, for this run (default: the settings file's)")
    p.add_argument("--seeds", metavar="S,S-S,…", default=None,
                   help="the tasks' seeds, as 1-300,404, instead of --tasks-per-level "
                        "(default: the settings file's)")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and stop: no agent is started and nothing is written "
                        "(default: off)")
    p.add_argument("--out", metavar="DIR", default=None,
                   help="where the run folders go (default: test-runs beside the settings file)")
    p.add_argument("--junit", metavar="FILE", default=None,
                   help="also write a JUnit file there, relative to the current folder "
                        "(default: none)")
    p.add_argument("--force", action="store_true",
                   help="write over the JUnit file if it is there (default: refuse)")
    # what `generate` reads to change a plan and `test` has no option for
    p.set_defaults(knob=None, levels=None, controls=None, strictness=None, split=None,
                   generator_version=None)

    p = verb(
        "export", "write the configs another runner reads, or two finished runs to compare",
        "Writes the plan's tasks as configs another runner reads: with --to verifiers, one "
        "eval config per level, each the one run uses for that level, and prints the command "
        "that runs it. Run that way, vf-run leaves out what run adds: the plan, the spend cap, "
        "the instrument tally, the out-of-credit stop, the failure-streak stop and the "
        "watchdog, and it sends the token limit as max_tokens, which OpenAI's reasoning models "
        "refuse. With --to prove, it takes two "
        "folders that test wrote instead, one for each version of your agent, puts both runs in "
        "a Poisson Prove store and prints the command that compares them.",
        ["export --to verifiers", "export --to verifiers --out configs/",
         "export --to prove test-runs/tools-1 test-runs/tools-2"],
    )
    p.add_argument("folders", metavar="BEFORE AFTER", nargs="*", default=[],
                   help="with --to prove: two finished test folders, the earlier run first; no "
                        "default")
    p.add_argument("--to", metavar="RUNNER", default="verifiers",
                   help="where the result goes: verifiers, the settings another runner reads, or "
                        "prove, two finished runs to compare (default: verifiers)")
    p.add_argument("--store", metavar="DIR", default=None,
                   help="with --to prove: the Prove store to write to (default: prove-runs)")
    p.add_argument("--arm", metavar="ID", action="append", default=[],
                   help="with --to prove: compare only this setting, as landed:l1; repeat it for "
                        "more (default: every setting)")
    p.add_argument("--no-whole-set", action="store_true",
                   help="with --to prove: leave out the row that compares the whole set (default: "
                        "it is there when two or more settings are)")
    p.add_argument("--shared-jobs", action="store_true",
                   help="with --to prove: compare only the jobs both runs hold, when each does "
                        "not hold them all; this can hide jobs a broken version never finished "
                        "(default: refuse)")
    p.add_argument("--accept", metavar="CHANGE", type=_change, default=None,
                   help="with --to prove: the smallest change the comparison must be able to see, "
                        "as 0.10 (default: Prove's own, 0.200)")
    p.add_argument("--out", metavar="DIR", default=None,
                   help="where the configs go (default: export/ beside the settings file)")
    p.add_argument("--force", action="store_true",
                   help="write over files already there (default: refuse)")

    p = verb(
        "holdout", "write down which tasks are held out, or check that file or a training log",
        "Writes one file that names every task you train on, validate on and test on, from the "
        "settings files that make them, and prints its sha256. It refuses when two of the three "
        "share a task. With --check it says whether a file is still the one with that hash, and "
        "with --log whether every episode a training run logged as trained on is in the file's "
        "train lists. It calls no model. Exit 0 when a check holds, 4 when it does not, 1 when "
        "something cannot be read.",
        ["holdout --train train.toml --validation validation.toml --test test.toml",
         "holdout --check holdout.json --hash 3f0c…",
         "holdout --check holdout.json --hash 3f0c… --log episodes.jsonl"],
    )
    for role, words in (("train", "the tasks you train on; their split must be train"),
                        ("validation", "the tasks you pick a checkpoint on"),
                        ("test", "the tasks you hold out; their split must be eval")):
        p.add_argument(f"--{role}", metavar="[NAME=]FILE", action="append", default=None,
                       help=f"a settings file: {words}; repeatable (default: none)")
    p.add_argument("--out", metavar="FILE", default=None,
                   help="where the file goes (default: holdout.json)")
    p.add_argument("--force", action="store_true",
                   help="write over a file already there (default: refuse)")
    p.add_argument("--check", metavar="FILE", default=None,
                   help="check this held-out file; with settings files, also that they still "
                        "make it (default: write one)")
    p.add_argument("--hash", metavar="HEX", default=None,
                   help="with --check: the sha256 you wrote down (default: none; --check needs "
                        "it)")
    p.add_argument("--log", metavar="FILE", default=None,
                   help="with --check: a training log, one JSON object a line with world, arm, "
                        "split, seed and trained (default: none)")

    p = verb(
        "doctor", "say whether this environment is ready, and what to do if not",
        "Says whether this environment can run the settings file, line by line: Python, the "
        "package, the tokenizer file, the settings, the key, the harness and the platform. "
        "Exit 0 when ready, 4 when not, each failing line ending with what to run. Free.",
        ["doctor", "doctor --fix --yes", "doctor --offline", "doctor --show-command"],
    )
    p.add_argument("--fix", action="store_true",
                   help="fetch the tokenizer file when it is missing, the one thing doctor "
                        "changes (default: report only)")
    p.add_argument("--yes", action="store_true",
                   help="with --fix: fetch without asking (default: ask)")
    p.add_argument("--offline", action="store_true",
                   help="skip the key check, so no socket is opened (default: check the key)")
    p.add_argument("--show-command", action="store_true",
                   help="print the init --yes command that writes this settings file (default: "
                        "off)")
    return parser
