"""`poisson-tasks holdout`: one file that names every task held out from training, and its check.

Without `--check` it reads settings files in three roles (train, validation, test), makes their
tasks on your own tools to compare them, refuses when a job is in two roles, and writes the file.
With `--check` it holds the file against the sha256 you wrote down, against this install, against
the settings files when they are given, and against a training log when one is given.

A line that cannot be read, in the file or in the log, is refused by name and never passed over.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from poisson_tasks import arms, config
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import Context, need_tokenizer, refuse_overwrite, shown, split_of
from poisson_tasks.cli._result import Refusal, Result, Row, Usage

SCHEMA = "poisson-tasks.holdout/1"
"""This command's own `--json` document."""
FILE_SCHEMA = "poisson-tasks.holdout-file/1"
"""The file it writes."""
BUILT_IN = "built-in"
"""What the built-in tasks' world is called in the file."""
ROLES = ("train", "validation", "test")
"""In the order they give way: a job in two of them has to leave the earlier one."""
SPLITS = ("eval", "train")
MOST_SEED = 2**32 - 1
REASONS_SHOWN = 5
"""How many kinds of reason a check of a log prints; `--json` has every one."""
MADE_AT_ONCE = 100
"""How many tasks are made between two updates of the progress line."""
INSTALL_KEYS = ("builtin_generator_hash", "own_generator_hash", "engine_hash", "vocabulary_hash",
                "tokenizer")
TOP_KEYS = ("schema", "poisson_tasks_version", *INSTALL_KEYS, "worlds", *ROLES)
WORLD_KEYS = ("tools", "generator_version")
OWN_WORLD_KEYS = (*WORLD_KEYS, "tool_format", "tool_file_sha256", "tool_spec_hash", "read", "write",
                  "intents", "flows")
TOKENIZER_KEYS = ("encoding", "sha256")
LIST_KEYS = ("name", "world", "split", "strictness", "arms", "seeds", "seed_list_hash")
LOG_KEYS: Mapping[str, tuple[type, str]] = {
    "world": (str, "a name"), "arm": (str, "an arm id"), "split": (str, "eval or train"),
    "seed": (int, f"a whole number from 0 to {MOST_SEED}"), "trained": (bool, "true or false")}
"""What a line of a training log needs: each key, the type of its value and the words for it."""
TASK_ID = "task_id"
"""The one other key that is read: the id of the task that ran, on the lines that have it."""
PLAIN_LEVELS = {"depth": 1, "shape": 1, "spread": 1}
"""The level at which a dial that does not start at 0 turns nothing up; every other dial's is 0."""


def seed_list_hash(seeds: Sequence[int]) -> str:
    """The hash a run and a card give the same list of seeds."""
    return hashlib.sha256(json.dumps(list(seeds)).encode("utf-8")).hexdigest()


def without_repeats(calls: Sequence[tuple[str, Any]]) -> list[str]:
    """A task's right calls as text, a call made again because the tool failed counted once: one
    that stands right after the very same call.  The same call later on, after another, stays, so
    read, write, read is not the same job as read, write."""
    out: list[str] = []
    for name, arguments in calls:
        call = json.dumps([name, arguments], sort_keys=True, ensure_ascii=False)
        if not out or out[-1] != call:
            out.append(call)
    return out


def _named(text: str) -> str:
    """A name out of a file as a line can print it: one with a line end, a control character or
    half a surrogate pair in it as JSON would write it."""
    return text if text.isprintable() else json.dumps(text)


# ---------------------------------------------------------------------------
# the settings files
# ---------------------------------------------------------------------------


class _Task:
    """What is compared of one task on your own tools: its job, which is the request and the right
    calls, and its change, which is the calls that write (`None` for a task that only reads).  A
    tool whose effect is not known counts as one that writes, as it does everywhere in Tasks."""

    __slots__ = ("arm", "change", "job", "request", "seed", "task_id")

    def __init__(self, arm: str, seed: int, bundle: Any) -> None:
        calls = without_repeats(bundle.reference_calls)
        writes = {tool for tool, effect in bundle.effects if effect != "read"}
        changes = sorted(call for call in calls if json.loads(call)[0] in writes)
        self.arm, self.seed, self.request = arm, seed, str(bundle.request)
        self.task_id = str(bundle.task_id)
        self.job = hashlib.sha256(json.dumps([self.request, calls]).encode("utf-8")).digest()
        self.change = (hashlib.sha256(json.dumps(changes).encode("utf-8")).digest() if changes
                       else None)


class _List:
    """One settings file in one role: its world, its arms and its seeds."""

    def __init__(self, role: str, typed: str) -> None:
        from poisson_tasks import knobs

        name, equals, path = typed.partition("=")
        if not equals:
            name, path = Path(typed).stem, typed
        if not name or not path:
            raise Usage(f"--{role} is {typed!r}; it takes FILE or NAME=FILE")
        self.role, self.name, self.path, self.typed = role, name, Path(path), typed
        if not self.path.is_file():
            raise Refusal(f"--{role} names {path}, and there is no file there")
        try:
            self.plan = config.resolve_plan(config.load_config(self.path), root=self.path.parent)
        except config.ConfigError as refused:
            raise Refusal(str(refused)) from None
        # one order, whatever order the settings file lists its dials in
        self.specs = sorted(self.plan.arms, key=lambda spec: (
            arms.DIAL_ORDER.index(spec.knob), spec.level, spec.control is not None,
            spec.control or 0))
        self.dials = {knobs.arm_id(spec): str(spec.knob) for spec in self.specs}
        self.arms = list(self.dials)
        self.plain = {knobs.arm_id(spec) for spec in self.specs
                      if spec.control is None and spec.level == PLAIN_LEVELS.get(spec.knob, 0)}
        self.split = split_of(self.plan)
        self.seeds = [int(seed) for seed in self.plan.seeds]
        self.own = self.plan.own
        self.world = BUILT_IN if self.own is None else str(self.own["name"])
        self.drawn_from = BUILT_IN if self.own is None else str(self.own["file_digest"])
        """What a task is drawn from beside its split and its seed: the tool file, whatever name
        the settings file gives its tools."""
        self.tasks: list[_Task] = []

    @property
    def count(self) -> int:
        return len(self.arms) * len(self.seeds)

    def entry(self) -> dict[str, Any]:
        """The list as the file holds it, in `LIST_KEYS` order."""
        return {"name": self.name, "world": self.world, "split": self.split,
                "strictness": str(self.specs[0].strictness), "arms": self.arms,
                "seeds": self.seeds, "seed_list_hash": seed_list_hash(self.seeds)}

    def world_entry(self) -> dict[str, Any]:
        """The list's world as the file holds it, in `OWN_WORLD_KEYS` order: on your own tools what
        `[own]` declares, and nothing that Tasks worked out for itself."""
        version = str(self.specs[0].generator_version)
        own = self.own
        if own is None:
            from poisson_tasks.engine import EngineSpec

            return {"tools": [tool.name for tool in EngineSpec.load().tools],
                    "generator_version": version}
        from poisson_tasks import provenance

        try:
            tools = [tool.name for tool in config.plan_toolset(self.plan).tools]
            contract = provenance.tool_spec_hash(config.plan_tool_bytes(self.plan))
        except ValueError as refused:
            raise Refusal(f"{own['file']} cannot be hashed: {refused}") from None
        return {
            "tools": tools,
            "generator_version": version,
            "tool_format": str(own["source_format"]),
            "tool_file_sha256": str(own["file_digest"]),
            "tool_spec_hash": contract,
            "read": sorted(own["read"]),
            "write": sorted(own["write"]),
            "intents": {tool: own["intents"][tool] for tool in sorted(own["intents"])},
            "flows": sorted((dict(flow) for flow in own["flows"]),
                            key=lambda flow: json.dumps(flow, sort_keys=True)),
        }


def _refuse_lists(lists: Sequence[_List]) -> None:
    """Refuse a list on the wrong split for its role, an own tool set with the built-in tasks'
    name, and two lists nobody could tell apart."""
    named: dict[tuple[str, str, str], Path] = {}
    for each in lists:
        if each.role == "train" and each.split != "train":
            raise Refusal(f"--train names {each.path}, whose tasks are on the eval split; add "
                          'split = "train" under [tasks], or make the file with init --split train')
        if each.role == "test" and each.split != "eval":
            raise Refusal(f"--test names {each.path}, whose tasks are on the train split; a test "
                          "list is on the eval split, so take split out of its [tasks]")
        if each.own is not None and each.world == BUILT_IN:
            raise Refusal(f"{each.path} calls its tools {BUILT_IN}, which is the built-in tasks' "
                          "name here; give them another under [own] name")
        first = named.setdefault((each.role, each.name, each.world), each.path)
        if first is not each.path:
            raise Refusal(f"{first} and {each.path} are both the {each.role} list {each.name} on "
                          f"{each.world}, so nobody could tell them apart; give one another name, "
                          f"as --{each.role} NAME={each.path}")


# ---------------------------------------------------------------------------
# the file
# ---------------------------------------------------------------------------


def _worlds(lists: Sequence[_List]) -> dict[str, Any]:
    """The file's worlds by name.  One name for two sets of tools, or for one set with other
    intents, is refused by the first key that differs."""
    worlds: dict[str, Any] = {}
    first: dict[str, Path] = {}
    for each in lists:
        entry = each.world_entry()
        held = worlds.setdefault(each.world, entry)
        first.setdefault(each.world, each.path)
        if held != entry:
            key = next(key for key in entry if held.get(key) != entry[key])
            raise Refusal(f"{first[each.world]} and {each.path} both call their tools "
                          f"{each.world}, and their {key} differ, so they make different tasks; "
                          "give one of them another [own] name")
    return {name: worlds[name] for name in sorted(worlds)}


def _in_order(lists: Sequence[_List], role: str) -> list[_List]:
    """The lists of one role as the file and every row order them: by name, then by world."""
    return sorted((each for each in lists if each.role == role),
                  key=lambda each: (each.name, each.world))


def document(lists: Sequence[_List]) -> dict[str, Any]:
    """The held-out file of `lists`, in `TOP_KEYS` order.  Its bytes rest on what the lists are and
    not on the order they were typed in, the folder they are in or the time."""
    from poisson_tasks import provenance

    return {
        "schema": FILE_SCHEMA,
        "poisson_tasks_version": metadata.version("poisson-tasks"),
        **provenance.install_hashes(),
        "worlds": _worlds(lists),
        **{role: [each.entry() for each in _in_order(lists, role)] for role in ROLES},
    }


def _written(value: Any, indent: str) -> str:
    """JSON with two spaces a level, and a list that holds no list and no object on one line."""
    inner = indent + "  "
    if isinstance(value, dict) and value:
        body = ",\n".join(f"{inner}{json.dumps(key, ensure_ascii=False)}: {_written(item, inner)}"
                          for key, item in value.items())
        return f"{{\n{body}\n{indent}}}"
    if isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value):
        body = ",\n".join(inner + _written(item, inner) for item in value)
        return f"[\n{body}\n{indent}]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def dump(held: Mapping[str, Any]) -> bytes:
    """The file's bytes: UTF-8, `\\n` line ends, one at the end."""
    return (_written(dict(held), "") + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# no job in two roles
# ---------------------------------------------------------------------------


def _progress(done: int, total: int) -> None:
    """One line on a terminal, written over itself and wiped at the end; nothing in a pipe."""
    try:
        if not sys.stderr.isatty():
            return
        words = f"making tasks to compare: {done:,} of {total:,}" if done < total else ""
        sys.stderr.write(f"\r{words:<60}" + ("" if words else "\r"))
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):
        return


def _make(lists: Sequence[_List]) -> None:
    """Make every task on your own tools and keep what is compared of each.  The built-in tasks are
    not made: their split and their seed name the record a task is about."""
    from poisson_tasks import knobs, runs

    mine = [each for each in lists if each.own is not None]
    total, done = sum(each.count for each in mine), 0
    try:
        for each in mine:
            for spec in each.specs:
                for start in range(0, len(each.seeds), MADE_AT_ONCE):
                    _progress(done, total)
                    seeds = each.seeds[start:start + MADE_AT_ONCE]
                    try:
                        bundles = runs.own_bundles(each.plan, spec, seeds)
                    except ValueError as refused:
                        raise Refusal(f"{each.path}: {refused}") from None
                    each.tasks += [_Task(knobs.arm_id(spec), seed, bundle)
                                   for seed, bundle in zip(seeds, bundles, strict=True)]
                    done += len(seeds)
    finally:
        if total:
            _progress(total, total)


def _clashes(lists: Sequence[_List]) -> Iterator[tuple[_List, dict[int, str]]]:
    """Each list that has to give way, with the seeds it cannot use and why each.  Train gives way
    to validation and test, and validation to test."""
    for mine in lists:
        drop: dict[int, str] = {}
        for other in lists:
            if ROLES.index(other.role) <= ROLES.index(mine.role):
                continue
            if (mine.drawn_from, mine.split) == (other.drawn_from, other.split):
                file = "" if mine.world == other.world else " of the same tool file"
                for seed in set(mine.seeds) & set(other.seeds):
                    drop.setdefault(seed, f"seed {seed} is also in {other.name}, on the same "
                                          f"split{file}")
            theirs: dict[bytes, _Task] = {}
            for task in other.tasks:
                theirs.setdefault(task.job, task)
            for task in mine.tasks:
                if (same := theirs.get(task.job)) is not None:
                    drop.setdefault(task.seed, f"{task.arm} seed {task.seed} is the same job as "
                                               f"{same.arm} seed {same.seed} in {other.name}")
        if drop:
            yield mine, drop


def _refuse_overlap(lists: Sequence[_List]) -> None:
    """One refusal that names every file that has to give way, each with the seeds to use."""
    found = list(_clashes(lists))
    if not found:
        return
    said = ["nothing was written, because 1 file shares seeds or jobs with a list held out from it."
            if len(found) == 1 else
            f"nothing was written, because {_format.count(len(found))} files share seeds or jobs "
            "with a list held out from them."]
    for mine, drop in found:
        text = (f"{mine.path}: {_format.count(len(drop))} of its "
                f"{_format.plural(len(mine.seeds), 'seed')} cannot be used, as {drop[min(drop)]}")
        if mine.tasks:
            jobs = len({task.job for task in mine.tasks})
            text += (f"; its {_format.plural(mine.count, 'task')} are "
                     f"{_format.plural(jobs, 'different job')}")
        left = [seed for seed in mine.seeds if seed not in drop]
        if left:
            text += f". Use --seeds {config.seeds_as_text(left)} for {mine.path}."
        elif mine.tasks:
            text += (". No seed is left: these tools make too few different jobs to hold any out, "
                     "so hold out a second tool file instead.")
        else:
            text += ". No seed is left, so give it other seeds."
        said.append(text)
    raise Refusal(" ".join(said))


def _compared(lists: Sequence[_List]) -> str:
    said = []
    if any(each.own is None for each in lists):
        said.append("built-in tasks by split and seed, which name the record a task is about")
    count = sum(each.count for each in lists if each.own is not None)
    if count:
        said.append(f"{_format.plural(count, 'task')} on your own tools by request and right calls")
    return "; ".join(said) + "; no task is in two of train, validation and test"


def _notes(lists: Sequence[_List]) -> list[dict[str, Any]]:
    """What each held-out list has in common with training that is no reason to refuse: the same
    request with other right calls, and the same change asked in other words."""
    trained = [task for each in lists if each.role == "train" for task in each.tasks]
    asked = {task.request for task in trained}
    changed = {task.change for task in trained} - {None}
    out = []
    for each in [*_in_order(lists, "validation"), *_in_order(lists, "test")]:
        for kind, same in (("request", sum(task.request in asked for task in each.tasks)),
                           ("change", sum(task.change in changed for task in each.tasks))):
            if same:
                out.append({"kind": kind, "list": each.name, "role": each.role,
                            "world": each.world, "tasks": same, "of": len(each.tasks)})
    return out


def _note_words(note: Mapping[str, Any]) -> str:
    one = note["tasks"] == 1
    if note["kind"] == "request":
        what = f"{'asks' if one else 'ask'} what a training task also asks, with other right calls"
    else:
        what = (f"{'makes' if one else 'make'} exactly the change a training task makes, asked in "
                "other words or with other reads")
    return (f"{_format.count(note['tasks'])} of {_format.plural(note['of'], 'task')} of "
            f"{note['list']} on {note['world']} {what}")


# ---------------------------------------------------------------------------
# writing it
# ---------------------------------------------------------------------------


def _held_out_words(each: _List, train: Sequence[_List], worlds: Mapping[str, Any]) -> str:
    """What about a test list training never sees."""
    if not train:
        return "no train list was given"
    trained = sorted({one.world for one in train})
    if each.world not in trained:
        mine = worlds[each.world]
        contract = mine.get("tool_spec_hash")
        same = [name for name in trained
                if contract and worlds[name].get("tool_spec_hash") == contract]
        if same:
            return f"the same tools as {same[0]}, which is trained on, under another name"
        both = sorted(set(mine["tools"]) & {tool for name in trained
                                            for tool in worlds[name]["tools"]})
        more = f"; {_format.words(both)} also in a trained world" if both else ""
        return f"a world never trained on{more}"
    there = [one for one in train if one.world == each.world]
    seen = {arm for one in there for arm in one.arms}
    dials = {dial for one in there for dial in one.dials.values()}
    new = [arm for arm in each.arms if arm not in seen]
    plain = [arm for arm in new if arm in each.plain]
    held = [arm for arm in new if arm not in each.plain]
    whole = list(dict.fromkeys(each.dials[arm] for arm in held if each.dials[arm] not in dials))
    levels = [arm for arm in held if each.dials[arm] in dials]
    parts = [f"{_format.words(some)} never trained on" for some in (whole, levels) if some]
    if plain:
        # its dial turns nothing up at this level, so the task is one another dial also makes
        parts.append(f"{_format.words(plain)} "
                     + ("is the dial's plain level" if len(plain) == 1
                        else "are their dials' plain levels") + ", so no new kind of work")
    if known := [arm for arm in each.arms if arm in seen]:
        numbers = {seed for one in there if set(one.arms) & set(known) for seed in one.seeds}
        parts.append(f"{_format.words(known)} trained on, " + (
            "with some of the same seed numbers on the other split" if numbers & set(each.seeds)
            else "at other seeds"))
    return "; ".join(parts)


def _data(**given: Any) -> dict[str, Any]:
    """The `--json` document's own keys: always these, `null` where one does not apply."""
    keys = ("file", "sha256", "expected", "install_differs", "rebuilt", "notes", "log")
    return {key: given.get(key) for key in keys}


def _write(ctx: Context, lists: Sequence[_List]) -> Result:
    args = ctx.args
    path = Path(args.out or "holdout.json")
    if path.is_dir() or not path.parent.is_dir():
        raise Refusal(f"--out names {path}, which is a folder" if path.is_dir() else
                      f"there is no folder {path.parent} for --out {path}")
    _refuse_lists(lists)
    held = document(lists)
    refuse_overwrite([path], args.force, ctx, "holdout")
    _make(lists)
    _refuse_overlap(lists)
    data = dump(held)
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    rows: list[Any] = [Row("sha256", digest)]
    for role in ROLES:
        for each in _in_order(lists, role):
            words = (f"{each.name} on {each.world}: {_format.plural(len(each.arms), 'arm')}, "
                     f"{_format.plural(len(each.seeds), 'task')} each")
            if role == "test":
                words += " · " + _held_out_words(each, _in_order(lists, "train"), held["worlds"])
            rows.append(Row(role, words))
    rows.append(Row("compared", _compared(lists)))
    notes = _notes(lists)
    rows += [Row("note", _note_words(note)) for note in notes]
    counts = [(role, len(_in_order(lists, role))) for role in ROLES]
    return Result(
        schema=SCHEMA, verdict="ok",
        sentence=f"wrote {shown(path)}: " + ", ".join(
            _format.plural(number, f"{role} list") for role, number in counts if number),
        rows=rows, data=_data(file=str(path), sha256=digest, notes=notes),
        next=[ctx.command("holdout", "--check", shown(path), "--hash", digest,
                          *(word for each in lists for word in (f"--{each.role}", each.typed)),
                          settings=False)])


# ---------------------------------------------------------------------------
# reading it again
# ---------------------------------------------------------------------------


class _Object(dict[str, Any]):
    """A JSON object that remembers the first key it was given twice."""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__(pairs)
        self.twice: str | None = None
        if len(self) != len(pairs):
            names = [name for name, _ in pairs]
            self.twice = next(name for name in names if names.count(name) > 1)


def _parsed(data: bytes) -> Any:
    """The JSON value of `data`, its objects as `_Object`s, or `None` for what is not JSON in
    UTF-8."""
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_Object)
    except (ValueError, RecursionError):
        return None


def _doubled(value: Any) -> bool:
    """Whether an object anywhere in `value` was given a key twice."""
    if isinstance(value, dict):
        return getattr(value, "twice", None) is not None or any(map(_doubled, value.values()))
    return isinstance(value, list) and any(map(_doubled, value))


def _is_texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _shaped(held: Mapping[str, Any]) -> bool:
    """Whether what the file holds under the keys a check reads is of the kind it should be.  A key
    that is not there is not this function's to say."""
    worlds, lists = held.get("worlds", {}), [held.get(role, []) for role in ROLES]
    if not isinstance(worlds, dict) or not all(isinstance(one, list) for one in lists):
        return False
    entries = [each for one in lists for each in one]
    if not all(isinstance(one, dict) for one in [*worlds.values(), *entries]):
        return False
    return (all(_is_texts(world.get("tools", [])) for world in worlds.values())
            and all(isinstance(each.get(key, ""), str) for each in entries
                    for key in ("name", "world", "split", "strictness", "seed_list_hash"))
            and all(_is_texts(each.get("arms", [])) for each in entries)
            and all(isinstance(each.get("seeds", []), list)
                    and all(type(seed) is int for seed in each.get("seeds", []))
                    for each in entries))


def _held(data: bytes, path: Path) -> dict[str, Any]:
    """The file as this Tasks reads it, or a refusal that names what is not there.  A key it does
    not know is left alone: a later Tasks may add keys to this format, and a change of what one
    means takes a new number."""
    held = _parsed(data)
    if (not isinstance(held, dict) or held.get("schema") != FILE_SCHEMA or _doubled(held)
            or not _shaped(held)):
        raise Refusal(f"{path} is not a held-out file this Poisson Tasks reads ({FILE_SCHEMA})")

    def need(there: Mapping[str, Any], keys: Sequence[str], where: str) -> None:
        missing = [key for key in keys if key not in there]
        if missing:
            raise Refusal(f"{path} is a held-out file with no {missing[0]!r}{where}, so it cannot "
                          "be checked")

    need(held, TOP_KEYS, "")
    for name, world in held["worlds"].items():
        need(world, WORLD_KEYS if name == BUILT_IN else OWN_WORLD_KEYS,
             f" in its world {_named(name)}")
    for role in ROLES:
        for each in held[role]:
            need(each, LIST_KEYS, f" in a {role} list")
            need(held["worlds"], [each["world"]], " in its worlds")
    return held


def _known(held: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The file without the keys this Tasks does not know, and those keys."""
    extra: list[str] = []

    def keep(there: Mapping[str, Any], keys: Sequence[str], where: str) -> dict[str, Any]:
        extra.extend(_named(where + key) for key in there if key not in keys)
        return {key: item for key, item in there.items() if key in keys}

    out = keep(held, TOP_KEYS, "")
    if isinstance(held["tokenizer"], dict):
        out["tokenizer"] = keep(held["tokenizer"], TOKENIZER_KEYS, "tokenizer.")
    out["worlds"] = {name: keep(world, WORLD_KEYS if name == BUILT_IN else OWN_WORLD_KEYS,
                                "worlds.") for name, world in held["worlds"].items()}
    for role in ROLES:
        out[role] = [keep(each, LIST_KEYS, f"{role}.") for each in held[role]]
    return out, list(dict.fromkeys(extra))


def _not_written(held: Mapping[str, Any]) -> str | None:
    """What says that no `holdout` wrote these lists, or `None`.  It is asked when the settings
    files are not given: with them the file is made again, and anything else in it is found."""
    taken: dict[tuple[str, str, int], tuple[str, str]] = {}
    for role in ROLES:
        for each in held[role]:
            split, seeds = each["split"], each["seeds"]
            of_role = f"the {role} list {_named(each['name'])}"
            it = f"{of_role} on {_named(each['world'])}"
            drawn_from = str(held["worlds"][each["world"]].get("tool_file_sha256", BUILT_IN))
            if split not in {"train": ("train",), "test": ("eval",)}.get(role, SPLITS):
                return f"{it} is on split {_named(split)}"
            if seed_list_hash(seeds) != each["seed_list_hash"]:
                return f"{it} has a seed_list_hash that is not its seeds'"
            if len(set(seeds)) != len(seeds):
                return f"{it} has a seed twice"
            for seed in seeds:
                if not 0 <= seed <= MOST_SEED:
                    return f"{it} has seed {seed}, which no task has"
                first = taken.setdefault((drawn_from, split, seed), (role, of_role))
                if first[0] != role:
                    return f"seed {seed} is in {first[1]} and in {it}, on the same split"
    return None


def _first_difference(old: Mapping[str, Any], new: Mapping[str, Any]) -> str:
    """The first key that is not the same, in the file's order, and where it is."""
    for key in TOP_KEYS:
        if old[key] == new[key]:
            continue
        if key == "worlds":
            mine, theirs, what = old[key], new[key], "the world {}"
        elif key in ROLES:
            mine, theirs = ({f"{each['name']} on {each['world']}": each for each in one[key]}
                            for one in (old, new))
            what = f"the {key} list {{}}"
        else:
            return f"{key} differs"
        for name in dict.fromkeys([*mine, *theirs]):
            where = what.format(_named(name))
            if name not in mine or name not in theirs:
                return f"{where} is in only one of the two"
            for part in dict.fromkeys([*mine[name], *theirs[name]]):
                if mine[name].get(part) != theirs[name].get(part):
                    return f"{part} of {where} differs"
    return "the order of its lists differs"


def _rebuild(lists: Sequence[_List], held: Mapping[str, Any], data: bytes) -> tuple[bool, str]:
    """Whether the settings files still make the file, and the words that follow "from 3 settings
    files" in the row that says so."""
    try:
        _refuse_lists(lists)
        made = document(lists)
    except Refusal as refused:
        return False, f": {refused.message}"
    if dump(made) == data:
        return True, ", byte for byte the same"
    known, extra = _known(held)
    but = []
    if known["poisson_tasks_version"] != made["poisson_tasks_version"]:
        but.append(f"the version (the file says {known['poisson_tasks_version']}, this is "
                   f"{made['poisson_tasks_version']})")
        known["poisson_tasks_version"] = made["poisson_tasks_version"]
    if extra:
        but.append(f"what this version does not know ({_format.words(extra)})")
    if known == made:  # the order of an object's keys says nothing, and a list's order does
        return True, f", the same but for {_format.words(but or ['how it is laid out'])}"
    return False, f", not the same: {_first_difference(known, made)}"


# ---------------------------------------------------------------------------
# a training log
# ---------------------------------------------------------------------------


def _takes(key: str, value: Any) -> bool:
    """Whether a log line's `key` may hold `value`: `true` is not a seed, and neither is `1.0`."""
    if type(value) is not LOG_KEYS[key][0]:
        return False
    if isinstance(value, int):
        return 0 <= value <= MOST_SEED
    return value in SPLITS if key == "split" else value != ""


def _unreadable(path: Path, missing: str) -> str:
    """Why a file could not be read: `missing` when it is not there."""
    return f"{path} cannot be read" if path.exists() else missing


def read_log(path: Path) -> list[dict[str, Any]]:
    """Every line of the log, or a refusal that names the first line that cannot be read."""
    try:
        data = path.read_bytes()
    except OSError:
        raise Refusal(_unreadable(path, f"there is no log at {path}")) from None
    if not data:
        raise Refusal(f"{path} is empty, so there is nothing to check; before training, check the "
                      "file without --log")
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()  # what follows the line end of the last line
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(lines, 1):
        at = f"{path} line {number}"
        row = _parsed(line)
        if isinstance(row, _Object) and row.twice is not None:
            raise Refusal(f"{at} gives {row.twice!r} twice, so what it ran is not known")
        if not isinstance(row, dict):
            what = "not a JSON object" if line.strip() else "blank"
            raise Refusal(f"{at} is {what}, so what it ran is not known")
        for key, (_, words) in LOG_KEYS.items():
            if key not in row:
                renamed = key == "arm" and "arm_id" in row
                raise Refusal(f"{at} has no {key!r}; each line needs world, arm, split, seed and "
                              "trained" + ("; generate calls it arm_id, and here it is arm"
                                           if renamed else ""))
            if not _takes(key, row[key]):
                raise Refusal(f"{at} has {json.dumps(row[key])[:40]} for {key!r}; it takes {words}")
        if TASK_ID in row and not (isinstance(row[TASK_ID], str)
                                   and re.fullmatch(r"[0-9a-f]{64}", row[TASK_ID])):
            raise Refusal(f"{at} has {json.dumps(row[TASK_ID])[:40]} for {TASK_ID!r}; it takes the "
                          "task's whole id as generate writes it, 64 characters of 0-9 and a-f")
        rows.append({key: row[key] for key in (*LOG_KEYS, TASK_ID) if key in row})
    return rows


def _made_ids(log: Sequence[Mapping[str, Any]], lists: Sequence[_List]) -> dict[Any, set[str]]:
    """The ids of the task that each line with a `task_id` names, by its world, split, arm and seed,
    for the names the settings files can make.  Your own tools' tasks are made already.

    A name is one task, but where two files have the arm at two strictnesses, which the name does
    not say.  A seed is then read with the files that list it, and with any of them where none
    does."""
    from poisson_tasks import knobs, runs, tasks

    made: dict[Any, set[str]] = {}
    for each in lists:
        for task in each.tasks:
            made.setdefault((each.world, each.split, task.arm, task.seed), set()).add(task.task_id)
    by_arm: dict[Any, list[tuple[_List, Any]]] = {}
    for each in lists:
        for spec in each.specs:
            by_arm.setdefault((each.world, each.split, knobs.arm_id(spec)), []).append((each, spec))
    wanted = list(dict.fromkeys(
        (row["world"], row["split"], row["arm"], row["seed"]) for row in log if TASK_ID in row))
    wanted = [name for name in wanted if name not in made and name[:3] in by_arm]
    try:
        for done, name in enumerate(wanted):
            _progress(done, len(wanted))
            there = by_arm[name[:3]]
            for each, spec in [one for one in there if name[3] in one[0].seeds] or there:
                try:
                    bundle = (tasks.generate(spec, name[3]) if each.own is None
                              else runs.own_bundles(each.plan, spec, [name[3]])[0])
                except ValueError:  # no task of that name, so no id is its
                    continue
                made.setdefault(name, set()).add(str(bundle.task_id))
    finally:
        if wanted:
            _progress(len(wanted), len(wanted))
    return made


def _read_ids(log: Sequence[Mapping[str, Any]], lists: Sequence[_List],
              ) -> tuple[dict[str, Any], list[Any]]:
    """Whether the task each line names is the one that ran, by the ids the lines give: the counts,
    and the rows that say them."""
    given = [(number, row) for number, row in enumerate(log, 1) if TASK_ID in row]
    made = _made_ids(log, lists)
    names = {task_id: name for name, ids in made.items() for task_id in ids}
    other: list[dict[str, Any]] = []
    unmade = 0
    for number, row in given:
        right = made.get((row["world"], row["split"], row["arm"], row["seed"]))
        if right is None:
            unmade += 1
        elif row[TASK_ID] not in right:
            ran = names.get(row[TASK_ID])
            is_ = "" if ran is None else (f", which is {_named(ran[2])} seed {ran[3]} on split "
                                          f"{ran[1]} of {_named(ran[0])}")
            other.append({"line": number, "reason": (
                f"it names {_named(row['arm'])} seed {row['seed']} on split {row['split']} of "
                f"{_named(row['world'])}, and its task_id is another task's{is_}")})
    counts = {"given": len(given), "other_task": len(other), "not_made": unmade, "reasons": other}
    words = f"{_format.count(len(given))} of {_format.plural(len(log), 'line')} "
    words += "gives one" if len(given) == 1 else "give one"
    if len(given) < len(log):
        words += "; of the others only the name was read"
    if unmade:
        words += f"; {_format.count(unmade)} on tasks no settings file given can make"
    rows: list[Any] = [Row("task ids", words)]
    rows += [Row("another", f"line {each['line']}: {each['reason']}")
             for each in other[:REASONS_SHOWN]]
    if len(other) > REASONS_SHOWN:
        left = _format.plural(len(other) - REASONS_SHOWN, "more line")
        rows.append(Row("another", f"{left} in --json"))
    return counts, rows


class _Allowed:
    """The file's lists, looked up once for every line of a log."""

    def __init__(self, held: Mapping[str, Any]) -> None:
        self.worlds = set(held["worlds"])
        self.trained: dict[tuple[str, str, str], set[int]] = {}
        """The seeds each world, split and arm is trained on at: all that training may use."""
        self.arms: dict[str, set[str]] = {}
        self.trained_arms: dict[str, set[str]] = {}
        self.roles: dict[str, set[str]] = {}
        self.seeds: dict[tuple[str, str, str], dict[str, set[int]]] = {}
        for role in ROLES:
            for each in held[role]:
                world, split, seeds = each["world"], each["split"], set(each["seeds"])
                self.arms.setdefault(world, set()).update(each["arms"])
                self.roles.setdefault(world, set()).add(role)
                self.seeds.setdefault((role, world, split), {}).setdefault(
                    each["name"], set()).update(seeds)
                if role == "train":
                    self.trained_arms.setdefault(world, set()).update(each["arms"])
                    for arm in each["arms"]:
                        self.trained.setdefault((world, split, arm), set()).update(seeds)

    def looked(self, row: Mapping[str, Any]) -> bool:
        """Whether an episode is at a test list's seed, on any arm: the levels of a dial ask the
        same thing at one seed."""
        there = self.seeds.get(("test", row["world"], row["split"]), {})
        return any(row["seed"] in seeds for seeds in there.values())

    def unknown(self, row: Mapping[str, Any]) -> str | None:
        """What an episode names that the file does not have, or `None`."""
        if row["world"] not in self.worlds:
            return f"world {_named(row['world'])} is not in the file"
        if row["arm"] not in self.arms.get(row["world"], ()):
            return f"arm {_named(row['arm'])} is in no list of {_named(row['world'])}"
        return None

    def why(self, row: Mapping[str, Any]) -> tuple[str, str] | None:
        """Why a trained episode is not one the train lists allow, or `None`: the kind of reason,
        which counts together, and the words of this one."""
        world, arm, split, seed = row["world"], row["arm"], row["split"], row["seed"]
        if seed in self.trained.get((world, split, arm), ()):
            return None
        at, typed = _named(world), _named(arm)
        trained = self.trained_arms.get(world, set())
        dial = arm.partition(":")[0]
        if world not in self.worlds:
            words = f"world {at} is not in the file"
        elif "train" not in self.roles.get(world, ()):
            held = [role for role in ("test", "validation") if role in self.roles.get(world, ())]
            words = (f"world {at} is held out for {_format.words(held)}" if held
                     else f"world {at} is in no list")
        elif split != "train":
            words = f"split {split} is held out in {at}"
        elif dial not in {one.partition(":")[0] for one in trained}:
            words = f"dial {_named(dial)} is not trained on in {at}"
        elif arm not in trained:
            words = f"arm {typed} is not trained on in {at}"
        else:
            for name, seeds in self.seeds.get(("validation", world, split), {}).items():
                if seed in seeds:
                    return (f"validation {world} {name}",
                            f"seed {seed} is in the validation list {_named(name)}")
            return (f"no train list {world} {arm}", f"seed {seed} is in no train list for {typed}")
        return words, words


def _read_against(log: Sequence[Mapping[str, Any]],
                  held: Mapping[str, Any]) -> tuple[dict[str, Any], list[Any]]:
    """The log's counts and reasons, and the rows that say them."""
    allowed = _Allowed(held)
    reasons: dict[str, dict[str, Any]] = {}
    unknown: list[tuple[int, str]] = []
    trained = looked = 0
    for number, row in enumerate(log, 1):
        if row["trained"]:
            trained += 1
            if (why := allowed.why(row)) is not None:
                kind, words = why
                first = reasons.setdefault(kind, {"line": number, "count": 0, "reason": words})
                first["count"] += 1
            continue
        looked += allowed.looked(row)
        if (missing := allowed.unknown(row)) is not None:
            unknown.append((number, missing))
    found = list(reasons.values())
    counts = {"episodes": len(log), "trained": trained,
              "outside": sum(each["count"] for each in found),
              "at_test_seeds_not_trained": looked, "not_trained_unknown": len(unknown),
              "reasons": found}
    rows: list[Any] = [
        Row("log", f"{_format.plural(len(log), 'episode')}, {_format.count(trained)} trained on, "
                   f"{_format.count(looked)} at a test list's seeds and not trained on")]
    if unknown:
        line, words = unknown[0]
        rows.append(Row("not known", f"{_format.plural(len(unknown), 'episode')} not trained on "
                                     f"{'names' if len(unknown) == 1 else 'name'} what the file "
                                     f"does not have; line {line}: {words}"))
    for each in found[:REASONS_SHOWN]:
        more = f", and {_format.count(each['count'] - 1)} more like it" if each["count"] > 1 else ""
        rows.append(Row("outside", f"line {each['line']}: {each['reason']}{more}"))
    if len(found) > REASONS_SHOWN:
        left = _format.plural(len(found) - REASONS_SHOWN, "more reason")
        rows.append(Row("outside", f"{left} in --json"))
    return counts, rows


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------


def _check_lists(lists: Sequence[_List], held: Mapping[str, Any], data: bytes,
                 other_install: bool,
                 ) -> tuple[bool, list[dict[str, Any]] | None, list[Any], str | None]:
    """The settings files against the file: whether they still make it, the notes, the rows, and
    what fails the check (`None` for nothing).  Whatever is found here is a check that failed, never
    a refusal.  On an install that makes other tasks none is made: they would not be the file's."""
    rebuilt, words = _rebuild(lists, held, data)
    if rebuilt and not other_install:
        try:
            _make(lists)
        except Refusal as refused:
            rebuilt, words = False, f": {refused.message}"
    rows: list[Any] = [
        Row("rebuilt", f"from {_format.plural(len(lists), 'settings file')}{words}")]
    if not rebuilt:
        return False, None, rows, "the settings files given no longer make it"
    if other_install:
        return True, None, rows, None
    clash = next(_clashes(lists), None)
    failed = None
    if clash is not None:
        mine, drop = clash
        failed = "a task is in two of train, validation and test"
        rows.append(Row("compared", f"{mine.path}: {drop[min(drop)]}"))
    else:
        rows.append(Row("compared", _compared(lists)))
    notes = _notes(lists)
    rows += [Row("note", _note_words(note)) for note in notes]
    return True, notes, rows, failed


def _check(ctx: Context, lists: Sequence[_List]) -> Result:
    from poisson_tasks import provenance

    args = ctx.args
    path = Path(args.check)
    try:
        data = path.read_bytes()
    except OSError:
        raise Refusal(_unreadable(path, f"there is no file at {path}")) from None
    digest, given = hashlib.sha256(data).hexdigest(), args.hash.lower()
    if digest != given:  # before the file is read as anything
        return Result(schema=SCHEMA, verdict="changed", tone="bad", exit=4,
                      sentence=f"{shown(path)} is not the file with that hash",
                      rows=[Row("this file", digest), Row("given", given)],
                      data=_data(file=str(path), sha256=digest, expected=given))
    held = _held(data, path)
    log = None if args.log is None else read_log(Path(args.log))
    if log is not None and not any(row["trained"] for row in log):
        raise Refusal(f"{args.log} says no episode was trained on, so there is nothing to check; "
                      "before training, check the file without --log")
    with_ids = log is not None and any(TASK_ID in row for row in log)
    if with_ids and not lists:
        raise Refusal(f"{args.log} gives the task_id of what ran, and only the settings files can "
                      "say which task each line names; give them too, with --train, --validation "
                      "and --test")
    rows: list[Any] = [Row("sha256", digest)]
    bad: list[str] = []
    now = provenance.install_hashes()
    known, _ = _known(held)
    differs = [key for key in INSTALL_KEYS if known[key] != now[key]]
    if differs:
        bad.append("this install makes other tasks than the file names")
        verb = "differs" if len(differs) == 1 else "differ"
        rows.append(Row("install", f"{_format.words(differs)} {verb} from the file's; "
                                   f"poisson-tasks {held['poisson_tasks_version']} made it"))
    rebuilt, notes = None, None
    if lists:
        rebuilt, notes, more, failed = _check_lists(lists, held, data, bool(differs))
        rows += more
        bad += [failed] if failed is not None else []
    else:
        rows.append(Row("tasks", "not compared again; give the settings files too, with --train, "
                                 "--validation and --test, to make them and compare"))
        if (wrong := _not_written(held)) is not None:
            bad.append("its lists are not ones holdout writes")
            rows.append(Row("lists", wrong))
    counts = None
    good = f"{shown(path)} is the file with that hash"
    if log is not None:
        counts, more = _read_against(log, held)
        rows += more
        outside, trained = counts["outside"], _format.plural(counts["trained"], "trained episode")
        good += f", and every one of {trained} in {args.log} is in its train lists"
        if outside:
            bad.append(f"{_format.count(outside)} of {trained} {'is' if outside == 1 else 'are'} "
                       "outside the train lists")
        if not with_ids:
            rows.append(Row("task ids", "none in the log, so what each line names was read, and "
                                        "not which task ran"))
        elif rebuilt and not differs:
            counts["task_ids"], more = _read_ids(log, lists)
            rows += more
            if other := counts["task_ids"]["other_task"]:
                bad.append(f"{_format.plural(other, 'line')} of {args.log} "
                           f"{'names' if other == 1 else 'name'} one task and "
                           f"{'gives' if other == 1 else 'give'} another's task_id")
        else:
            rows.append(Row("task ids", "not compared, since these settings files and this install "
                                        "do not make the file's tasks"))
    result = _data(file=str(path), sha256=digest, expected=given, install_differs=differs,
                   rebuilt=rebuilt, notes=notes, log=counts)
    if bad:
        return Result(schema=SCHEMA, verdict="failed", tone="bad", exit=4,
                      sentence="; ".join(bad), rows=rows, data=result)
    return Result(schema=SCHEMA, verdict="ok", sentence=good, rows=rows, data=result)


def holdout(ctx: Context) -> Result:
    args = ctx.args
    if args.check is None:
        for flag, value in (("--hash", args.hash), ("--log", args.log)):
            if value is not None:
                raise Usage(f"{flag} goes with --check FILE")
        if not args.test:
            raise Usage("name at least one --test settings file, the tasks to hold out; or check a "
                        "file with --check FILE --hash HEX")
    else:
        for flag, value in (("--out", args.out), ("--force", args.force or None)):
            if value is not None:
                raise Usage(f"{flag} is for writing the file; --check writes nothing")
        if args.hash is None:
            raise Usage("--check needs --hash, the sha256 you wrote down when the file was made")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", args.hash):
            raise Usage("--hash takes the whole sha256, 64 characters of 0-9 and a-f")
    need_tokenizer(ctx, SCHEMA)
    lists = [_List(role, typed) for role in ROLES for typed in getattr(args, role) or ()]
    return _write(ctx, lists) if args.check is None else _check(ctx, lists)
