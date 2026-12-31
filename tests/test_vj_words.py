"""The words of an attempt's sentence, and the hashes, frozen as tests.

- **VJ9** No sentence the package writes about an attempt says "the model": it says "the agent",
  in `verify --transcript`, in the self-check, in `generate --show` and in the JUnit file of
  `test`.  What the agent itself wrote is not the package's sentence.
- **VJ10** (guard) The four hashes are what they were, and no hashed module imports the one that
  lists the calls.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from poisson_tasks import outcomes, tasks
from tests import pb_support as pb
from tests import ty_support as ty
from tests import vj_support as vj
from tests.fd5_support import World, strict_json, world
from tests.vj_proof import SENTENCES

__all__ = ["world"]

THE_MODEL = re.compile(r"\bthe model\b", re.IGNORECASE)
MEANING = {
    **SENTENCES,
    "api_error": "The agent's provider returned an error, so the attempt was not scored.",
    "wall_timeout": "The attempt ran out of time before it finished, so it was not scored."}


# ---------------------------------------------------------------------------
# VJ9: the agent
# ---------------------------------------------------------------------------


def test_vj9_the_table_every_sentence_comes_from_says_the_agent() -> None:
    assert dict(outcomes.MEANING) == MEANING
    assert set(MEANING) == set(tasks.OUTCOMES)
    assert not [label for label, words in outcomes.MEANING.items() if THE_MODEL.search(words)]


@pytest.mark.parametrize("which", ["acme", "ledger"])
def test_vj9_verify_says_the_agent_and_keeps_what_the_agent_wrote(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each wrong answer the job ships with, and its solution."""
    bundle = vj.job(which, "depth:d1", ty.seed_list()[0])
    seen = set()
    for calls in (bundle.reference_calls, *bundle.negative_controls.values()):
        made = vj.turns("wrong", bundle, [(name, sent) for name, sent in calls],
                        "The model says the model is done.")
        text, document = vj.show(made, monkeypatch)
        seen.add(document["strict"])
        assert document["sentence"].endswith(f": {MEANING[document['strict']]}")
        assert document["reply"] == "The model says the model is done."
        ours = text.replace("The model says the model is done.", "")
        assert not THE_MODEL.search(ours), ours
    assert len(seen) >= 4, seen


@pytest.mark.parametrize("which", ["acme", "ledger"])
def test_vj9_the_self_check_and_generate_show_say_the_agent(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    if which == "acme":
        ty.own_folder(world.work, "depth")
        named = ["--arm", "depth:d1", "--task", "1"]
    else:
        named = ["--arm", "depth:d1", "--task", "1"]
    checked = vj.call(["verify", "--self-check", *named], monkeypatch)
    data = strict_json(vj.call(["verify", "--self-check", *named, "--json"], monkeypatch).out)
    shown = vj.call(["generate", *named, "--show"], monkeypatch)
    assert checked.code == 0 and shown.code == 0, (checked, shown)
    said = [MEANING[label] for label in data["wrong_answers"].values()]
    assert said and list(data["meaning"].values()) == said
    for ran in (checked, shown):
        words = re.sub(r"\s+", " ", ran.out)
        assert all(sentence in words for sentence in said), ran
        # the heading over what the task shows is not a sentence about an attempt
        assert not THE_MODEL.search(ran.out.replace("what the model is shown", "")), ran


def test_vj9_the_junit_files_failures_say_the_agent(tmp_path: Path) -> None:
    """Its `type`, which programs read, is the label, as it was."""
    folder = pb.set_copy(tmp_path / "set")
    done = pb.command(
        ["test", "--agent", "python -m poisson_tasks.agent_example --wrong wrong_state", "--arm",
         "faults:f0", "--seeds", "1,5", "--junit", "results.xml"], folder,
        PATH=pb.python_first(tmp_path / "bin"))
    assert done.returncode == 4, done.stdout + done.stderr
    text = (folder / "results.xml").read_text(encoding="utf-8")
    failures = list(ElementTree.fromstring(text).iter("failure"))
    assert [each.get("type") for each in failures] == ["wrong_state"] * 2
    assert all(MEANING["wrong_state"] in str(each.get("message")) for each in failures), text
    assert not THE_MODEL.search(text), text


# ---------------------------------------------------------------------------
# VJ10: the hashes
# ---------------------------------------------------------------------------

OWN_TOOLS, BUILT_IN = "f01bcf327965f6c8", "98cbd21dc912bed4"
ENGINE, VOCABULARY = "03ade70a2fb8c7db", "9f3a8c4f4711574e"


def test_vj10_the_four_hashes_are_what_they_were() -> None:
    own = vj.job("payments", "depth:d2", 1)
    ledger = vj.job("ledger", "depth:d1", 404)
    package = Path(str(tasks.__file__)).parent
    words = (package / "data" / "vocabulary-v2.json").read_bytes()
    assert (own.generator_hash[:16], ledger.generator_hash[:16], ledger.engine_hash[:16],
            hashlib.sha256(words).hexdigest()[:16]) == (OWN_TOOLS, BUILT_IN, ENGINE, VOCABULARY)


def _imports(module: str) -> set[str]:
    """The package's modules `module` imports anywhere in its text."""
    path = Path(str(importlib.import_module(module).__file__))
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {each.name for each in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {f"{node.module or ''}.{each.name}" for each in node.names}
    return {name.rpartition(".")[2] for name in found}


def test_vj10_no_hashed_module_imports_the_one_that_lists_the_calls() -> None:
    from tests.test_ty_guards import HASHED

    for name in HASHED:
        assert "attempt_view" not in _imports(name), name


def test_vj10_the_listed_calls_come_with_no_model_and_no_network(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A guard: `invoke` refuses the network, and no provider's library is loaded for it."""
    attempt = vj.named()["refunded twice after a timeout"]
    before = set(sys.modules)
    ran = vj.call([*vj.argv_of(attempt), "--json"], monkeypatch)
    document: dict[str, Any] = json.loads(ran.out)
    assert document["strict"] == "collateral_mutation" and ran.connections == []
    assert not {"openai", "anthropic", "verifiers"} & (set(sys.modules) - before)
