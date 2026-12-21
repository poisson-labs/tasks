"""What other programs read from Tasks, listed in the docs as promised, frozen as tests.

`docs/python.md` gains a section, "What other programs may read": the engine's two pure
functions, the published card's files and the keys of its `artifact.json`, found through
`cards.published()`, and the keys of `knob_status.json`, read through `arms.knob_status()`.  Every
test here reads its names and keys from that section's text, so it holds the docs, not a copy.

**How the section is read.**  A name is a backticked `poisson_tasks.<module>.<name>` (a trailing
`()` allowed).  A signature is a backticked `<name>(<parameters>) -> <return>` whose name is the
last part of a listed name.  Within the section, a subsection whose heading names `artifact.json`
lists that file's keys, and one whose heading names `knob_status.json` lists that file's: in each,
every backticked bare identifier (letters, digits and `_`, optionally followed by `[]`) is a key
of that file, at any depth.  File names, schema names and calls are not bare identifiers.

- I10.1: the names include at least `poisson_tasks.engine.init_state`,
  `poisson_tasks.engine.apply`, `poisson_tasks.cards.published` and
  `poisson_tasks.arms.knob_status`; each imports without verifiers; each signature the section
  prints is the code's, its annotations resolved (`inspect.signature(f, eval_str=True)`) and
  read without their modules' names, and the two engine functions' signatures are printed;
- I10.2: every `artifact.json` key the section lists is a key of both published cards'
  `artifact.json`, every `knob_status.json` key is a key of `arms.knob_status()`, and the
  section lists at least `ARTIFACT_KEYS` and `KNOB_STATUS_KEYS`; a failure names the key;
- I10.3: what the site's two builders read is among the keys the section lists;
- I10.4: listing `engine.py` changes no byte of it (`tests/test_cm_frozen.py`, G2.1);
- I10.5: `docs/commands.md`'s "Machine outputs" links to the section, and the link resolves.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
from typing import Any

from tests.cm_support import DOCS, REPO, no_verifiers, section

HEADING = "What other programs may read"
CALL = re.compile(r"^(poisson_tasks(?:\.[A-Za-z_]\w*)+)(?:\(\))?$")
SIGNATURE = re.compile(r"^([A-Za-z_]\w*)\((.*)\)(?:\s*->\s*(.+))?$")
KEY = re.compile(r"^([a-z_][a-z0-9_]*)(?:\[\])?$", re.IGNORECASE)
CARDS = ("gpt-5-nano-2025-08-07", "qwen3-8b-b968826d")

ARTIFACT_KEYS = {
    "cells", "arm_id", "control", "model", "pass_at_1", "pass_at_1_interval", "leaky_at_1",
    "no_call_share", "stopped_short_share", "saturated", "incomplete", "S_observed", "n_declared",
    "episodes_scored", "instrument_count", "leaky_at_1_interval", "overshoot_share",
    "model_calls_median", "tokens_median", "episode_seconds_median", "dollars", "outcome_mix",
    "provenance", "pairs", "arm_a", "arm_b", "verdict", "reach_pairs", "orderings",
}
KNOB_STATUS_KEYS = {"about", "probe", "models", "knobs", "shipped", "outcome", "says"}
"""The keys the section is to list at least."""

SITE_CARD_READS = {
    # the site's scripts/build_tasks_card.py, lines 41-89: each cell's fields, then the card's
    "arm_id", "control", "pass_at_1", "pass_at_1_interval", "leaky_at_1", "leaky_at_1_interval",
    "overshoot_share", "no_call_share", "stopped_short_share", "saturated", "incomplete",
    "S_observed", "n_declared", "episodes_scored", "instrument_count", "model_calls_median",
    "tokens_median", "episode_seconds_median", "dollars", "outcome_mix", "cells", "model",
    "provenance", "pairs", "reach_pairs", "orderings",
}
SITE_PROBE_READS = {
    # the site's scripts/build_tasks_probe.py, line 44: the keys it refuses a file without
    "probe", "models", "knobs",
}
"""What the site's two builders read, copied from them as literals: Tasks does not read the
site's repository."""


def text() -> str:
    return section(DOCS / "python.md", HEADING)


def spans(source: str) -> list[str]:
    return [span.strip() for span in re.findall(r"`([^`\n]+)`", source)]


def subsection(file_name: str) -> str:
    """The part of the section under the subheading that names `file_name`."""
    inside = text().splitlines()
    heads = [line for line in inside if re.match(r"^#{3,}\s", line) and file_name in line]
    assert len(heads) == 1, f"the section has {len(heads)} subheadings naming {file_name}"
    start = inside.index(heads[0]) + 1
    level = len(heads[0].split()[0])
    out = []
    for line in inside[start:]:
        match = re.match(r"^(#+)\s", line)
        if match and len(match.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


def keys_listed(file_name: str) -> set[str]:
    found = set()
    for span in spans(subsection(file_name)):
        match = KEY.match(span)
        if match:
            found.add(match.group(1))
    return found


def keys_in(value: Any, out: set[str] | None = None) -> set[str]:
    out = set() if out is None else out
    if isinstance(value, dict):
        for key, inner in value.items():
            out.add(str(key))
            keys_in(inner, out)
    elif isinstance(value, list):
        for inner in value:
            keys_in(inner, out)
    return out


def _resolve(name: str) -> Any:
    parts = name.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            found: Any = importlib.import_module(".".join(parts[:cut]))
        except ModuleNotFoundError:
            continue
        for part in parts[cut:]:
            found = getattr(found, part)
        return found
    raise AssertionError(f"{name} does not import")


def _plain(signature: str) -> str:
    """A signature without module prefixes or extra spaces."""
    unqualified = re.sub(r"\b(?:[A-Za-z_]\w*\.)+(?=[A-Za-z_])", "", signature)
    return re.sub(r"\s+", " ", unqualified).replace("( ", "(").replace(" )", ")").strip()


# ---------------------------------------------------------------------------
# I10.1
# ---------------------------------------------------------------------------


def test_cm_i10_1_the_listed_names_import_without_verifiers_and_print_their_signatures() -> None:
    names = sorted({CALL.match(span).group(1) for span in spans(text())  # type: ignore[union-attr]
                    if CALL.match(span)})
    wanted = {"poisson_tasks.engine.init_state", "poisson_tasks.engine.apply",
              "poisson_tasks.cards.published", "poisson_tasks.arms.knob_status"}
    assert wanted <= set(names), sorted(wanted - set(names))
    with no_verifiers() as blocked:
        found = {name: _resolve(name) for name in names}
    assert blocked.attempts == [], blocked.attempts
    by_last = {name.rsplit(".", 1)[1]: found[name] for name in names if callable(found[name])}
    printed: dict[str, str] = {}
    for span in spans(text()):
        match = SIGNATURE.match(span)
        if match and match.group(1) in by_last and match.group(2) != "":
            printed[match.group(1)] = span
    assert {"init_state", "apply"} <= set(printed), sorted(printed)
    for last, shown in printed.items():
        code = f"{last}{inspect.signature(by_last[last], eval_str=True)}"
        assert _plain(shown) == _plain(code), (shown, code)


EXAMPLES = ("poisson_tasks.prove_example", "poisson_tasks.agent_example")
"""The modules installed as examples to read: `docs/python.md` lists them in their own table."""


def test_cm_i10_1_no_example_module_is_promised() -> None:
    """An example is source to read and copy, not a name another program may import and rely on;
    `agent_example` joined `prove_example` with `test --agent`."""
    listed = [span for span in spans(text()) if span.startswith(EXAMPLES)]
    assert listed == [], listed


# ---------------------------------------------------------------------------
# I10.2, I10.3
# ---------------------------------------------------------------------------


def test_cm_i10_2_every_listed_artifact_key_is_in_both_published_cards() -> None:
    listed = keys_listed("artifact.json")
    assert ARTIFACT_KEYS <= listed, f"not listed: {sorted(ARTIFACT_KEYS - listed)}"
    for folder in CARDS:
        held = keys_in(json.loads((REPO / "calibration" / folder / "artifact.json").read_text(
            encoding="utf-8")))
        missing = sorted(listed - held)
        assert missing == [], f"{folder}/artifact.json has no {missing}"


def test_cm_i10_2_every_listed_knob_status_key_is_in_the_record() -> None:
    from poisson_tasks import arms

    listed = keys_listed("knob_status.json")
    assert KNOB_STATUS_KEYS <= listed, f"not listed: {sorted(KNOB_STATUS_KEYS - listed)}"
    held = keys_in(arms.knob_status())
    missing = sorted(listed - held)
    assert missing == [], f"knob_status.json has no {missing}"


def test_cm_i10_3_what_the_site_reads_is_listed() -> None:
    unlisted = sorted(SITE_CARD_READS - keys_listed("artifact.json"))
    assert unlisted == [], f"the site's card builder reads unlisted keys: {unlisted}"
    unlisted = sorted(SITE_PROBE_READS - keys_listed("knob_status.json"))
    assert unlisted == [], f"the site's probe builder reads unlisted keys: {unlisted}"


# ---------------------------------------------------------------------------
# I10.5
# ---------------------------------------------------------------------------


def _anchor(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def test_cm_i10_5_machine_outputs_links_to_the_section() -> None:
    machine = section(DOCS / "commands.md", "Machine outputs")
    targets = re.findall(r"\]\(([^)\s]+)\)", machine)
    wanted = f"python.md#{_anchor(HEADING)}"
    assert wanted in targets, (wanted, targets)
    headings = [re.sub(r"^#+\s+", "", line).strip() for line in
                (DOCS / "python.md").read_text(encoding="utf-8").splitlines()
                if re.match(r"^#+\s", line)]
    assert HEADING in headings
