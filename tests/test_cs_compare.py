"""`card --compare OTHER_RUN` on two runs whose sampling settings differ.

OpenAI takes some models' tool calls at the effort `none` only, and Anthropic's endpoint does not
read that value, so no pair of settings was the same for one of those models and a Claude model,
and the two could not be compared at all.

- **CS.1** two runs that differ in their sampling settings alone are `ok`.  The line names each
  setting that differs with both values, first, and says that a shift is the model's and its
  settings' together; `compare.md` starts with the line, and `--json` has `differences`.
- **CS.2** the values follow the order the two folders are given in.
- **CS.3** a setting that is the same is not named, whichever one differs.
- **CS.4** one model with two settings is not said to be a change of model; one model's name with
  two revisions, or with one on one side only, is not said to be the same model.
- **CS.5** any other difference refuses as it does without a sampling difference, in the same words.
- **CS.6** a cap on model calls that differs beside the settings is named with them; alone, it
  is named by itself.
- **CS.7** a run that recorded nothing keeps its note, and refuses where its tasks are others.
- **CS.8** the same holds on your own tools, where `[own]` settings that differ still refuse.
- **CS.9** settings that cannot be named with both values are not let through.
- **CS.10** two runs with the same settings are answered as they were, and `--json` has
  `differences` whatever the answer.

The seeds, the attempts, the generator, the levels and the unknown setting guard answers that were
right before; the strictness and the split were hidden behind the sampling settings.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from tests.cs_support import SENT, UNSENT, with_plan
from tests.fd3_support import needs_uv
from tests.fd4_support import RunFolders, fd4_runs
from tests.fd5_support import World, invoke, world
from tests.pv_support import PROG, RECORD, invoke_json, rewrite_first_line
from tests.test_o2_run import OwnRun, own_run

__all__ = ["fd4_runs", "own_run", "world"]

SAME_WAY = "measured the same tasks the same way"
TWO_MODELS = ("both measured the same tasks, so a shift between them is the model's and its "
              "settings' together, not the model's alone")
ONE_MODEL = ("both measured the same tasks with the same model, so a shift between them is the "
             "settings', not a model's")
END = ": compare.md sets them side by side"


def setting(name: str, sent: str, unsent: str) -> tuple[str, str, str]:
    return (name, sent, unsent)


TWO = (setting("top_p", "1.0", "not sent"), setting("reasoning_effort", "none", "not sent"))


@dataclasses.dataclass(frozen=True)
class Answer:
    document: dict[str, Any]
    page: str
    first: str
    """The text form's first line."""
    text: str


def listed(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def said(a: str, b: str, settings: tuple[tuple[str, str, str], ...], what: str,
         meaning: str) -> str:
    """The line the docs give, worked out here from the settings that differ."""
    ran = listed([f"{name} {value}" for name, value, _ in settings])
    other = listed([f"{name} {value}" for name, _, value in settings])
    return f"{what} differ: {a} ran with {ran}, {b} with {other}; {meaning}{END}"


def compare(a: Path, b: Path, monkeypatch: pytest.MonkeyPatch) -> Answer:
    ran, document = invoke_json(["card", str(a), "--compare", str(b)], monkeypatch)
    assert ran.code == 0, ran
    assert not (b / "card").exists(), "nothing of the other run's is written"
    page = (a / "card" / "compare.md").read_text(encoding="utf-8")
    text = invoke(["card", str(a), "--compare", str(b)], prog=PROG, monkeypatch=monkeypatch)
    assert text.code == 0, text
    return Answer(document=document, page=page, first=text.first, text=text.out)


def named_first(answer: Answer, sentence: str, a: str, b: str,
                settings: tuple[tuple[str, str, str], ...], differences: list[str]) -> None:
    """`ok` with the difference first, in the line, the page and `--json`."""
    document, page = answer.document, answer.page
    assert document["verdict"] == "ok", document
    assert document["sentence"] == sentence
    assert document["differences"] == differences
    assert " ".join(answer.text.split()).startswith(f"ok {sentence} ")
    assert page.startswith(sentence + "\n\n## What produced each\n")
    before, _, after = page.partition("# Cards side by side\n")
    assert after, page
    lead, _, rest = after.partition("They were not measured the same way in every respect:\n\n")
    bullets, _, levels = rest.partition("\n\n")
    assert bullets.splitlines() == [f"- {name}: {one} in {a}, {two} in {b}"
                                    for name, one, two in settings]
    assert lead.strip().startswith("2 cards of the same tasks: ")
    for run in (a, b):
        assert re.search(rf"^\| `[^`]+` \| {re.escape(run)} \|", levels, re.M), (run, levels)
    for text in (page, answer.text, json.dumps(document)):
        assert SAME_WAY not in text and "cards measured the same way" not in text


def refused(answer: Answer) -> str:
    """`different`: no figure of one is set beside the other's, and nothing is named."""
    document, page = answer.document, answer.page
    assert document["verdict"] == "different", document
    assert document.get("differences", []) == []
    assert page.startswith(document["sentence"] + "\n")
    assert "# Cards side by side" not in page and "| level | card | model |" not in page
    return str(document["sentence"])


Pair = Callable[..., tuple[Path, Path]]


@pytest.fixture()
def pair(fd4_runs: RunFolders, world: World) -> Pair:
    """Two run folders on one plan's tasks: `a-openai` with the settings of an OpenAI file, and
    `b-claude`, another scenario's folder, with those of an Anthropic one unless told."""
    count = [0]

    def make(other: str = "qwen", decoding: Mapping[str, Any] = UNSENT,
             **changes: Any) -> tuple[Path, Path]:
        count[0] += 1
        where = world.tmp / f"pair-{count[0]}"
        return (with_plan(fd4_runs["strict"].folder, where / "a-openai", decoding=SENT),
                with_plan(fd4_runs[other].folder, where / "b-claude", decoding=decoding,
                          **changes))

    return make


# ---------------------------------------------------------------------------
# the sampling settings alone
# ---------------------------------------------------------------------------


@needs_uv
def test_cs_1_only_the_sampling_settings_differ(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair()
    answer = compare(a, b, monkeypatch)
    sentence = said("a-openai", "b-claude", TWO, "the sampling settings", TWO_MODELS)
    named_first(answer, sentence, "a-openai", "b-claude", TWO, ["decoding"])
    assert sentence == (
        "the sampling settings differ: a-openai ran with top_p 1.0 and reasoning_effort none, "
        "b-claude with top_p not sent and reasoning_effort not sent; both measured the same tasks, "
        "so a shift between them is the model's and its settings' together, not the model's "
        "alone: compare.md sets them side by side")
    assert answer.document["note"] is None and answer.document["changed"] == ["plan_hash"]


@needs_uv
def test_cs_2_the_values_follow_the_order_of_the_folders(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair()
    turned = tuple((name, two, one) for name, one, two in TWO)
    named_first(compare(b, a, monkeypatch),
                said("b-claude", "a-openai", turned, "the sampling settings", TWO_MODELS),
                "b-claude", "a-openai", turned, ["decoding"])


@needs_uv
@pytest.mark.parametrize(("name", "value"), [
    ("temperature", 0.7), ("top_p", 0.9), ("reasoning_effort", "low"), ("max_tokens", 4096),
    ("max_tokens", "not sent"),
])
def test_cs_3_the_one_setting_that_differs_is_named_and_no_other(
    name: str, value: Any, pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair(decoding={**SENT, name: value})
    one = (setting(name, str(SENT[name]), str(value)),)
    answer = compare(a, b, monkeypatch)
    named_first(answer, said("a-openai", "b-claude", one, "the sampling settings", TWO_MODELS),
                "a-openai", "b-claude", one, ["decoding"])
    for other in set(SENT) - {name}:
        assert other not in answer.document["sentence"]


@needs_uv
def test_cs_4_one_model_with_two_settings_is_not_a_change_of_model(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair("strict_again")
    answer = compare(a, b, monkeypatch)
    named_first(answer, said("a-openai", "b-claude", TWO, "the sampling settings", ONE_MODEL),
                "a-openai", "b-claude", TWO, ["decoding"])
    assert "the model's" not in answer.document["sentence"]


@needs_uv
@pytest.mark.parametrize(("one", "other", "meaning"), [
    ("runner@1", "runner@2", TWO_MODELS), ("runner@1", "runner", TWO_MODELS),
    ("runner@1", "runner@1", ONE_MODEL),
])
def test_cs_4_two_revisions_of_a_model_are_not_one_model(
    one: str, other: str, meaning: str, fd4_runs: RunFolders, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = with_plan(fd4_runs["strict"].folder, world.tmp / "a-openai", decoding=SENT, model=one)
    b = with_plan(fd4_runs["strict_again"].folder, world.tmp / "b-claude", decoding=UNSENT,
                  model=other)
    named_first(compare(a, b, monkeypatch),
                said("a-openai", "b-claude", TWO, "the sampling settings", meaning),
                "a-openai", "b-claude", TWO, ["decoding"])


# ---------------------------------------------------------------------------
# another difference beside them
# ---------------------------------------------------------------------------


@needs_uv
@pytest.mark.parametrize(("other", "changes", "words"), [
    ("first_look", {}, "the seed lists differ: one card used 2 tasks per level and the other 3"),
    ("qwen", {"attempts": 2}, "the attempts differ: one card made 1 per task and the other 2"),
    ("leaky", {}, "the strictness differs: one card scores strict arms and the other leaky"),
    ("train", {}, "the splits differ: one card's tasks are from the eval split and the other's "
                  "from the train"),
    ("generator_0", {}, "were made by different generators"),
    ("partly_covered", {}, "no level is on both"),
], ids=["seeds", "attempts", "strictness", "split", "generator", "no shared level"])
def test_cs_5_another_difference_refuses_as_it_does_alone(
    other: str, changes: dict[str, Any], words: str, pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    beside = refused(compare(*pair(other, **changes), monkeypatch))
    alone = refused(compare(*pair(other, SENT, **changes), monkeypatch))
    assert words in beside
    assert beside == alone
    assert "sampling" not in beside and "decoding" not in beside


@needs_uv
def test_cs_10_a_refusal_has_the_key_too(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    assert compare(*pair("leaky"), monkeypatch).document["differences"] == []


@needs_uv
def test_cs_6_a_cap_on_model_calls_beside_the_settings_is_named_with_them(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair(max_model_calls=16)
    three = (*TWO, setting("max_model_calls", "32", "16"))
    named_first(compare(a, b, monkeypatch),
                said("a-openai", "b-claude", three,
                     "the sampling settings and the cap on model calls", TWO_MODELS),
                "a-openai", "b-claude", three, ["decoding", "max_model_calls"])


@needs_uv
def test_cs_6_a_cap_on_model_calls_alone_is_named_by_itself(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair(decoding=SENT, max_model_calls=16)
    one = (setting("max_model_calls", "32", "16"),)
    sentence = said("a-openai", "b-claude", one, "the cap on model calls", TWO_MODELS)
    named_first(compare(a, b, monkeypatch), sentence.replace(" differ:", " differs:", 1),
                "a-openai", "b-claude", one, ["max_model_calls"])


@needs_uv
def test_cs_6_and_10_the_same_settings_are_answered_as_they_were(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair(decoding=SENT)
    answer = compare(a, b, monkeypatch)
    assert answer.document["verdict"] == "ok"
    assert answer.document["sentence"] == f"a-openai and b-claude {SAME_WAY}{END}"
    assert answer.document["differences"] == []
    assert answer.page.startswith("## What produced each\n")
    assert "2 cards measured the same way: " in answer.page
    assert "not measured the same way" not in answer.page


# ---------------------------------------------------------------------------
# a run that recorded nothing
# ---------------------------------------------------------------------------


@needs_uv
@pytest.mark.parametrize("gone", [("b-claude",), ("a-openai",), ("a-openai", "b-claude")],
                         ids=["the other", "this one", "both"])
def test_cs_7_a_run_that_recorded_nothing_keeps_its_note(
    gone: tuple[str, ...], pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair()
    for folder in (a, b):
        if folder.name in gone:
            (folder / RECORD).unlink()
    answer = compare(a, b, monkeypatch)
    named_first(answer, said("a-openai", "b-claude", TWO, "the sampling settings", TWO_MODELS),
                "a-openai", "b-claude", TWO, ["decoding"])
    note = str(answer.document["note"])
    if len(gone) == 2:
        assert note == ("note: a-openai and b-claude were made before poisson-tasks 0.2.0 and "
                        "recorded nothing of what produced them; their task ids match, so the "
                        "tasks are the same")
    else:
        (kept,) = {"a-openai", "b-claude"} - set(gone)
        assert note == (f"note: {gone[0]} was made before poisson-tasks 0.2.0 and recorded nothing "
                        f"of what produced it; its task ids match {kept}'s, so the tasks are the "
                        "same")


@needs_uv
def test_cs_7_a_run_that_recorded_nothing_on_other_tasks_refuses(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair("generator_0")
    (b / RECORD).unlink()
    assert refused(compare(a, b, monkeypatch)).startswith(
        "a-openai and b-claude did not measure the same tasks, and b-claude recorded nothing")


@needs_uv
def test_cs_7_another_version_is_a_note_beside_the_settings(
    pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = pair()
    rewrite_first_line(b, poisson_tasks_version="99.0.0")
    answer = compare(a, b, monkeypatch)
    named_first(answer, said("a-openai", "b-claude", TWO, "the sampling settings", TWO_MODELS),
                "a-openai", "b-claude", TWO, ["decoding"])
    assert "b-claude with poisson-tasks 99.0.0" in str(answer.document["note"])


# ---------------------------------------------------------------------------
# your own tools
# ---------------------------------------------------------------------------


def with_other_task_ids(folder: Path) -> None:
    """Every task id of the run's attempts moved, as another `[own]` setting moves them."""
    found = 0
    for path in folder.glob("*/traces.jsonl"):
        text = path.read_text(encoding="utf-8")
        for task_id in set(re.findall(r'"task_id": ?"([^"]+)"', text)):
            turned = task_id[:-1] + ("0" if task_id[-1] != "0" else "1")
            text, found = text.replace(task_id, turned), found + 1
        path.write_text(text, encoding="utf-8")
    assert found


@needs_uv
def test_cs_8_on_your_own_tools(
    own_run: OwnRun, fd4_runs: RunFolders, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = with_plan(own_run.folder, world.tmp / "own" / "a-openai", decoding=SENT)
    b = with_plan(own_run.folder, world.tmp / "own" / "b-claude", decoding=UNSENT,
                  model="claude-haiku-5-5")
    named_first(compare(a, b, monkeypatch),
                said("a-openai", "b-claude", TWO, "the sampling settings", TWO_MODELS),
                "a-openai", "b-claude", TWO, ["decoding"])

    held = json.loads((own_run.folder / "plan.json").read_text(encoding="utf-8"))["plan"]["own"]
    other = with_plan(own_run.folder, world.tmp / "ids" / "b-claude", decoding=UNSENT,
                      own={**held, "name": "acme-other"})
    with_other_task_ids(other)
    assert refused(compare(a, other, monkeypatch)) == (
        "a-openai and b-claude did not measure the same tasks: their [own] settings differ")

    built_in = with_plan(fd4_runs["strict"].folder, world.tmp / "built-in" / "b-claude",
                         decoding=UNSENT)
    assert "a-openai on your own tools, b-claude on the built-in tasks" in refused(
        compare(a, built_in, monkeypatch))


# ---------------------------------------------------------------------------
# settings that cannot be named
# ---------------------------------------------------------------------------


@needs_uv
@pytest.mark.parametrize("known", [SENT, UNSENT], ids=["it alone", "beside two that can"])
def test_cs_9_a_setting_this_version_does_not_know_refuses(
    known: dict[str, Any], pair: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan a later version wrote may hold a sampling setting with no name here.  (guard)"""
    a, b = pair(decoding={**known, "min_p": 0.1})
    assert "the decoding differs" in refused(compare(a, b, monkeypatch))
