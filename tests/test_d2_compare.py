"""D2.7: `card --compare published` comes back (spec section 3.6, ruling 12).

* **A run on generator "4"'s built-in tasks** is compared with each version 2 card on the arms they
  share, through the cards' own machinery (`comparable`, `_COMPARABLE`, `render_side_by_side`):
  exit 0, `ok`, and `compare.md` setting the shared levels side by side, nothing pooled.  A run
  whose decoding or call cap differs is still compared, with each difference named first; the
  `--json` document lists them as `differences`.  Any other field the cards must share that
  differs (the seed list, the attempts) is said in one line, as the machinery says it, and nothing
  is set side by side.
* **A run on an older generator** is refused in one line that says "the generators differ" and
  names both generators by their hashes' first twelve characters (`provenance.SHOWN`): exit 0,
  `different`, as `card --compare published` has answered since 0.2.  So code and docs agree.
  Before the filing, the published cards are the generator-0 ones, and a run on generator "4" is
  refused the same way, its generator and theirs named.
* **The archive is never the default**: a run is compared with the current cards only.
* **Own-tools runs** keep today's behaviour: `different`, nothing pooled.
* **`card`'s `next:` line** offers `card --compare published` again, where following it works.

The run folders are copies of `tests/fd4_support.py`'s scenarios at generator "4".  The published
cards are a `calibration/` layout (`d2_support.archive_layout` with a version 2 card made to
match a run's seeds and attempts), the data of a copy of the package (`d2_support.package_copy`)
run as a user runs it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests.d2_support import (
    BUILT_IN_HASH,
    FOLDER,
    GENERATOR_0_HASH,
    GENERATOR_3_HASH,
    LUNA,
    SHOWN,
    archive_layout,
    card_folder,
    cli_in,
    design_records,
    package_copy,
    three,
    v2_block,
)
from tests.fd3_support import needs_uv
from tests.fd4_support import RunFolders, fd4_runs
from tests.fd5_support import World, world
from tests.pv_support import copy_run, invoke_json, rewrite_first_line
from tests.test_o2_run import own_run

__all__ = ["fd4_runs", "own_run", "world"]

pytestmark = needs_uv


def run_of(fd4_runs: RunFolders, name: str, where: Path) -> Path:
    return copy_run(fd4_runs[name].folder, where / f"{name}-run")


def plan_of(folder: Path) -> dict[str, Any]:
    held: dict[str, Any] = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["plan"]
    return held


def matching_layout(where: Path, run: Path, **replace: Any) -> Path:
    """`calibration/` after the filing, with one current card, gpt-6-luna's, on the run's own
    seeds and attempts and at its decoding unless `replace` says otherwise."""
    plan = plan_of(run)
    seeds = [int(seed) for seed in plan["seeds"]]
    attempts = int(plan["attempts"])
    decoding = dict(cal.card_from_run(run).artifact.provenance.decoding)
    block = v2_block(seeds=seeds, attempts=attempts, decoding=decoding)
    block.update(replace)
    root = archive_layout(where / "calibration")
    records = design_records({"depth:d1": len(seeds)}, seeds=seeds, attempts=attempts,
                             default=0)
    card_folder(root / FOLDER[LUNA], records, block)
    return root


def compare_in(pkg: Path, run: Path, cwd: Path) -> dict[str, Any]:
    done = cli_in(pkg, ["card", str(run), "--compare", "published", "--json"], cwd=cwd)
    assert done.returncode == 0, (done.stdout, done.stderr)
    document: dict[str, Any] = json.loads(done.stdout)
    return document


def next_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip().startswith("next:")]


# ---------------------------------------------------------------------------
# a run on generator 4, beside a version 2 card
# ---------------------------------------------------------------------------


def test_a_run_measured_the_cards_way_is_set_beside_the_card_on_the_arms_they_share(
    fd4_runs: RunFolders, world: World
) -> None:
    run = run_of(fd4_runs, "strict", world.tmp)
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, run))
    document = compare_in(pkg, run, world.tmp)
    assert document["verdict"] == "ok", document
    assert document["differences"] == []
    assert document["shared"] == ["depth:d1"]
    text = (run / "card" / "compare.md").read_text(encoding="utf-8")
    assert "`depth:d1`" in text
    mine = cal.card_from_run(run).artifact
    (cell,) = [c for c in mine.cells if c["arm_id"] == "depth:d1"]
    assert three(cell["pass_at_1"]) in text
    assert "1.000" in text  # the version 2 card's depth:d1: every attempt passed
    assert "gpt-5-nano-2025-08-07" not in text and "Qwen3-8B" not in text, "not the archive"


@pytest.mark.parametrize("differs", ["decoding", "max_model_calls", "both"])
def test_a_run_whose_decoding_or_cap_differs_is_compared_with_each_difference_first(
    fd4_runs: RunFolders, world: World, differs: str
) -> None:
    run = run_of(fd4_runs, "strict", world.tmp)
    decoding = dict(cal.card_from_run(run).artifact.provenance.decoding)
    changed: dict[str, Any] = {}
    if differs in ("decoding", "both"):
        changed["decoding"] = {**decoding, "max_tokens": 8192 if decoding["max_tokens"] != 8192
                               else 4096}
    if differs in ("max_model_calls", "both"):
        changed["max_model_calls"] = 16
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, run, **changed))
    document = compare_in(pkg, run, world.tmp)
    assert document["verdict"] == "ok", document
    expected = [name for name in ("decoding", "max_model_calls") if name in changed]
    assert document["differences"] == expected
    text = (run / "card" / "compare.md").read_text(encoding="utf-8")
    first_level = text.index("`depth:d1`")
    named = text[:first_level]
    if "decoding" in changed:
        assert "the decoding differs" in named
    if "max_model_calls" in changed:
        assert re.search(r"\b16\b", named) and re.search(r"\b32\b", named), named
    assert text.count("`depth:d1`") >= 1


def test_a_run_on_other_seeds_is_said_in_one_line_and_set_beside_nothing(
    fd4_runs: RunFolders, world: World
) -> None:
    strict = run_of(fd4_runs, "strict", world.tmp)
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, strict))
    other = run_of(fd4_runs, "first_look", world.tmp)
    document = compare_in(pkg, other, world.tmp)
    assert document["verdict"] == "different", document
    assert "the seed lists differ" in document["sentence"]
    body = (other / "card" / "compare.md").read_text(encoding="utf-8")
    assert body == document["sentence"] + "\n"


# ---------------------------------------------------------------------------
# a run on an older generator, and the cards before the filing
# ---------------------------------------------------------------------------


def test_a_run_on_an_older_generator_is_refused_naming_both_generators(
    fd4_runs: RunFolders, world: World
) -> None:
    run = run_of(fd4_runs, "strict", world.tmp)
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, run))
    rewrite_first_line(run, builtin_generator_hash=GENERATOR_3_HASH, generator_version="3")
    document = compare_in(pkg, run, world.tmp)
    assert document["verdict"] == "different", document
    sentence = document["sentence"]
    assert "the generators differ" in sentence
    assert GENERATOR_3_HASH[:SHOWN] in sentence and BUILT_IN_HASH[:SHOWN] in sentence
    assert "\n" not in sentence
    assert (run / "card" / "compare.md").read_text(encoding="utf-8") == sentence + "\n"


def test_before_the_filing_a_run_on_generator_4_is_refused_naming_generator_0(
    fd4_runs: RunFolders, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On the checkout as it stands until the filing session, the published cards are the two
    generator-0 cards: the same refusal, with their generator named.  After the filing a run on
    generator "4" is compared instead (the tests above)."""
    from tests.d2_support import REPO

    if (REPO / "calibration" / "generator-0").is_dir():
        pytest.skip("the archive has moved: the version 2 cards are the published ones")
    run = run_of(fd4_runs, "strict", world.tmp)
    ran, document = invoke_json(["card", str(run), "--compare", "published"], monkeypatch)
    assert ran.code == 0 and document["verdict"] == "different", ran
    sentence = document["sentence"]
    assert "the generators differ" in sentence
    assert BUILT_IN_HASH[:SHOWN] in sentence and GENERATOR_0_HASH[:SHOWN] in sentence
    assert "earlier build" not in sentence
    assert (run / "card" / "compare.md").read_text(encoding="utf-8") == sentence + "\n"


# ---------------------------------------------------------------------------
# own tools, and the next: line
# ---------------------------------------------------------------------------


def test_an_own_tools_run_keeps_todays_answer_beside_version_2_cards(world: World,
                                                                     own_run: Any) -> None:
    run = copy_run(own_run.folder, world.tmp / "own-run")
    layout = archive_layout(world.tmp / "calibration")
    records = design_records({}, seeds=[int(s) for s in plan_of(run)["seeds"]], attempts=1)
    card_folder(layout / FOLDER[LUNA], records,
                v2_block(seeds=[int(s) for s in plan_of(run)["seeds"]], attempts=1))
    pkg = package_copy(world.tmp, cards=layout)
    document = compare_in(pkg, run, world.tmp)
    assert document["verdict"] == "different", document
    assert "different tasks" in document["sentence"]
    text = (run / "card" / "compare.md").read_text(encoding="utf-8")
    assert "# Cards side by side" not in text


def test_card_offers_the_comparison_again_where_following_it_works(
    fd4_runs: RunFolders, world: World
) -> None:
    run = run_of(fd4_runs, "strict", world.tmp)
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, run))
    shown = cli_in(pkg, ["card", str(run), "--force"], cwd=world.tmp)
    assert shown.returncode == 0, shown.stderr
    offered = next_lines(shown.stdout)
    assert len(offered) == 1 and "--compare published" in offered[0], shown.stdout
    followed = compare_in(pkg, run, world.tmp)
    assert followed["verdict"] == "ok"
    asked = cli_in(pkg, ["card", str(run), "--compare", "published"], cwd=world.tmp)
    assert next_lines(asked.stdout) == [], "asking for it does not suggest it again"


def test_card_offers_no_comparison_that_would_be_refused(fd4_runs: RunFolders, world: World
                                                         ) -> None:
    strict = run_of(fd4_runs, "strict", world.tmp)
    pkg = package_copy(world.tmp, cards=matching_layout(world.tmp, strict))
    other = run_of(fd4_runs, "first_look", world.tmp)
    shown = cli_in(pkg, ["card", str(other), "--force"], cwd=world.tmp)
    assert shown.returncode == 0, shown.stderr
    assert next_lines(shown.stdout) == [] and "--compare" not in shown.stdout

