"""The Prove adapter's verdict on every built-in arm, and the encoding fetch's words and writes.

`adapter.to_episode` judges an episode by replaying its calls and comparing the replay with the
tool messages byte for byte, then reading `tasks.verify`'s label.  The tool messages a harness
hands it are the ones the export's tool server gave, and the tool server answers through
`surface`: planned faults, timeouts and rate limits, an arguments arm's stated values, a spread
or bad-data arm's named reads, a similarity arm's numbered names and a block arm's read copies
all answer there and not in the bare engine.  What is held:

- **The reference passes.**  For every built-in arm the generator makes, every knob at each of
  its candidate levels and every control pair (`arms._known_arm_ids()`), the reference calls
  with the tool server's own answers get the outcome `tasks.verify` gives them, under strict and
  under leaky.  On a block arm at 32 and 64 tools the same holds when a read copy is called
  before the reference.
- **A changed tool message is still a mismatch.**  On every one of those arms, a tool message
  with one byte changed, at any position in the episode (its first byte or its last replaced, a
  space or newline added, a letter's case swapped), is `replay_mismatch`.
- **A negative slack is refused** with a `ValueError` naming it, as `validate_preregistration`
  refuses one.
- **Depth and the distractor dial are unchanged** (a guard): the outcome, the turn count, the
  horizon and `meta` of the reference and of every negative control, on every depth and
  distractor arm, strict and leaky, at two seeds, equal what main gave before the fix, at its
  default generator version, recorded in `tests/fixtures/cr/adapter_depth_distractor.json`.

`fetch_encoding`, with the download stood in locally so that nothing reaches the network:

- **It says what it did.**  `fetched from <url>` whenever it fetched: no file, a damaged file, a
  good file with `--force`; `already present` only when nothing was fetched.  The three lines it
  prints are pinned.
- **Two fetches at once** both succeed, the file is the expected one, and no temporary file is
  left beside it.
- **Run by its path**, `--help` exits 0 and prints its help.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
import tiktoken.load

from poisson_tasks import arms, fetch_encoding, surface, tasks
from poisson_tasks.engine import _SPEC, apply, init_state
from poisson_tasks.knobs import ArmSpec
from poisson_tasks.tasks import FormatSpec, TaskBundle, Turn, generate, scenario_for, verify

VERSION = arms.DEFAULT_GENERATOR_VERSION
SLACK = 4
FMT = FormatSpec(name="direct", markers=())
SEEDS = (404, 7)
GUARD = pathlib.Path(__file__).parent / "fixtures" / "cr" / "adapter_depth_distractor.json"

Call = tuple[str, Any]


def adapter() -> Any:
    pytest.importorskip("poisson_prove", reason="the adapter needs the prove extra")
    from poisson_tasks import adapter as module

    return module


def spec_of(rendered: str, strictness: str = "strict") -> ArmSpec:
    return arms.arm_from_id(rendered, strictness=strictness, generator_version=VERSION)


def turns_of(calls: Sequence[Call], reply: bool = True) -> tuple[Turn, ...]:
    turns = [Turn(content="", calls=(call,), finish_reason="tool_calls") for call in calls]
    if reply:
        turns.append(Turn(content="Done.", calls=(), finish_reason="stop"))
    return tuple(turns)


def served(bundle: TaskBundle, calls: Sequence[Call]) -> list[str]:
    """What the export's tool server answers each call with: through `surface`, as
    `tasks.verify` and the card's replay check read it."""
    block = tuple(str(tool["name"]) for tool in bundle.tools)
    shown = surface.display_map(bundle.seed, bundle.split, bundle.arm_id, bundle.goal, block)
    plan = surface.reference_plan(bundle.arm_id, shown, bundle.reference_calls)
    kind = surface.fault_kind(bundle.arm_id) or "unavailable"
    stated = surface.stated_values(bundle.arm_id, shown, bundle.reference_calls)
    spread = surface.spread_answers(bundle.arm_id, shown, bundle.reference_calls,
                                    bundle.reference_observations)
    state = init_state(scenario_for(bundle.seed, bundle.split), bundle.seq_start)
    counts: dict[str, int] = {}
    out = []
    for name, args in calls:
        state, counts, observation = surface.apply_planned(
            state, counts, (surface.engine_name(shown, name), args), plan, stated=stated,
            spread=spread, kind=kind)
        out.append(observation)
    return out


def engine_answers(bundle: TaskBundle, calls: Sequence[Call]) -> list[str]:
    """What the bare engine answers each call with, as the scripted policies make them."""
    state = init_state(scenario_for(bundle.seed, bundle.split), bundle.seq_start)
    out = []
    for call in calls:
        state, observation = apply(state, call)
        out.append(observation)
    return out


def episode(spec: ArmSpec, bundle: TaskBundle, calls: Sequence[Call], messages: Sequence[str],
            *, reply: bool = True, turn_limit: bool = False, slack: int = SLACK) -> Any:
    module = adapter()
    run = module.Run(turns=turns_of(calls, reply), tool_messages=tuple(messages),
                     ended_with_reply=reply, turn_limit_hit=turn_limit, fmt=FMT)
    return module.to_episode(spec, bundle, run, slack=slack, horizon=spec.max_turns(slack))


def one_byte_changed(message: str, index: int) -> str:
    """`message` with the character at `index` replaced by another one-byte character."""
    other = "x" if message[index] != "x" else "y"
    return message[:index] + other + message[index + 1:]


def changed_by_a_byte(message: str) -> dict[str, str]:
    """The message changed in one byte, each way a loose comparison could miss: its first or last
    byte replaced, a space put in place of its first byte, a newline added before or after it, and
    the case of its first letter swapped."""
    out = {"first byte": one_byte_changed(message, 0),
           "last byte": one_byte_changed(message, len(message) - 1),
           "a space for the first byte": " " + message[1:],
           "a newline before": "\n" + message,
           "a newline after": message + "\n"}
    letters = [index for index, char in enumerate(message) if char.isalpha()]
    if letters:
        index = letters[0]
        out["a letter's case swapped"] = (message[:index] + message[index].swapcase()
                                          + message[index + 1:])
    return {name: text for name, text in out.items() if text != message}


# ---------------------------------------------------------------------------
# the adapter's verdict on every built-in arm
# ---------------------------------------------------------------------------

BUILT_IN = arms._known_arm_ids()
REFERENCE_CASES = [(rendered, "strict", seed) for rendered in BUILT_IN for seed in SEEDS]
REFERENCE_CASES += [(rendered, "leaky", SEEDS[0]) for rendered in BUILT_IN]


def test_the_arms_enumerated_cover_every_built_in_knob_and_block_size() -> None:
    """The enumeration the verdict tests run over holds a plain arm and, where the knob has
    them, a control arm of every built-in knob, and every block size, 32 and 64 included."""
    knobs = {rendered.split(":")[0] for rendered in BUILT_IN}
    assert knobs == set(arms._BUILT_IN_KNOBS)
    blocks = {spec_of(rendered).level for rendered in BUILT_IN if rendered.startswith("block:")}
    assert {32, 64} <= blocks
    assert any("+" in rendered for rendered in BUILT_IN)


@pytest.mark.parametrize(("rendered", "strictness", "seed"), REFERENCE_CASES)
def test_the_reference_with_the_tool_servers_answers_gets_the_verifiers_outcome(
        rendered: str, strictness: str, seed: int) -> None:
    """The reference calls, answered as the tool server answers them, get from `to_episode`
    the outcome `tasks.verify` gives the same turns, and not `replay_mismatch`."""
    spec = spec_of(rendered, strictness)
    bundle = generate(spec, seed)
    calls = list(bundle.reference_calls)
    messages = served(bundle, calls)
    assert messages == list(bundle.reference_observations)
    expected = verify(bundle, turns_of(calls), True, False, FMT).label
    assert expected == "passed"
    got = episode(spec, bundle, calls, messages)
    assert got.outcome == expected, f"{rendered} {strictness} seed {seed}: {got.outcome}"
    assert got.meta["strict_label"] == "passed" and got.meta["leaky_pass"] is True


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("level", [32, 64])
def test_a_block_arms_read_copy_called_before_the_reference_still_passes(
        level: int, seed: int) -> None:
    """On a block arm at 32 and 64 tools, a read copy called before the reference, answered as
    the tool server answers it, leaves the episode the verifier's `passed`."""
    spec = spec_of(f"block:k{level}")
    bundle = generate(spec, seed)
    block = tuple(str(tool["name"]) for tool in bundle.tools)
    shown = surface.display_map(bundle.seed, bundle.split, bundle.arm_id, bundle.goal, block)
    copies = [name for name, entry in shown.items() if entry.engine != name]
    assert copies, "a block arm at this level shows a read copy"
    read: Call = (copies[0], {tasks._param(_SPEC, "item"): tasks._catalogue_items(_SPEC)[0],
                              tasks._param(_SPEC, "page"): tasks._page_keys(_SPEC)[0]})
    calls = [read, *bundle.reference_calls]
    assert verify(bundle, turns_of(calls), True, False, FMT).label == "passed"
    got = episode(spec, bundle, calls, served(bundle, calls))
    assert got.outcome == "passed", got.outcome


@pytest.mark.parametrize("rendered", BUILT_IN)
def test_a_tool_message_changed_by_one_byte_is_a_replay_mismatch(rendered: str) -> None:
    """Every tool message of the reference changed by one byte (its first or last replaced, a
    space or newline added, a letter's case swapped) makes the episode `replay_mismatch`, on
    every built-in arm, whatever the tool server answered there (a planned fault, a named read, a
    stated-values check or the engine)."""
    spec = spec_of(rendered)
    bundle = generate(spec, SEEDS[0])
    calls = list(bundle.reference_calls)
    messages = served(bundle, calls)
    for position, message in enumerate(messages):
        for how, text in changed_by_a_byte(message).items():
            changed = list(messages)
            changed[position] = text
            got = episode(spec, bundle, calls, changed)
            assert got.outcome == "replay_mismatch", (
                f"{rendered}: message {position}, {how}, gave {got.outcome}")


@pytest.mark.parametrize("rendered", ["depth:d3", "faults:f1"])
def test_to_episode_refuses_a_negative_slack(rendered: str) -> None:
    """A negative `slack` is a `ValueError` naming it, as the registration validator refuses
    one, and not an episode judged against a shortened turn budget."""
    spec = spec_of(rendered)
    bundle = generate(spec, SEEDS[0])
    call = bundle.reference_calls[0]
    module = adapter()
    run = module.Run(turns=turns_of([call], reply=False),
                     tool_messages=tuple(served(bundle, [call])), ended_with_reply=False,
                     turn_limit_hit=True, fmt=FMT)
    with pytest.raises(ValueError, match="slack"):
        module.to_episode(spec, bundle, run, slack=-1, horizon=200)


# ---------------------------------------------------------------------------
# guard: depth and the distractor dial, as main judged them before the fix
# ---------------------------------------------------------------------------


def shapes_of(bundle: TaskBundle) -> dict[str, tuple[Sequence[Call], bool, bool]]:
    """Every episode a bundle can express: name -> (calls, reply, turn limit hit)."""
    out: dict[str, tuple[Sequence[Call], bool, bool]] = {
        "reference": (bundle.reference_calls, True, False)}
    for label, calls in bundle.negative_controls.items():
        out[label] = (calls, label != "turn_limit", label == "turn_limit")
    return out


def guard_record() -> Iterator[tuple[str, dict[str, str]]]:
    """Each depth and distractor bundle's episodes, keyed `arm|strictness|seed`: each episode's
    outcome by name, and `sha256`, the hash of every episode's `to_dict()` (outcome, turn count,
    horizon, confidence and `meta`) as canonical JSON.  The tool messages are the engine's, as
    the scripted policies make them."""
    for rendered in BUILT_IN:
        if spec_of(rendered).knob not in ("depth", "distractor"):
            continue
        for strictness in ("strict", "leaky"):
            spec = spec_of(rendered, strictness)
            for seed in SEEDS:
                bundle = generate(spec, seed)
                entry: dict[str, str] = {}
                whole: dict[str, Any] = {}
                for name, (calls, reply, limit) in shapes_of(bundle).items():
                    got = episode(spec, bundle, calls, engine_answers(bundle, calls),
                                  reply=reply, turn_limit=limit)
                    entry[name] = got.outcome
                    whole[name] = got.to_dict()
                canonical = json.dumps(whole, sort_keys=True, separators=(",", ":"))
                entry["sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                yield f"{rendered}|{strictness}|{seed}", entry


def test_depth_and_distractor_episodes_are_unchanged() -> None:
    """Guard: on every depth and distractor arm, strict and leaky, at two seeds, the reference
    and every negative control get the outcome, turn count, horizon and `meta` they got on
    main before the fix, at main's default generator version.  The fixture was recorded there and
    is never rewritten."""
    recorded = json.loads(GUARD.read_text(encoding="utf-8"))["bundles"]
    now = dict(guard_record())
    assert sorted(now) == sorted(recorded)
    changed = {key: (recorded[key], value) for key, value in now.items()
               if recorded[key] != value}
    assert not changed, dict(list(changed.items())[:5])


# ---------------------------------------------------------------------------
# fetch_encoding
# ---------------------------------------------------------------------------

BLOB = b"o200k_base stand-in bytes\n"
URL = "https://example.invalid/encodings/o200k_base.tiktoken"
SHA = hashlib.sha256(BLOB).hexdigest()


@dataclasses.dataclass
class Stand:
    """The moved encoding path, and the URLs the stand-in download was asked for."""

    path: pathlib.Path
    fetched: list[str]


@pytest.fixture
def stand(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Stand:
    """The encoding path moved into the test's folder, its source a stand-in URL and hash, and
    the download answered locally with the stand-in bytes."""
    target = tmp_path / "data" / "o200k_base.tiktoken"
    monkeypatch.setattr(fetch_encoding, "ENCODING_PATH", target)
    monkeypatch.setattr(fetch_encoding, "encoding_source", lambda: (URL, SHA))
    fetched: list[str] = []

    def read_file(url: str) -> bytes:
        fetched.append(url)
        return BLOB

    monkeypatch.setattr(tiktoken.load, "read_file", read_file)
    return Stand(target, fetched)


def printed(target: pathlib.Path, verb: str) -> str:
    return f"o200k_base: {verb}\n  path   {target}\n  sha256 {SHA}\n"


def test_no_file_is_said_to_be_fetched(stand: Stand,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    assert fetch_encoding.main([]) == 0
    assert stand.path.read_bytes() == BLOB
    assert capsys.readouterr().out == printed(stand.path, f"fetched from {URL}")


def test_a_damaged_file_replaced_is_said_to_be_fetched(
        stand: Stand, capsys: pytest.CaptureFixture[str]) -> None:
    """A file whose sha256 is not the expected one is fetched again and replaced, and the line
    says it was fetched, not that it was already present."""
    stand.path.parent.mkdir(parents=True)
    stand.path.write_bytes(b"damaged")
    assert fetch_encoding.main([]) == 0
    assert stand.path.read_bytes() == BLOB
    assert stand.fetched == [URL]
    assert capsys.readouterr().out == printed(stand.path, f"fetched from {URL}")


def test_a_good_file_with_force_is_said_to_be_fetched(
        stand: Stand, capsys: pytest.CaptureFixture[str]) -> None:
    stand.path.parent.mkdir(parents=True)
    stand.path.write_bytes(BLOB)
    assert fetch_encoding.main(["--force"]) == 0
    assert stand.fetched == [URL]
    assert capsys.readouterr().out == printed(stand.path, f"fetched from {URL}")


def test_a_good_file_is_said_to_be_already_present_and_nothing_is_fetched(
        stand: Stand, capsys: pytest.CaptureFixture[str]) -> None:
    stand.path.parent.mkdir(parents=True)
    stand.path.write_bytes(BLOB)
    assert fetch_encoding.main([]) == 0
    assert stand.fetched == []
    assert stand.path.read_bytes() == BLOB
    assert capsys.readouterr().out == printed(stand.path, "already present")


def test_two_fetches_at_once_both_succeed_and_leave_no_temporary_file(
        stand: Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two fetches whose temporary writes both land before either is moved into place both
    return the path, the file is the expected one, and nothing else is left in its folder.  A
    fetch that never writes a temporary file this way, or waits for the other, is not held up
    past the barrier's timeout."""
    both_written = threading.Barrier(2, timeout=5)
    original = pathlib.Path.write_bytes

    def write_then_wait(self: pathlib.Path, data: bytes) -> int:
        written = original(self, data)
        if self.parent == stand.path.parent and self != stand.path:
            try:
                both_written.wait()
            except threading.BrokenBarrierError:
                pass
        return written

    monkeypatch.setattr(pathlib.Path, "write_bytes", write_then_wait)
    failed: list[BaseException] = []
    returned: list[pathlib.Path] = []

    def one() -> None:
        try:
            returned.append(fetch_encoding.fetch(force=True))
        except BaseException as raised:  # noqa: BLE001 - recorded for the assertion
            failed.append(raised)

    threads = [threading.Thread(target=one) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert failed == [], failed
    assert returned == [stand.path, stand.path]
    assert stand.path.read_bytes() == BLOB
    assert sorted(path.name for path in stand.path.parent.iterdir()) == [stand.path.name]


def test_the_module_run_by_its_path_prints_its_help() -> None:
    done = subprocess.run([sys.executable, fetch_encoding.__file__, "--help"],
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage: "), done.stdout
    assert "o200k_base" in done.stdout and "--force" in done.stdout
    assert done.stderr == ""
