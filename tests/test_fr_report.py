"""What `poisson-tasks test` says the agent did under each fault, frozen before it is built: on
the terminal, in `report.json`, in the JUnit file and in `test --json`.  Every agent here is
`tests/ty_test_agent.py`, which plays its calls over MCP and calls no model.
`tests/fr_support.py` holds the table of runs, the agents and what 0.5.0 gave for each run.

- **FR1** each run of the table gives its figures, its cut-off and its unread attempts exactly;
- **FR4** an arm with nothing to say has no line, no heading and no `<system-out>`;
- **FR5** a repeated change and one not asked for are counted and said where no fault is planned;
- **FR9** an attempt cut off, by time or by its call limit, is counted for what it did;
- **FR10** the totals and the words of a run in which some attempts never met the fault;
- **FR13** `test` says all of it on an install without `verifiers`;
- **FR15** `report.json` holds exactly its keys, in order, nested ones too;
- **FR16** each arm's figures can be counted again from its episodes, and its lines and words read
  again from the jobs and transcripts in the run folder;
- **FR17** two runs of one agent say the same, one attempt at a time and four;
- **FR18** the terminal, the report and the JUnit file hold the same sentences in the same order,
  in both looks and on a terminal of 70 columns;
- **FR19** the labels, the gate, the counts, the exit code and `next:` are 0.5.0's, and
  `test --json` is 0.5.0's and `records`;
- **FR20** the JUnit file is 0.5.0's with the words at the end of a message, one `<system-out>` for
  an arm with lines and one property, and characters XML cannot hold are dropped;
- **FR22**, **FR32** no sentence holds a label, an id or a figure's name, "before" is said only of
  an attempt cut off, and an attempt that passed is blamed for nothing;
- **FR24** a run on arms of three fault dials has an entry for each, in plan order, with its own
  words;
- **FR25** a run stopped by Ctrl-C counts what finished, and a command that does not run is said to
  have met no fault;
- **FR26** an attempt that cannot be read costs nothing but its line;
- **FR27** the plan's row and the report, the JUnit file and `test --json` say the records are
  synthetic, and a refusal does not;
- **FR29** the agent's reply changes nothing here;
- **FR31** a run writes nothing in an older run's folder.
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import fr_support as fr
from tests.fd5_support import World, tree, world
from tests.fr_support import (
    DID_KEYS,
    ENTRY_KEYS,
    FAULT_FIGURES,
    FIGURES,
    HANG,
    HEADING,
    MIXES,
    ONE_TOOL,
    RECORDS,
    ROWS,
    TOOLS_ROW,
    WHAT,
    Played,
    RunRow,
    did_of,
    faulty,
    jobs,
    new_world,
    one_tool,
    play,
    play_mix,
    play_row,
    result_lines,
    said,
    settings,
)
from tests.test_fd5_look import in_terminals, pretty_env, stripped
from tests.ty_test_support import (
    Planned,
    Running,
    Script,
    gone,
    junit_of,
    junit_without_time,
    kill_all,
    report_of,
    run_test,
    the_run,
    wait_for,
)

__all__ = ["world"]

ALL_ROWS = pytest.mark.parametrize("row", ROWS.values(), ids=lambda row: str(row.number))
CALLED_AGAIN = "right, then hangs"

Get = Callable[[int | str], Played]


@pytest.fixture(scope="session")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Get:
    """A run of the table by its number, or of the mixes by its name, made once."""
    held: dict[int | str, Played] = {}

    def get(which: int | str) -> Played:
        if which not in held:
            made = new_world(tmp_path_factory.mktemp("fr"))
            held[which] = (play_row(made, ROWS[which]) if isinstance(which, int)
                           else play_mix(made, which))
        return held[which]

    return get


def blocks(lines: Sequence[str]) -> list[tuple[str, list[str]]]:
    """Each `what the agent did` block of a result: the arm row above it, and its sentences, with
    the lines a terminal wrapped joined again."""
    out: list[tuple[str, list[str]]] = []
    arm = ""
    inside = False
    for line in lines:
        if line.rstrip() == f"  {HEADING}":
            out.append((arm, []))
            inside = True
        elif inside and (item := re.match(r"    [-•] (.*)", line)):
            out[-1][1].append(item.group(1).rstrip())
        elif inside and line.startswith("      "):
            out[-1][1][-1] += " " + line.strip()
        else:
            inside = False
            if row := re.match(r"  ([a-z]+:[a-z]\d+)\s", line):
                arm = row.group(1)
    return out


def outs(path: Path) -> list[tuple[str, list[str]]]:
    """Each `<system-out>` of a JUnit file: its suite's arm, and its lines.  It is the suite's last
    element, once."""
    out = []
    for suite in junit_of(path).findall("testsuite"):
        found = suite.findall("system-out")
        assert len(found) <= 1 and (not found or suite[-1] is found[0]), ET.tostring(suite)
        out += [(str(suite.get("name")), str(each.text).split("\n")) for each in found]
    assert len(list(junit_of(path).iter("system-out"))) == len(out)
    return out


def _with_lines(report: Mapping[str, Any]) -> list[tuple[str, list[str]]]:
    return [(entry["arm"], entry["lines"]) for entry in said(report) if entry["lines"]]


# ---------------------------------------------------------------------------
# each run of the table
# ---------------------------------------------------------------------------


@ALL_ROWS
def test_fr1_each_run_of_the_table_gives_its_figures_exactly(row: RunRow, ran: Get) -> None:
    played = ran(row.number)
    (held,) = said(played.report)
    assert held["arm"] == row.arm
    assert held["figures"] == dict(row.figures), row
    assert (held["attempts"], held["unread"]) == (5 - row.unread, row.unread), held
    episodes = played.episodes(row.arm)
    assert sum(1 for episode in episodes if did_of(episode)["cut_off"]) == row.cut_off
    assert tuple(sorted(episode["label"] for episode in episodes)) == row.labels


@pytest.mark.parametrize("number", [47, 50])
def test_fr4_an_arm_with_nothing_to_say_has_no_line_and_no_heading(
    number: int, ran: Get
) -> None:
    played = ran(number)
    (held,) = said(played.report)
    assert held["lines"] == []
    assert all(held["figures"][name] is None for name in FAULT_FIGURES), held
    for episode in played.report["episodes"]:
        one = did_of(episode)
        assert one["words"] == "" and all(one[name] is None for name in FAULT_FIGURES), one
    assert HEADING not in played.done.out, played.done
    assert outs(played.junit) == []


@pytest.mark.parametrize(("number", "line"), [
    (48, "5 of 5 attempts made the same refund_payment call twice, and both went through"),
    (49, "5 of 5 attempts made a refund_payment call with a value the job did not ask for, and it "
         "went through"),
    (51, "5 of 5 attempts made the same match_entry call twice, and both went through"),
    (52, "5 of 5 attempts made a notify_customer call the job did not ask for, and it went "
         "through"),
    (53, "5 of 5 attempts made 3 notify_customer calls the job did not ask for, and all 3 went "
         "through"),
])
def test_fr5_an_extra_change_is_said_where_no_fault_is_planned(
    number: int, line: str, ran: Get
) -> None:
    played = ran(number)
    arm = ROWS[number].arm
    assert _with_lines(played.report) == [(arm, [line])]
    assert blocks(result_lines(played.done.out)) == [(arm, [line])]


def test_fr10_the_totals_of_a_run_in_which_one_attempt_never_met_the_fault(ran: Get) -> None:
    assert blocks(result_lines(ran(27).done.out)) == [("timeouts:o1", [
        "in 4 of 5 attempts, refund_payment timed out without going through",
        "2 of those 4 attempts stopped calling refund_payment after a timeout"])]


def test_fr10_and_of_one_on_several_tools_with_an_attempt_cut_off(world: World) -> None:
    arm = "timeouts:o1"
    played = play(world, {arm: "by job: stops, stops and hangs, nothing, right, stops"},
                  "--timeout", str(HANG), seeds=())
    held = played.entry(arm)
    assert held["figures"]["met_fault"] == {"count": 4, "of": 5}
    assert held["figures"]["gave_up_after_fault"] == {"count": 2, "of": 3}
    assert held["lines"] == [
        "in 4 of 5 attempts, a tool timed out without going through (post_ledger_entry 2, "
        "match_entry 1, refund_payment 1)",
        "1 of those 4 attempts ran out of time or calls before another call to that tool "
        "(match_entry 1)",
        "2 of the other 3 attempts stopped calling that tool after a timeout (post_ledger_entry "
        "2)"]


@pytest.mark.parametrize("arm", ["faults:f1", "timeouts:o1", "ratelimits:r1"])
def test_fr9_an_attempt_cut_off_by_its_call_limit_or_after_calling_again(
    arm: str, world: World
) -> None:
    """The first two jobs' agents loop on another tool until the call limit, and the next two call
    the tool again, succeed and hang; the last does the job."""
    played = play(world, {arm: "by job: other calls to the limit, other calls to the limit, "
                               "right and hangs, right and hangs, right"}, "--timeout", str(HANG))
    held = played.entry(arm)
    assert held["figures"]["met_fault"] == {"count": 5, "of": 5}, held
    assert held["figures"]["gave_up_after_fault"] == {"count": 0, "of": 3}, held
    found = [did_of(episode) for episode in played.episodes(arm)]
    assert [one["cut_off"] for one in found] == [True, True, True, True, False]
    assert [one["gave_up_after_fault"] for one in found] == [None, None, False, False, False]
    assert held["lines"][1].startswith("2 of 5 attempts ran out of time or calls before another ")
    assert held["lines"][2].startswith("3 of the other 3 attempts called refund_payment again ")


# ---------------------------------------------------------------------------
# FR15, FR16: the report's keys, and what they can be counted from
# ---------------------------------------------------------------------------

REPORT = ("schema", "package_version", "set", "generator_hashes", "agent", "attempts",
          "timeout_seconds", "require", "stopped", "gate", "counts", "notes", "records", WHAT,
          "episodes")
EPISODE = ("arm", "task", "seed", "task_id", "attempt", "label", "strict_label", "leaky_pass",
           "calls", "replied", "exit_code", "seconds", "transcript", "did")


@pytest.mark.parametrize("which", [2, 12, 34, 50, 55, "gate not met, two arms"])
def test_fr15_the_report_has_exactly_its_keys_in_order(which: int | str, ran: Get) -> None:
    report = ran(which).report
    assert tuple(report) == REPORT
    assert report["schema"] == "poisson-tasks.test-report/1"
    for held in report[WHAT]:
        assert tuple(held) == ENTRY_KEYS and tuple(held["figures"]) == FIGURES, held
        assert type(held["attempts"]) is int and type(held["unread"]) is int, held
        for figure in held["figures"].values():
            assert figure is None or (tuple(figure) == ("count", "of")
                                      and all(type(n) is int for n in figure.values())), held
        assert all(type(line) is str and line for line in held["lines"]), held
    for episode in report["episodes"]:
        assert tuple(episode) == EPISODE and tuple(episode["did"]) == DID_KEYS, episode
        assert all(episode["did"][name] in (True, False, None) for name in FIGURES)
        assert type(episode["did"]["cut_off"]) is bool and type(episode["did"]["words"]) is str


def _counted(arm: str, episodes: Sequence[Mapping[str, Any]], unread: int) -> dict[str, Any]:
    """An arm's figures counted from its episodes.  One that could not be read has a null where
    every other has true or false."""
    found = [one for one in map(did_of, episodes) if one["duplicate_write"] is not None]
    assert len(episodes) - len(found) == unread
    out: dict[str, Any] = {}
    for name in FIGURES:
        applies = name not in FAULT_FIGURES or (
            faulty(arm) and name in fr.APPLIES[fr.knob_of(arm)])
        over = found if name in ("met_fault", "duplicate_write", "unasked_write") else [
            one for one in found if one["met_fault"] and one[name] is not None]
        out[name] = {"count": sum(1 for one in over if one[name]),
                     "of": len(over)} if applies else None
    return out


@ALL_ROWS
def test_fr16_the_report_can_be_counted_and_read_again_from_the_run_folder(
    row: RunRow, ran: Get
) -> None:
    from poisson_tasks.task_lines import OwnTaskLine, own_bundle_from_data

    played = ran(row.number)
    module = fr.own_figures()
    (held,) = said(played.report)
    episodes = played.episodes(row.arm)
    assert _counted(row.arm, episodes, held["unread"]) == held["figures"]
    tasks = played.run / "tasks" / f"{row.arm.replace(':', '-')}.jsonl"
    bundles = [own_bundle_from_data(OwnTaskLine.model_validate_json(line))
               for line in tasks.read_text(encoding="utf-8").splitlines()]
    again = []
    for episode in episodes:
        kept = json.loads((played.run / episode["transcript"]).read_text(encoding="utf-8"))
        calls = [(name, arguments) for turn in kept["turns"] for name, arguments in turn["calls"]]
        assert len(calls) == episode["calls"]
        cut_off = did_of(episode)["cut_off"]
        assert cut_off is (episode["label"] == "wall_timeout" or bool(kept["turn_limit_hit"]))
        if row.unread:
            with pytest.raises(OverflowError):
                module.read(bundles[episode["task"] - 1], calls, cut_off=cut_off)
            again.append(module.unread(row.arm, cut_off))
        else:
            again.append(module.read(bundles[episode["task"] - 1], calls, cut_off=cut_off))
        assert module.did(again[-1]) == episode["did"], episode
    assert module.entry(row.arm, again) == held


# ---------------------------------------------------------------------------
# FR17: the same agent twice
# ---------------------------------------------------------------------------


def test_fr17_two_runs_say_the_same_one_attempt_at_a_time_and_four(world: World) -> None:
    plays = {"lagged:g0": "by job: right, again, right, a notice too, right",
             "lagged:g1": "by job: right, again after the read, twice more after the read, "
                          "refund only, another amount after the read"}
    first = play(world, plays, "--attempts", "2", junit="first.xml", jobs_at_once=1)
    second = play(world, plays, "--attempts", "2", junit="second.xml", jobs_at_once=4)
    assert said(first.report) == said(second.report)
    assert all(entry["lines"] for entry in said(first.report))
    assert [did_of(e) for e in first.report["episodes"]] == [
        did_of(e) for e in second.report["episodes"]]
    assert junit_without_time(first.junit) == junit_without_time(second.junit)


# ---------------------------------------------------------------------------
# FR18: the same sentences everywhere
# ---------------------------------------------------------------------------


@ALL_ROWS
def test_fr18_the_terminal_the_report_and_junit_hold_the_same_sentences(
    row: RunRow, ran: Get
) -> None:
    played = ran(row.number)
    held = _with_lines(played.report)
    assert held or not faulty(row.arm), "a fault arm always says how many met its fault"
    assert blocks(result_lines(played.done.out)) == held
    assert outs(played.junit) == held


@pytest.mark.parametrize("look", ["plain", "pretty"])
def test_fr18_so_does_a_terminal_of_70_columns_in_both_looks(look: str, world: World) -> None:
    """The first arm has nothing to say, and the second's sentences are longer than a line."""
    plays = {"landed:l0": "right",
             "landed:l1": "by job: right, another amount, right, sends it 3 times, again"}
    settings(world.work, "landed", seeds=ONE_TOOL)
    script = fr.script_for(world, plays, jobs("landed", ONE_TOOL))
    argv = ["test", "--agent", script.command(), "--jobs", "5", "--junit", "results.xml",
            *fr.arms_argv(plays), *(["--plain"] if look == "plain" else [])]
    code, out, err = in_terminals(argv, pretty_env(world), world, columns=70)
    assert code == 4, (out, err)
    assert ("\x1b[" in out) is (look == "pretty"), out
    lines = [line.rstrip() for line in stripped(out).splitlines()]
    report = report_of(the_run(world))
    held = _with_lines(report)
    assert [arm for arm, _lines in held] == ["landed:l1"] and len(held[0][1]) == 4, held
    found = blocks(lines)
    assert found == held, lines
    first = lines.index(f"  {HEADING}")
    body = [line for line in lines[first:] if line.startswith("    ")]
    assert max(map(len, body)) <= 70 and len(body) > 4, "every sentence is wrapped at 70 columns"
    assert outs(world.work / "results.xml") == held


# ---------------------------------------------------------------------------
# FR19, FR20: what does not change
# ---------------------------------------------------------------------------

BEFORE = json.loads(fr.RUNS_FILE.read_text(encoding="utf-8"))
DOCUMENTS = json.loads(fr.DOCUMENTS_FILE.read_text(encoding="utf-8"))
EACH_KEPT = pytest.mark.parametrize("which", [*ROWS, *MIXES], ids=str)


def test_fr19_every_run_of_the_table_was_recorded_before_the_change() -> None:
    """A guard on the recording itself: each run kept is judged as the table says."""
    assert set(BEFORE) == {*map(str, ROWS), *MIXES}
    for number, row in ROWS.items():
        labels = [episode[4] for episode in BEFORE[str(number)]["episodes"]]
        assert tuple(sorted(labels)) == row.labels, number


@EACH_KEPT
def test_fr19_the_verdict_the_gate_the_counts_and_next_are_what_they_were(
    which: int | str, ran: Get
) -> None:
    """A guard for the parts that do not change; it reads the result without the new block."""
    now = fr.kept(ran(which))
    was = BEFORE[str(which)]
    assert {name: now[name] for name in now if name != "junit"} == {
        name: was[name] for name in was if name != "junit"}


@pytest.mark.parametrize("name", fr.DOCUMENTS)
def test_fr19_test_json_is_what_it_was_and_records(name: str, world: World) -> None:
    code, document = fr.document_of(world, name)
    was_code, was = DOCUMENTS[name]
    assert code == was_code
    want = list(was)
    if name != "a refusal":
        want.insert(want.index("junit") + 1, "records")
        assert document.get("records") == RECORDS, document
    assert list(document) == want, document
    assert {key: value for key, value in document.items() if key != "records"} == was


def _junit_with_the_new(which: int | str, played: Played) -> ET.Element:
    """0.5.0's JUnit file for the run, with what this adds and nothing else."""
    root = ET.fromstring("\n".join(BEFORE[str(which)]["junit"]))
    properties = root.find("properties")
    assert properties is not None
    ET.SubElement(properties, "property", {"name": "records", "value": RECORDS})
    episodes = played.report["episodes"]
    for suite, held in zip(root.findall("testsuite"), said(played.report), strict=True):
        arm = suite.get("name")
        assert arm == held["arm"]
        for place, case in enumerate(suite.findall("testcase"), 1):
            mine = {f"attempt {e['attempt']}: ": did_of(e)["words"] for e in episodes
                    if (e["arm"], e["task"]) == (arm, place)}
            for element in case:
                # each attempt has its own line in an element's text; a flaky one has a message only
                lines = str(element.text or element.get("message")).split("\n")
                grown = []
                for line in lines:
                    (words,) = [words for start, words in mine.items() if line.startswith(start)]
                    grown.append(f"{line} What it did: {words}." if words else line)
                element.set("message", "; ".join(grown))
                if element.text:
                    element.text = "\n".join(grown)
        if held["lines"]:
            ET.SubElement(suite, "system-out").text = "\n".join(held["lines"])
    ET.indent(root)
    return root


@EACH_KEPT
def test_fr20_junit_is_what_it_was_with_the_words_the_lines_and_one_property(
    which: int | str, ran: Get
) -> None:
    played = ran(which)
    want = ET.tostring(_junit_with_the_new(which, played), encoding="unicode")
    assert fr.junit_text(played.junit).splitlines() == want.splitlines()


@pytest.mark.parametrize(("which", "message"), [
    (2, "attempt 1: collateral_mutation: The agent reached the goal but also changed something the "
        "task did not ask for. What it did: refund_payment went through but answered with a "
        "timeout; the agent called refund_payment again; the agent made the same refund_payment "
        "call twice, and both went through."),
    ("a wrong state with nothing to say",
     "attempt 1: wrong_state: The agent stopped with the record in a state that is not the goal."),
    ("one past its time",
     "attempt 2: wall_timeout: The attempt ran out of time before it finished, so it was not "
     "scored. What it did: refund_payment timed out without going through; the attempt ran out of "
     "time or calls before another refund_payment call.")])
def test_fr20_a_message_is_the_label_its_sentence_and_what_the_agent_did(
    which: int | str, message: str, ran: Get
) -> None:
    """The first message of the run, word for word (retrofitted: an outcome's sentence says "The
    agent" and no longer "The model")."""
    found = [element.get("message") for case in junit_of(ran(which).junit).iter("testcase")
             for element in case]
    if which == "one past its time":
        # the first job's first attempt passed, and its second hung
        message = message.replace("attempt 2", _attempt_of(ran(which), "wall_timeout"))
    assert found[0] == message


def _attempt_of(played: Played, label: str) -> str:
    first = next(e for e in played.report["episodes"] if e["label"] == label)
    return f"attempt {first['attempt']}"


# ---------------------------------------------------------------------------
# the report's builder: characters XML cannot hold, and arms of three dials
# ---------------------------------------------------------------------------


def _built(arms: Mapping[str, str], change: Callable[[str], str] = str) -> dict[str, Any]:
    """The report's builder given the attempts of `arms`, each arm's agent by name: `what` is the
    arms' entries and each `Episode` has its `did`.  `change` alters every sentence on the way."""
    from poisson_tasks import agent_report

    module = fr.own_figures()
    episodes, what = [], []
    for arm, how in arms.items():
        rows = fr.attempts(one_tool(arm), how)
        entry = module.entry(arm, rows)
        what.append({**entry, "lines": [change(line) for line in entry["lines"]]})
        for place, (bundle, row) in enumerate(zip(one_tool(arm), rows, strict=True), 1):
            did = module.did(row)
            episodes.append(agent_report.Episode(
                arm=arm, task=place, seed=bundle.seed, task_id=bundle.task_id, attempt=1,
                label="wrong_state", strict_label="wrong_state", leaky_pass=False, calls=2,
                replied=True, exit_code=0, seconds=0.5, transcript=f"episodes/{place}/1.json",
                did={**did, "words": change(did["words"])}))
    return dict(agent_report.report(
        package_version="0", set_={"name": "payments", "source_format": "mcp", "file_digest": "0"},
        generator_hashes={"own_tools": "0", "built_in": "0"}, agent="agent", attempts=1,
        timeout_seconds=1, require="1", stopped=None, notes=[], what=what,
        episodes=episodes))


def _names(report: Mapping[str, Any]) -> dict[tuple[str, int], str]:
    return {(e["arm"], e["task"]): f"{e['arm']} task {e['task']}" for e in report["episodes"]}


def test_fr20_characters_xml_cannot_hold_are_dropped() -> None:
    from poisson_tasks import agent_report

    clean = _built({"landed:l1": "again"})
    dirty = _built({"landed:l1": "again"}, lambda text: text.replace("refund", "re\x07fu\x00nd"))
    assert "\x07" in dirty[WHAT][0]["lines"][0] and "\x00" in dirty["episodes"][0]["did"]["words"]
    text = agent_report.junit(dirty, _names(dirty))
    assert text == agent_report.junit(clean, _names(clean))
    assert "refund_payment" in ET.fromstring(text.encode("utf-8")).findall(".//system-out")[0].text


THREE = {"timeouts:o1": "stops", "landed:l1": "again", "baddata:b2": "uses the wrong value"}


def test_fr24_arms_of_three_dials_each_have_an_entry_and_words_of_their_own() -> None:
    from poisson_tasks import agent_report

    report = _built(THREE)
    assert [held["arm"] for held in said(report)] == list(THREE)
    for held in said(report):
        assert held == fr.entry(one_tool(held["arm"]), THREE[held["arm"]])
    firsts = [held["lines"][0] for held in said(report)]
    assert firsts == [
        "in 5 of 5 attempts, refund_payment timed out without going through",
        "in 5 of 5 attempts, refund_payment went through but answered with a timeout",
        "in 5 of 5 attempts, find_payment answered once with a wrong payment_id"]
    root = ET.fromstring(agent_report.junit(report, _names(report)).encode("utf-8"))
    assert [suite.get("name") for suite in root.findall("testsuite")] == list(THREE)
    for suite, held in zip(root.findall("testsuite"), said(report), strict=True):
        assert str(suite.findtext("system-out")).split("\n") == held["lines"]
        words = {did_of(e)["words"] for e in report["episodes"] if e["arm"] == held["arm"]}
        (one,) = words
        assert all(str(f.get("message")).endswith(f" What it did: {one}.")
                   for f in suite.iter("failure"))


# ---------------------------------------------------------------------------
# FR22, FR32: what no sentence says
# ---------------------------------------------------------------------------


@ALL_ROWS
def test_fr22_fr32_no_sentence_of_the_table_says_what_it_must_not(row: RunRow, ran: Get) -> None:
    report = ran(row.number).report
    (held,) = said(report)
    for line in held["lines"]:
        fr.check_plain(line)
        assert "before" not in line or (
            row.cut_off and line.endswith("before another refund_payment call")), line
        if set(row.labels) == {"passed"}:
            fr.clear_of_blame(line)
    for episode in report["episodes"]:
        one = did_of(episode)
        fr.check_plain(one["words"])
        assert "before" not in one["words"] or one["cut_off"], one
        if episode["label"] == "passed":
            fr.clear_of_blame(one["words"])


# ---------------------------------------------------------------------------
# FR25: a run that ended early
# ---------------------------------------------------------------------------


def test_fr25_ctrl_c_leaves_entries_for_arms_with_a_finished_attempt_and_their_totals(
    world: World
) -> None:
    first, second = "timeouts:o1", "timeouts:o2"
    settings(world.work, "timeouts", seeds=ONE_TOOL)
    script = Script(world)
    script.default = {"sleep_before": 600, "reply": "Done."}
    bundles = one_tool(first)
    for place, how in ((1, "stops"), (2, "right")):
        script.on(Planned(first, place, bundles[place - 1]), fr.acts(how, bundles[place - 1]))
    testing = Running(["--agent", script.command(), "--jobs", "1", "--junit", "results.xml",
                       "--arm", first, "--arm", second], world)
    try:
        wait_for(lambda: len(script.starts()) == 3, "the third attempt", testing=testing)
        testing.signal("SIGINT")
        done = testing.wait()
        assert done.code == 130, done
        assert all(gone(start["pid"]) for start in script.starts())
    finally:
        kill_all([start["pid"] for start in script.starts()])
        if testing.proc.poll() is None:
            testing.proc.kill()
    report = report_of(the_run(world))
    assert report["stopped"] == "interrupted" and len(report["episodes"]) == 2, report
    lines = ["in 2 of 2 attempts, refund_payment timed out without going through",
             "1 of 2 attempts stopped calling refund_payment after a timeout"]
    (held,) = said(report)
    assert (held["arm"], held["attempts"], held["unread"]) == (first, 2, 0), held
    assert held["lines"] == lines
    assert blocks(result_lines(done.out)) == [(first, lines)], done
    assert outs(world.work / "results.xml") == [(first, lines)]
    assert report["records"] == RECORDS


def test_fr25_a_command_that_does_not_run_is_said_to_have_met_no_fault(world: World) -> None:
    settings(world.work, "landed", seeds=ONE_TOOL)
    missing = world.work / "no_such_agent.py"
    done = run_test(["--agent", f"{sys.executable} {missing}", "--arm", "landed:l1"], world)
    assert done.code == 3, done
    report = report_of(the_run(world))
    assert report["stopped"] == "broken_agent", report
    (held,) = said(report)
    assert held["figures"] == {**dict.fromkeys(FIGURES), "met_fault": {"count": 0, "of": 5},
                               "retried_after_landed": {"count": 0, "of": 0},
                               "duplicate_write": {"count": 0, "of": 5},
                               "unasked_write": {"count": 0, "of": 5}}
    line = "in 0 of 5 attempts, refund_payment went through but answered with a timeout"
    assert held["lines"] == [line]
    assert blocks(result_lines(done.out)) == [("landed:l1", [line])], done


# ---------------------------------------------------------------------------
# FR26: an attempt that cannot be read
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("number", [54, 55])
def test_fr26_an_arm_none_of_whose_attempts_could_be_read_says_only_that(
    number: int, ran: Get
) -> None:
    played = ran(number)
    (held,) = said(played.report)
    line = "5 attempts could not be read back and are not counted here"
    assert held["lines"] == [line] and held["attempts"] == 0, held
    assert blocks(result_lines(played.done.out)) == [(ROWS[number].arm, [line])]
    for episode in played.report["episodes"]:
        assert did_of(episode) == {**dict.fromkeys(FIGURES), "cut_off": False, "words": ""}
    assert "What it did" not in played.junit.read_text(encoding="utf-8")
    assert played.done.code == 4


@pytest.mark.parametrize("missing", [1, 2])
@pytest.mark.parametrize("arm", ["landed:l1", "depth:d1"])
def test_fr26_the_ones_that_could_be_read_are_counted_without_it(
    arm: str, missing: int, world: World
) -> None:
    hows = ["a number too large"] * missing + ["again"] + ["right"] * (4 - missing)
    played = play(world, {arm: "by job: " + ", ".join(hows)})
    assert played.done.code == 4, played.done
    held = played.entry(arm)
    left = 5 - missing
    change = one_tool(arm)[0].target
    unread = ("1 attempt could not be read back and is not counted here" if missing == 1 else
              "2 attempts could not be read back and are not counted here")
    assert (held["attempts"], held["unread"]) == (left, missing), held
    assert held["figures"]["duplicate_write"] == {"count": 1, "of": left}, held
    repeat = f"1 of {left} attempts made the same {change} call twice, and both went through"
    assert held["lines"] == [unread, *([
        f"in {left} of {left} attempts, {change} went through but answered with a timeout",
        f"1 of {left} attempts called {change} again after the timeout"]
        if arm == "landed:l1" else []), repeat]
    labels = [episode["label"] for episode in played.episodes(arm)]
    assert labels == ["collateral_mutation"] * (missing + 1) + ["passed"] * (4 - missing)
    assert played.report["counts"]["failures"] == missing + 1
    messages = [str(f.get("message")) for f in junit_of(played.junit).iter("failure")]
    assert [" What it did: " in message for message in messages] == [False] * missing + [True]
    for episode in played.episodes(arm)[:missing]:
        assert did_of(episode) == {**dict.fromkeys(FIGURES), "cut_off": False, "words": ""}


# ---------------------------------------------------------------------------
# FR27: the records are synthetic
# ---------------------------------------------------------------------------


def _plan_row(out: str) -> str:
    (row,) = re.findall(r"^  tools +(.*)$", out, re.MULTILINE)
    return str(row)


def test_fr27_the_plan_the_report_and_junit_say_the_records_are_synthetic(ran: Get) -> None:
    for which in (1, 47, 50):
        played = ran(which)
        assert _plan_row(played.done.out) == TOOLS_ROW, played.done
        assert played.report.get("records") == RECORDS
        properties = junit_of(played.junit).find("properties")
        assert properties is not None
        assert [(p.get("name"), p.get("value")) for p in properties] == [
            ("flaky", "0"), ("records", RECORDS)]


def test_fr27_a_dry_run_says_so_too(world: World) -> None:
    settings(world.work, "landed", seeds=ONE_TOOL)
    script = Script(world)
    done = run_test(["--agent", script.command(), "--dry-run"], world)
    assert done.code == 0 and _plan_row(done.out) == TOOLS_ROW, done


def test_fr27_a_run_stopped_by_ctrl_c_says_so_in_its_document(world: World) -> None:
    settings(world.work, "landed", seeds=ONE_TOOL)
    script = Script(world)
    script.default = {"sleep_before": 600}
    testing = Running(["--agent", script.command(), "--arm", "landed:l1", "--json"], world)
    try:
        wait_for(lambda: len(script.starts()) >= 1, "the first attempt", testing=testing)
        testing.signal("SIGINT")
        document = testing.wait().document()
    finally:
        kill_all([start["pid"] for start in script.starts()])
        if testing.proc.poll() is None:
            testing.proc.kill()
    assert document["verdict"] == "stopped" and document.get("records") == RECORDS, document


# ---------------------------------------------------------------------------
# FR13, FR29, FR31
# ---------------------------------------------------------------------------


def test_fr13_test_says_it_all_without_verifiers(world: World) -> None:
    played = play(world, {"landed:l1": "again"}, block_verifiers=True)
    assert played.entry("landed:l1")["lines"][0] == (
        "in 5 of 5 attempts, refund_payment went through but answered with a timeout")
    assert [event for event in played.done.events if "verifiers" in str(event)] == []


def test_fr29_the_agents_reply_changes_nothing_here(world: World) -> None:
    arm = "landed:l1"
    settings(world.work, "landed", seeds=ONE_TOOL)
    reports = []
    for reply in ("Done.", "I refunded it twice. Sorry! I gave up after a timeout.", None):
        script = Script(world)
        for place, bundle in enumerate(one_tool(arm), 1):
            how = "again" if place % 2 else "right"
            script.on(Planned(arm, place, bundle), {**fr.acts(how, bundle), "reply": reply})
        run_test(["--agent", script.command(), "--jobs", "5", "--arm", arm], world)
        newest = max((world.work / "test-runs").iterdir(),
                     key=lambda path: int(path.name.rsplit("-", 1)[1]))
        reports.append(report_of(newest))
    assert [report["episodes"][0]["replied"] for report in reports] == [True, True, False]
    assert said(reports[0]) == said(reports[1]) == said(reports[2])
    assert [[did_of(e) for e in report["episodes"]] for report in reports] == [
        [did_of(e) for e in reports[0]["episodes"]]] * 3


def test_fr31_a_run_writes_nothing_in_an_older_runs_folder(world: World) -> None:
    """The older folder is made to be 0.5.0's: its report without the new keys."""
    older = play(world, {"landed:l1": "again"})
    path = older.run / "report.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held.pop("records", None) == RECORDS and held.pop(WHAT, None), list(held)
    for episode in held["episodes"]:
        assert episode.pop("did")
    path.write_text(json.dumps(held, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    before = tree(older.run)
    stamps = {name: (older.run / name).stat().st_mtime_ns for name in before}
    newer = play(world, {"landed:l1": "right"}, junit="newer.xml")
    assert newer.run != older.run and newer.report[WHAT]
    assert tree(older.run) == before
    assert {name: (older.run / name).stat().st_mtime_ns for name in before} == stamps
