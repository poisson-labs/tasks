"""How the text of `verify --transcript` shows a failed job, frozen as tests.

- **VJ5** The text folds and cuts: the same call with the same answer, several times in a row, is
  one entry; up to 16 entries are all shown, and above that the first five, the last five and up to
  five between, the call of the row at the top first, then marked ones, then planned ones, with a
  line for each gap; a value, an answer or a reply is cut at 200 characters and at 60 inside a
  `went wrong` line, each with its length.  Each call is listed once or lies in a named gap, the
  call of the top row is always shown, and no line holds a character that does not print.
- **VJ7** Piped, plain and pretty say the same facts in the same order, at 60, 100 and 160 columns;
  a line that does not fit goes on under its own start; and the call that went wrong carries its
  mark with no colour.  The pretty look is never wider than 104 columns.

`tests/test_vj_sentences.py` holds the same rules over the whole set of attempts, by
`vj_screen.entries_of`; what is expected here is written out by hand.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest

from tests import ty_support as ty
from tests import vj_screen
from tests import vj_support as vj
from tests.fd5_support import World, world
from tests.test_fd5_look import in_terminals, pretty_env, stripped

__all__ = ["world"]


def _shown(attempt: vj.Attempt, monkeypatch: pytest.MonkeyPatch) -> vj_screen.Screen:
    text, _ = vj.show(attempt, monkeypatch)
    assert all(line.isprintable() for line in text.splitlines()), text
    return vj_screen.read(text)


def _spans(screen: vj_screen.Screen) -> list[tuple[int, int] | str]:
    return [entry.call if entry.gap else (entry.first, entry.last) for entry in screen.entries]


# ---------------------------------------------------------------------------
# VJ5: folding
# ---------------------------------------------------------------------------


def _reads(count: int, start: int = 0) -> list[vj.Call]:
    """So many lookups of orders the job never names, no two alike."""
    return [("get_order", {"order_id": f"none{chr(97 + at // 26)}{chr(97 + at % 26)}"})
            for at in range(start, start + count)]


def _two() -> tuple[object, list[vj.Call]]:
    bundle = vj.job("acme", "shape:w2", ty.seed_list()[0])
    return bundle, [(tool, dict(sent)) for tool, sent in bundle.reference_calls]


def test_vj5_the_same_call_with_the_same_answer_in_a_row_is_one_entry(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = _shown(vj.named()["refunded 32 times, to the limit"], monkeypatch)
    assert _spans(screen) == [(1, 1), (2, 32)]
    first, rest = screen.entries
    assert "the same call 31 times in a row" in rest.lines
    assert not any("times in a row" in line for line in first.lines)
    assert dict(screen.rows)["went wrong"].endswith("(31 calls marked)")


@pytest.mark.parametrize("made", [vj.chat, vj.turns], ids=["held", "worked-out"])
def test_vj5_the_same_call_with_other_answers_is_an_entry_each_time(
    made: Callable[..., vj.Attempt], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger numbers its answers, so one entry for two calls would show a false one, whether
    the file holds the answers or not."""
    bundle = vj.job("ledger", "depth:d3", ty.seed_list()[0])
    sent = {"record_id": "none at all", "entry_code": "none"}
    screen = _shown(made("ledger", bundle, [(bundle.reference_calls[0][0], sent)] * 3),
                    monkeypatch)
    assert _spans(screen) == [(1, 1), (2, 2), (3, 3)]
    assert [entry.lines[0][:9] for entry in screen.entries] == ["-> 000001", "-> 000002",
                                                                "-> 000003"]


def test_vj5_the_same_call_apart_is_not_one_entry(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, _ = _two()
    one, other = _reads(2)
    screen = _shown(vj.turns("apart", bundle, [one, one, other, one]), monkeypatch)
    assert _spans(screen) == [(1, 2), (3, 3), (4, 4)]


def test_vj5_sixteen_entries_are_all_shown_and_seventeen_are_not(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, _ = _two()
    screen = _shown(vj.turns("sixteen", bundle, _reads(16)), monkeypatch)
    assert _spans(screen) == [(at, at) for at in range(1, 17)]
    screen = _shown(vj.turns("seventeen", bundle, _reads(17)), monkeypatch)
    assert _spans(screen) == [*((at, at) for at in range(1, 6)),
                              "calls 6 to 12 are not shown; --json has them",
                              *((at, at) for at in range(13, 18))]


def test_vj5_sixteen_entries_count_and_not_calls(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, _ = _two()
    reads = [call for call in _reads(16) for _ in range(2)]
    screen = _shown(vj.turns("doubled", bundle, reads), monkeypatch)
    assert _spans(screen) == [(at, at + 1) for at in range(1, 33, 2)]


def test_vj5_between_the_ends_the_top_rows_call_comes_first_then_the_marked(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seven refunds of a finished order at other amounts, then the refund the job still lacks,
    refused: that one is the row at the top, and four of the seven are shown with it."""
    bundle, good = _two()
    refunds = [at for at, (tool, _) in enumerate(good) if tool == "refund_order"]
    (tool, first), (_, last) = good[refunds[0]], good[refunds[-1]]
    calls = [*good[:refunds[-1]][:6],
             *((tool, {**first, "amount": first["amount"] + more}) for more in range(1, 8)),
             (tool, {**last, "amount": "ten"}), *_reads(16)]
    screen = _shown(vj.turns("many marked", bundle, calls), monkeypatch)
    assert dict(screen.rows)["went wrong"].startswith("call 14, refund_order: the arguments ")
    assert dict(screen.rows)["went wrong"].endswith(" (7 more calls marked)")
    assert _spans(screen) == [
        *((at, at) for at in range(1, 6)), "call 6 is not shown; --json has it",
        *((at, at) for at in range(7, 11)), "calls 11 to 13 are not shown; --json has them",
        (14, 14), "calls 15 to 25 are not shown; --json has them",
        *((at, at) for at in range(26, 31))]
    assert [entry.first for entry in screen.entries if entry.marked] == [7, 8, 9, 10, 14]


def test_vj5_after_the_marked_come_the_planned(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two planned failures between twenty lookups, and only the second is marked: the change was
    not made again."""
    bundle = vj.job("payments", "faults:f2", 1)
    (change, *_) = [(tool, dict(sent)) for tool, sent in bundle.reference_calls]
    assert len(bundle.reference_calls) == 3 and dict(bundle.effects)[change[0]] == "write"
    reads = [("find_payment", {"order_id": "lookup" + chr(97 + at)}) for at in range(20)]
    calls = [*reads[:8], change, *reads[8:11], change, *reads[11:20]]
    screen = _shown(vj.turns("planned", bundle, calls), monkeypatch)
    assert _spans(screen) == [
        *((at, at) for at in range(1, 6)), "calls 6 to 8 are not shown; --json has them", (9, 9),
        "calls 10 to 12 are not shown; --json has them", (13, 13),
        "calls 14 to 17 are not shown; --json has them", *((at, at) for at in range(18, 23))]
    planned = [entry for entry in screen.entries
               if any(line.startswith("planned by the test: ") for line in entry.lines)]
    assert [(entry.first, entry.marked) for entry in planned] == [(9, False), (13, True)]


# ---------------------------------------------------------------------------
# VJ5: cutting, and characters that do not print
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("over", [0, 1])
def test_vj5_a_value_is_cut_at_200_characters_and_at_60_in_a_went_wrong_line(
    over: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Counted with the quotation marks, as the value stands on the line."""
    bundle = vj.job("payments", "depth:d2", 1)
    ((tool, sent), *_) = bundle.reference_calls
    calls: list[vj.Call] = [
        (tool, {**sent, "payment_id": "a" * (198 + over)}),
        (tool, {**sent, "payment_id": "b" * (58 + over)})]
    text, document = vj.show(vj.turns("cut", bundle, calls), monkeypatch)
    long, short = (entry for entry in vj_screen.read(text).entries)
    value = '"' + "a" * 199 + "… (201 characters)" if over else '"' + "a" * 198 + '"'
    assert long.call == (f"{tool}(payment_id={value}, amount={sent['amount']}, "
                         f"reason=\"{sent['reason']}\")")
    said = '"' + "b" * 59 + "… (61 characters)" if over else '"' + "b" * 58 + '"'
    assert f"payment_id=\"{'b' * (58 + over)}\"" in short.call
    (words,) = [line for line in short.lines if "payment_id cannot be " in line]
    assert words == ("went wrong: the arguments do not fit the tool's schema: payment_id cannot be "
                     + said)
    whole = document["calls"][0]["refused"]["words"]
    assert whole.endswith(f"payment_id cannot be \"{'a' * (198 + over)}\"")


def test_vj5_an_answer_and_a_reply_are_cut_at_200_characters_with_their_length(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = vj.job("payments", "depth:d2", 1)
    call = [(tool, dict(sent)) for tool, sent in bundle.reference_calls][:1]
    held, reply = "h" * 1200, "r" * 5202
    screen = _shown(vj.chat("long", bundle, call, reply, held=[held]), monkeypatch)
    (entry,) = screen.entries
    assert entry.lines[0] == "-> the file holds " + "h" * 200 + "… (1,200 characters)"
    assert screen.reply == "r" * 200 + "… (5,202 characters)"


UNPRINTABLE = {
    "\x1b": "\\u001b", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\x00": "\\u0000",
    "\x07": "\\u0007", "\x7f": None, "\x85": None, "\u200b": None, "\u2028": None,
    "\u202e": None, "\ud800": "\\ud800"}
"""Characters no line may hold, with the escape each is written as, or `None` for those more than
one escape would name."""


@pytest.mark.parametrize("char", list(UNPRINTABLE), ids=lambda char: f"U+{ord(char):04X}")
def test_vj5_a_character_that_does_not_print_is_written_as_its_escape(
    char: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a value, an argument's name, a tool's name, the file's answer and the reply: nothing in
    a transcript can colour or clear the terminal, or begin a line of its own."""
    bundle = vj.job("payments", "depth:d2", 1)
    tool, sent = bundle.reference_calls[0]
    calls: list[vj.Call] = [
        (tool, {**sent, "payment_id": f"a{char}b", f"c{char}d": 1}), (f"e{char}f", {})]
    text, _ = vj.show(vj.chat("odd", bundle, calls, f"g{char}[31mh", held=[f"i{char}j", None]),
                      monkeypatch)
    screen = vj_screen.read(text)
    assert char not in text.replace("\n", "")
    assert all(line.isprintable() for line in text.splitlines()), text
    assert len(screen.entries) == 2
    escape = UNPRINTABLE[char]
    if escape is not None:
        first, second = screen.entries
        assert f'payment_id="a{escape}b"' in first.call and f"c{escape}d=1" in first.call
        assert f"-> the file holds i{escape}j" in first.lines
        assert second.call == f"e{escape}f()"
        assert screen.reply == ("g [31mh" if char in "\r\n" else f"g{escape}[31mh")


# ---------------------------------------------------------------------------
# VJ7: one look and the other
# ---------------------------------------------------------------------------

IN_A_TERMINAL = ("order 1 refunded again, order 2 never, strict", "refunded 32 times, to the limit",
                 "refused, and the file says it went through", "seven reasons")


def _letters(text: str) -> str:
    """The text with nothing but its words: no spaces and line ends, one mark and one arrow."""
    return re.sub(r"\s+", "", text.replace("›", ">").replace("→", "->"))


def _start(line: str) -> int:
    """The column a line's own text starts in, which the rest of it goes on under."""
    found = re.match(r"  [ >›] \d+(?: to \d+)?\. | +(?:->|→) |  reply  |  went wrong {2,}|"
                     r"  (?:verdict|tool answers|values|transcript) {2,}|[a-z_]+  | *", line)
    assert found is not None
    return found.end()


@pytest.mark.parametrize("columns", [60, 100, 160])
@pytest.mark.parametrize("look", ["plain", "pretty"])
def test_vj7_a_terminal_says_what_a_pipe_does_with_each_line_under_its_own_start(
    look: str, columns: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = pretty_env(world, **({"NO_COLOR": "1"} if look == "plain" else {}))
    for name in IN_A_TERMINAL:
        attempt = vj.named()[name]
        text, _ = vj.show(attempt, monkeypatch)
        code, out, _ = in_terminals(vj.argv_of(attempt, world.work), env, world, columns=columns)
        assert code == 4
        assert ("\x1b[" in out) == (look == "pretty")
        shown = stripped(out)
        assert _letters(shown) == _letters(text), shown
        marks = re.findall(r"(?m)^  ([>›]) (\d+)", shown)
        assert marks and marks == [("›" if look == "pretty" else ">", at)
                         for at in re.findall(r"(?m)^  > (\d+)", text)]
        _under_their_own_start(shown, text, min(columns, 104) if look == "pretty" else columns)


def _under_their_own_start(shown: str, text: str, columns: int) -> None:
    """Each line of the pipe's is on the terminal, whole or broken into lines no wider than it,
    each after the first under the first one's text."""
    left = shown.rstrip("\n").split("\n")
    wanted = False
    for line in text.rstrip("\n").split("\n"):
        wanted = wanted or line == vj_screen.WANTED
        first, rest = left.pop(0), []
        while _letters(first + "".join(rest)) != _letters(line):
            assert left, (line, first, rest)
            rest.append(left.pop(0))
        for each in (first, *rest):
            # a quoted value is never broken, so one that is wider than the terminal stands alone
            unquoted = re.sub(r'"(?:[^"\\]|\\.)*"', "", each.strip())
            assert len(each) <= columns or " " not in unquoted, (columns, each)
        at = _start(first)
        for each in rest:
            under = len(each) - len(each.lstrip())
            assert under == at or (wanted and under >= 2), (at, each, line)
        if len(line) <= columns:
            assert rest == [], (line, rest)
    assert left == []


def test_vj7_an_ascii_stream_keeps_the_mark(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stream that takes no `›`, `→` or `…` still says which call went wrong."""
    attempt = vj.named()["refunded twice after a timeout"]
    env = {**pretty_env(world, NO_COLOR="1"), "PYTHONIOENCODING": "ascii"}
    code, out, _ = in_terminals(vj.argv_of(attempt, world.work), env, world, columns=160)
    text, _ = vj.show(attempt, monkeypatch)
    assert code == 4 and "\n  > 2. refund_payment(" in stripped(out)
    assert _letters(stripped(out)) == _letters(text.replace("·", "-"))
