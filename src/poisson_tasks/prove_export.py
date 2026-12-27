"""Two finished `poisson-tasks test` folders as two runs in a Poisson Prove store, which is what
`poisson-tasks export --to prove BEFORE AFTER` writes.

**Words.**  A job is one task: one setting (an arm, as `landed:l1`) and one seed.  An attempt is one
try at it.  A request is what a job asks for; jobs of several settings can ask for the same thing.
An attempt is not judged when its check broke, so nobody knows whether the agent did well.

**A pair.**  Prove compares two runs job by job and cannot see that some are missing, so the two
folders are compared here first (`read_pair`).  Two jobs are the same when their task ids are.
Another tool file, another name for the tools, another generator, another split, or a job that only
one run holds is refused.

**Which attempts count.**  `test` numbers an attempt before it runs, so the first ones are a fair
pick.  An attempt counts only when every earlier one of its job is there, since a run that was
stopped can hold a job's third attempt and not its second; and both runs are read to the number of
attempts that every job they share has in both.

**An outcome.**  A job passes when every attempt used passed.  One that ran out of time, or ended
with an error or without a reply, failed.  A job with an attempt nobody judged is compared in
neither run, whatever its other attempts did.

The folders are only read.  Prove is imported inside the functions that write, so importing this
module needs no Prove.
"""

from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import os
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, TypeVar

from poisson_tasks.agent_report import SCHEMA

__all__ = ["Pair", "Refused", "read_pair"]

FEW_JOBS = 30
"""Below this many jobs in its smallest setting, an answer says how little a comparison of one
setting can see."""
FIGURES = ("met_fault", "gave_up_after_fault", "retried_after_landed", "duplicate_write",
           "acted_on_bad_data", "read_again", "unasked_write", "cut_off")
"""What an attempt's `did` says the agent did, each true, false or `None` where it does not
apply."""
STOPPED = {"interrupted": "interrupted",
           "broken_agent": "the agent's command did not run as given",
           "failure": "an unexpected failure"}
"""Why a run stopped early, by the report's `stopped`, in words."""

_T = TypeVar("_T")


class Refused(ValueError):
    """The two folders, or the store, cannot give a comparison: `said` is why, in one sentence,
    and `next` the commands that would mend it."""

    def __init__(self, said: str, *following: str) -> None:
        super().__init__(said)
        self.said = said
        self.next = list(following)


def _many(number: int, one: str) -> str:
    """`1 job`, `1,201 jobs`."""
    return f"{number:,} {one if number == 1 else one + 's'}"


def _and(items: Iterable[str]) -> str:
    """`a, b and c`."""
    *most, last = items
    return f"{', '.join(most)} and {last}" if most else last


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# reading a finished folder
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Attempt:
    """One attempt.  `outcome` is `passed`, `failed`, or `None` when nobody judged it; `late` is one
    that ran out of time, `silent` one that ended with an error or without a reply."""

    label: str
    outcome: str | None
    late: bool
    silent: bool
    calls: int
    seconds: float
    transcript: str
    did: Mapping[str, Any]


@dataclasses.dataclass(frozen=True)
class Job:
    """One job of a run and the attempts held at it: the first, and each one that every earlier
    one stands before."""

    setting: str
    seed: int
    attempts: list[Attempt]


@dataclasses.dataclass(frozen=True)
class Folder:
    """What a finished folder's `report.json` says.  `given` is the folder as it was typed, `name`
    the last part of its absolute path, `digest` the sha256 of the report, and `jobs` every job with
    its first attempt, by task id."""

    given: str
    name: str
    digest: str
    set_name: str
    file_digest: str
    hashes: Mapping[str, str]
    version: str
    split: str
    stopped: str | None
    seconds: float
    agent: str
    jobs: Mapping[str, Job]


def _attempt(held: Mapping[str, Any]) -> Attempt:
    label, replied = _is(str, held["label"]), _is(bool, held["replied"])
    late = label == "wall_timeout"
    unscored = label == "verifier_error"
    silent = unscored and not replied
    outcome = "passed" if label == "passed" else None if unscored and not silent else "failed"
    did = held.get("did")
    return Attempt(label=label, outcome=outcome, late=late, silent=silent,
                   calls=_is(int, held["calls"]), seconds=_number(held["seconds"]),
                   transcript=_is(str, held["transcript"]),
                   did={} if did is None else _is(dict, did))


def _is(kind: type[_T], value: Any) -> _T:
    """`value`, which has to be a `kind`."""
    if not isinstance(value, kind):
        raise TypeError(f"{value!r} is not {kind.__name__}")
    return value


def _number(value: Any) -> float:
    """`value`, a number, as the report has it: 300 stays 300."""
    return _is(int, value) if isinstance(value, int) else _is(float, value)


def _no_such_number(text: str) -> float:
    raise ValueError(f"{text} is not a number of JSON's")


def read_folder(given: str) -> Folder:
    """The finished folder `given`; `Refused` for one that is not there, is not whole, is of
    another schema or holds no job's first attempt."""
    path = os.path.join(given, "report.json")
    if not os.path.isfile(path):
        raise Refused(f"{given} holds no report.json; give the folder a finished poisson-tasks "
                      "test wrote")
    raw = Path(path).read_bytes()
    broken = Refused(f"{path} is not a whole report; run that version of your agent again")
    try:
        report = json.loads(raw, parse_constant=_no_such_number)
    except ValueError:
        raise broken from None
    if not isinstance(report, dict):
        raise broken
    if report.get("schema") != SCHEMA:
        raise Refused(f"{path} is not a report this version of Tasks reads "
                      f"({report.get('schema', 'it names no schema')})")
    try:
        jobs: dict[str, Job] = {}
        for held in sorted(report["episodes"], key=lambda episode: _is(int, episode["attempt"])):
            job = jobs.setdefault(_is(str, held["task_id"]), Job(
                setting=_is(str, held["arm"]), seed=_is(int, held["seed"]), attempts=[]))
            attempt = _attempt(held)
            if held["attempt"] == len(job.attempts) + 1:
                job.attempts.append(attempt)
        stopped = report["stopped"]
        folder = Folder(
            given=given, name=os.path.basename(os.path.abspath(given)), digest=_sha256(raw),
            set_name=_is(str, report["set"]["name"]),
            file_digest=_is(str, report["set"]["file_digest"]),
            hashes={key: _is(str, report["generator_hashes"][key])
                    for key in ("own_tools", "built_in")},
            version=_is(str, report["package_version"]),
            split=_is(str, report.get("split", "eval")),
            stopped=None if stopped is None else _is(str, stopped),
            seconds=_number(report["timeout_seconds"]), agent=_is(str, report["agent"]),
            jobs={task_id: job for task_id, job in jobs.items() if job.attempts})
    except (KeyError, TypeError, AttributeError):
        raise broken from None
    if not folder.jobs:
        raise Refused(f"{given} holds no job whose first attempt finished, so there is nothing to "
                      "compare")
    return folder


def tasks_file(setting: str) -> str:
    """Where a finished folder keeps the tasks of `setting`, as `test` names it."""
    return f"tasks/{re.sub('[/:@]', '-', setting)}.jsonl"


@dataclasses.dataclass(frozen=True)
class Tasks:
    """What the jobs of one run ask for, by task id, and the sha256 of each file read for it."""

    requests: Mapping[str, str]
    files: Mapping[str, str]


def read_tasks(folder: Folder, jobs: Collection[str]) -> Tasks:
    """What `jobs` ask for, from the `tasks/` file of each setting they are in and from no other.
    A line needs its task id and its request and nothing more."""
    wanted: dict[str, set[str]] = {}
    for task_id in jobs:
        wanted.setdefault(folder.jobs[task_id].setting, set()).add(task_id)
    requests: dict[str, str] = {}
    files: dict[str, str] = {}
    for setting in sorted(wanted):
        name = tasks_file(setting)
        path = os.path.join(folder.given, name)
        if not os.path.isfile(path):
            continue
        raw = Path(path).read_bytes()
        files[name] = _sha256(raw)
        for line in raw.splitlines():
            try:
                task = json.loads(line)
                task_id, request = _is(str, task["task_id"]), _is(str, task["request"])
            except (ValueError, KeyError, TypeError):
                continue
            if task_id in wanted[setting]:
                requests[task_id] = request
    if len(requests) < len(jobs):
        raise Refused(f"{folder.given} holds the tasks of only {len(requests):,} of the "
                      f"{_many(len(jobs), 'job')} to compare; give the whole folder poisson-tasks "
                      "test wrote")
    return Tasks(requests=requests, files=files)


# ---------------------------------------------------------------------------
# what makes two folders a pair
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Pair:
    """Two folders that can be compared.  `jobs` are the ids both hold of the settings asked for,
    sorted; `attempts` how many attempts at each are used; `lost` the jobs with an attempt nobody
    judged and which of the two runs each was lost in; `tasks` what each run's jobs ask for;
    `shared_only` whether a job of one run only was left out; and `notes` what a reader has to
    know of the comparison."""

    folders: tuple[Folder, Folder]
    tasks: tuple[Tasks, Tasks]
    jobs: Sequence[str]
    attempts: int
    lost: Mapping[str, tuple[bool, bool]]
    shared_only: bool
    notes: Sequence[str]

    def setting(self, task_id: str) -> str:
        return self.folders[0].jobs[task_id].setting

    def used(self, side: int, task_id: str) -> list[Attempt]:
        """The attempts at a job that are used of one of the two runs."""
        return self.folders[side].jobs[task_id].attempts[:self.attempts]

    @property
    def compared(self) -> list[str]:
        """The jobs that are left to compare."""
        return [task_id for task_id in self.jobs if task_id not in self.lost]

    @property
    def sizes(self) -> Mapping[str, int]:
        """How many jobs each setting has left to compare, by setting, sorted; one with none is
        not there."""
        return dict(sorted(collections.Counter(map(self.setting, self.compared)).items()))


def _same_work(a: Folder, b: Folder) -> None:
    """Refuse two folders whose jobs cannot be the same, whichever of them are looked at."""
    again = "run the earlier version of your agent again"
    if a.digest == b.digest:
        raise Refused("both folders hold the same run, so there is nothing to compare")
    if a.file_digest != b.file_digest:
        raise Refused("the two runs used different tool files, so they are not the same jobs; "
                      f"{again} on the tool file you use now")
    if a.set_name != b.set_name:
        raise Refused(f"the two runs name their set of tools differently ({a.set_name} and "
                      f"{b.set_name}), so they are not the same jobs; {again} with the settings "
                      "file you use now")
    # A `test` folder holds no built-in task, so the built-in tasks' generator is not compared.
    if a.hashes["own_tools"] != b.hashes["own_tools"]:
        versions = f" ({a.version} and {b.version})" if a.version != b.version else ""
        raise Refused("the two runs were made by versions of Tasks that make different "
                      f"jobs{versions}; {again} on the version of Tasks you use now")
    if a.split != b.split:
        raise Refused(f"the first run is on the {a.split} split and the second on the {b.split} "
                      "split, which share no job")


def _stopped_early(folders: tuple[Folder, Folder]) -> str:
    """`the second run stopped early (interrupted)`, for each run that did; empty for none."""
    said = [f"the {which} run stopped early ({STOPPED.get(folder.stopped, folder.stopped)})"
            for which, folder in zip(("first", "second"), folders, strict=True)
            if folder.stopped is not None]
    return _and(said) if said else ""


def read_pair(before: str, after: str, *, settings: Sequence[str] = (), shared: bool = False,
              again: str = "") -> Pair:
    """The two finished folders as a pair to compare; `Refused` when they are none.  `settings` are
    the only ones looked at, when any are given, so another one can neither refuse a pair nor
    change a count.  With `shared`, a job that only one run holds is left out and not refused;
    `again` is the command that asks for that.  Of several things wrong, the first in the order
    here is said."""
    folders = a, b = read_folder(before), read_folder(after)
    held = sorted({job.setting for folder in folders for job in folder.jobs.values()})
    unknown = [setting for setting in dict.fromkeys(settings) if setting not in held]
    if unknown:
        raise Refused(f"no run holds the setting{'s' if len(unknown) > 1 else ''} {_and(unknown)}; "
                      f"they hold {_and(held)}")
    _same_work(a, b)

    first, second = ({task_id for task_id, job in folder.jobs.items()
                      if not settings or job.setting in settings} for folder in folders)
    both = first & second
    missing = collections.Counter(
        folder.jobs[task_id].setting for folder, mine in ((a, first), (b, second))
        for task_id in mine - both)
    only = len(first - both)
    counts = (f"{only:,} {'is' if only == 1 else 'are'} only in the first and "
              f"{len(second - both):,} only in the second (by setting: "
              + ", ".join(f"{setting} {number:,}" for setting, number in sorted(missing.items()))
              + ")")
    stopped = _stopped_early(folders)
    ending = f"; {stopped}" if stopped else ""
    if not both:
        raise Refused(f"the two runs have no job in common: {counts}{ending}")
    if missing and not shared:
        raise Refused(f"the two runs are not the same jobs: {counts}{ending}", again)

    # Over every job both runs hold, before those nobody could judge are left out: whether an
    # attempt could be judged does not change how many are looked at.
    numbers = [len(folder.jobs[task_id].attempts) for folder in folders for task_id in both]
    attempts = min(numbers)

    def used(task_id: str) -> Iterator[list[Attempt]]:
        for folder in folders:
            yield folder.jobs[task_id].attempts[:attempts]

    lost: dict[str, tuple[bool, bool]] = {}
    for task_id in both:
        in_first, in_second = (any(attempt.outcome is None for attempt in mine)
                               for mine in used(task_id))
        if in_first or in_second:
            lost[task_id] = (in_first, in_second)
    if a.seconds != b.seconds and any(attempt.late for task_id in both - lost.keys()
                                      for mine in used(task_id) for attempt in mine):
        raise Refused(f"the two runs gave an attempt different times ({a.seconds:.15g} s and "
                      f"{b.seconds:.15g} s) and at least one attempt ran out of time; run one "
                      "version again with the other's --timeout")
    pair = Pair(folders=folders, tasks=(read_tasks(a, both), read_tasks(b, both)),
                jobs=sorted(both), attempts=attempts, lost=lost, shared_only=bool(missing),
                notes=[])
    if not pair.sizes:
        raise Refused("no job is left to compare: at each of them an attempt could not be judged")

    notes = []
    if missing:
        notes.append(f"compared on only the {_many(len(both), 'job')} both runs hold: {counts}, "
                     "and a change in those does not show")
    if stopped:
        notes.append(f"{stopped}: a job or an attempt that did not finish is not compared, and may "
                     "be one that fails")
    if max(numbers) != attempts:
        notes.append("compared on the first "
                     f"{'attempt' if attempts == 1 else f'{attempts:,} attempts'} at each job, "
                     "which both runs have")
    notes += [f"no job of {setting} is left to compare: at each of them an attempt could not be "
              "judged" for setting in sorted(set(map(pair.setting, both)) - pair.sizes.keys())]
    fewest = min(pair.sizes.values())
    if fewest < FEW_JOBS:
        notes.append(f"the smallest setting here has {_many(fewest, 'job')}: so few that a change "
                     "in one setting is seen only when it is very large, and not always then; more "
                     "jobs show smaller changes, more attempts do not")
    return dataclasses.replace(pair, notes=notes)
