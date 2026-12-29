"""The release workflow, `.github/workflows/release.yml`: which jobs run when, what each may ask for,
and every check that stands before an upload to PyPI.

What is held, from the file as parsed:
- a signed tag's push builds, checks and uploads to TestPyPI, and stops there;
- a run started by hand with no version builds, checks and uploads nothing;
- a run started by hand on the tag with its version typed runs `pypi-ready` and then `publish`, which
  is in the environment `pypi`, sends the files `pypi-ready` checked and builds nothing;
- `testpypi` and `publish` are the only jobs of any workflow that may ask for an OIDC token, no job
  reads a secret, and every action is pinned to a full commit.

What stops an upload is run, not read: each step's own script, under the shell the workflow names,
with a made-up `gh`, `curl`, `date` and `git` first on the PATH and made-up files.  The made-up `gh`
keeps the filters it is given and hands the rest to `jq`, so the expression in the step is what picks
the run.  Nothing here reaches the network.

The scans of `scripts/release/` that read a keys file are held too: they work when the file holds no
upload token, and they still find a run of the model key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO / ".github" / "workflows"
RELEASING = REPO / "docs" / "releasing.md"
SCRIPTS = REPO / "scripts" / "release"
UPLOAD = "pypa/gh-action-pypi-publish"
SHA = "a6026b3" + "0" * 33
OTHER_SHA = "e27854c" + "1" * 33


def workflow(name: str = "release.yml") -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def jobs() -> dict[str, Any]:
    return workflow()["jobs"]  # type: ignore[no-any-return]


def every_job() -> list[tuple[str, str, dict[str, Any]]]:
    """Every job of every workflow file, as (file name, job key, job)."""
    names = sorted(path.name for path in WORKFLOWS.glob("*.y*ml"))
    return [(name, key, job) for name in names for key, job in workflow(name)["jobs"].items()]


# ---------------------------------------------------------------------------
# which jobs run
# ---------------------------------------------------------------------------


def holds(condition: str, event: str, ref_type: str, version: str) -> bool:
    """A job's `if:` for one run.  It knows three names and no function, so a condition that
    names anything else, `always()` among them, is an error here and has to be thought about."""
    text = condition.strip().removeprefix("${{").removesuffix("}}").strip()
    for name, value in (("github.event_name", event), ("github.ref_type", ref_type),
                        ("inputs.version", version)):
        text = text.replace(name, repr(value))
    text = text.replace("&&", " and ").replace("||", " or ")
    return bool(eval(text, {"__builtins__": {}}))


def jobs_that_run(event: str, ref_type: str, version: str = "") -> list[str]:
    """The jobs of one run in which every job that starts passes: a job starts when every job it
    needs ran and its own condition holds, as GitHub decides it for a condition that calls no
    status function."""
    ran: list[str] = []
    seen: set[str] = set()
    for name, job in jobs().items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        assert set(needs) <= seen, f"{name} is written after the jobs it needs"
        if set(needs) <= set(ran) and holds(str(job.get("if", "True")), event, ref_type, version):
            ran.append(name)
        seen.add(name)
    return ran


REHEARSAL = ["check", "build", "python-3-14"]


@pytest.mark.parametrize(("event", "ref_type", "version", "expected"), [
    ("push", "tag", "", [*REHEARSAL, "testpypi", "testpypi-check"]),
    ("workflow_dispatch", "branch", "", [*REHEARSAL, "dist-check"]),
    ("workflow_dispatch", "tag", "", [*REHEARSAL, "dist-check"]),
    ("workflow_dispatch", "tag", "0.6.0", ["check", "pypi-ready", "publish"]),
    ("workflow_dispatch", "branch", "0.6.0", ["check", "pypi-ready"]),
], ids=["a-tags-push", "by-hand-on-a-branch", "by-hand-on-a-tag-no-version",
        "by-hand-on-the-tag-with-its-version", "by-hand-on-a-branch-with-a-version"])
def test_the_jobs_each_run_starts(event: str, ref_type: str, version: str,
                                  expected: list[str]) -> None:
    assert jobs_that_run(event, ref_type, version) == expected


def test_a_push_never_reaches_pypi_and_a_run_by_hand_never_reaches_testpypi() -> None:
    for ref_type in ("tag", "branch"):
        for version in ("", "0.6.0"):
            assert "publish" not in jobs_that_run("push", ref_type, version)
            assert "testpypi" not in jobs_that_run("workflow_dispatch", ref_type, version)
    assert "publish" not in jobs_that_run("workflow_dispatch", "branch", "0.6.0")


def test_each_uploads_own_condition_refuses_the_other_runs() -> None:
    """Whatever the jobs before it did: `needs` is not what keeps a push from PyPI."""
    allowed = {name: [run for run in (("push", "tag", ""), ("push", "branch", ""),
                                      ("workflow_dispatch", "branch", ""),
                                      ("workflow_dispatch", "branch", "0.6.0"),
                                      ("workflow_dispatch", "tag", ""),
                                      ("workflow_dispatch", "tag", "0.6.0"))
                      if holds(jobs()[name]["if"], *run)] for name in ("testpypi", "publish")}
    assert allowed == {"testpypi": [("push", "tag", "")],
                       "publish": [("workflow_dispatch", "tag", "0.6.0")]}


def test_the_version_is_typed_and_may_be_left_empty() -> None:
    trigger = workflow()[True]  # YAML reads the key `on` as True
    assert trigger["push"] == {"tags": ["v*"]}
    assert list(trigger["workflow_dispatch"]["inputs"]) == ["version"]
    version = trigger["workflow_dispatch"]["inputs"]["version"]
    assert version["type"] == "string"
    assert not version.get("required", False), "a branch's run is started with no version"
    assert version.get("default", "") == "", "never filled in for whoever starts it"


def test_no_check_can_be_passed_over() -> None:
    for name, job in jobs().items():
        assert "continue-on-error" not in job, name
        assert not [s.get("name") for s in job["steps"] if "continue-on-error" in s], name
    for name in ("pypi-ready", "publish"):
        assert not [s.get("name") for s in jobs()[name]["steps"] if "if" in s], name


# ---------------------------------------------------------------------------
# what each job may ask for
# ---------------------------------------------------------------------------


def test_only_the_two_uploads_may_ask_for_an_oidc_token() -> None:
    holders = {(file, key): job["permissions"] for file, key, job in every_job()
               if "id-token" in str(job.get("permissions", ""))}
    assert holders == {("release.yml", "testpypi"): {"id-token": "write"},
                       ("release.yml", "publish"): {"id-token": "write"}}
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        assert workflow(path.name)["permissions"] == {"contents": "read"}, path.name
    assert not [(file, key) for file, key, job in every_job()
                if isinstance(job.get("permissions"), str)], "no job asks for everything at once"


def test_no_job_reads_a_secret() -> None:
    read = [(file, key) for file, key, job in every_job()
            if re.search(r"\$\{\{[^}]*\bsecrets\b", json.dumps(job))]
    assert read == []
    given = {name: sorted(step.get("with", {})) for name, job in jobs().items()
             for step in job["steps"] if step.get("uses", "").startswith(UPLOAD)}
    assert given == {"testpypi": ["repository-url", "skip-existing"], "publish": []}, \
        "neither upload is given a user or a password"


def test_each_upload_is_in_its_own_environment() -> None:
    assert {name: job["environment"]["name"] for name, job in jobs().items()
            if "environment" in job} == {"testpypi": "testpypi", "publish": "pypi"}


def test_every_action_is_pinned_to_a_full_commit_with_its_release_beside_it() -> None:
    lines = [(path.name, line.strip()) for path in sorted(WORKFLOWS.glob("*.y*ml"))
             for line in path.read_text(encoding="utf-8").splitlines()
             if re.match(r"\s*(- )?uses:", line)]
    assert len(lines) > 10, lines
    loose = [found for found in lines
             if not re.search(r"uses: [\w./-]+@[0-9a-f]{40}  # v\d+\.\d+\.\d+$", found[1])]
    assert loose == []


# ---------------------------------------------------------------------------
# what is uploaded
# ---------------------------------------------------------------------------


def test_publish_sends_the_files_pypi_ready_checked_and_builds_nothing() -> None:
    ready = jobs()["pypi-ready"]
    assert ready["permissions"] == {"contents": "read", "actions": "read"}
    taken = [s for s in ready["steps"] if s.get("uses", "").startswith("actions/download-artifact@")]
    assert [s["with"] for s in taken] == [{
        "name": "dist", "path": "dist/", "run-id": "${{ steps.tag-run.outputs.id }}",
        "github-token": "${{ github.token }}"}], "the files the tag's own run built"
    kept = ready["steps"][-1]
    assert kept["uses"].startswith("actions/upload-artifact@"), "kept only after every check"
    assert (kept["with"]["name"], kept["with"]["path"]) == ("dist", "dist/")

    publish = jobs()["publish"]
    assert publish["needs"] == "pypi-ready"
    day, given, upload = publish["steps"]
    assert "run" in day
    assert given["uses"].startswith("actions/download-artifact@")
    assert given["with"] == {"name": "dist", "path": "dist/"}, "this run's own, just checked"
    assert upload["uses"].startswith(UPLOAD) and "with" not in upload, "no address means PyPI"


def test_the_tags_run_and_pypi_ready_hold_testpypi_to_the_build_with_one_script() -> None:
    name = "TestPyPI serves the build's files"
    assert step("testpypi-check", name)["run"] == step("pypi-ready", name)["run"]


# ---------------------------------------------------------------------------
# running a step's own script
# ---------------------------------------------------------------------------

GH = '''\
import json, subprocess, sys

args, folder = sys.argv[2:], sys.argv[1]
with open(folder + "/gh-asked", "a") as log:
    log.write(json.dumps(args) + "\\n")


def option(name):
    return args[args.index(name) + 1] if name in args else None


if args[:2] == ["run", "list"]:
    runs = json.load(open(folder + "/runs.json"))
    for flag, field in (("--workflow", "workflow"), ("--event", "event"),
                        ("--branch", "headBranch"), ("--commit", "headSha")):
        if option(flag):
            runs = [r for r in runs if r[field] == option(flag)]
    answer = runs[:int(option("--limit") or 20)]
    fields = option("--json").split(",")
    answer = [{field: r[field] for field in fields} for r in answer]
elif args[0] == "api":
    pages = json.load(open(folder + "/api.json"))
    if args[1] not in pages:
        sys.exit(f"gh: Not Found (HTTP 404): {args[1]}")
    answer = pages[args[1]]
else:
    sys.exit(f"the made-up gh has no {args}")
done = subprocess.run(["jq", "-r", option("--jq")], input=json.dumps(answer), text=True)
sys.exit(done.returncode)
'''

SITECUSTOMIZE = '''\
import io, json, time, urllib.error, urllib.request

FOLDER = __FOLDER__


def urlopen(url, *args, **kwargs):
    with open(FOLDER + "/urls-asked", "a") as log:
        log.write(url + "\\n")
    page = json.load(open(FOLDER + "/pages.json")).get(url)
    if page is None:
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
    return io.BytesIO(json.dumps(page).encode())


def sleep(seconds):
    with open(FOLDER + "/slept", "a") as log:
        log.write(f"{seconds}\\n")


urllib.request.urlopen, time.sleep = urlopen, sleep
'''


def step(job: str, name: str) -> dict[str, Any]:
    found = [s for s in jobs()[job]["steps"] if s.get("name") == name]
    assert len(found) == 1, (job, name, [s.get("name") for s in jobs()[job]["steps"]])
    return found[0]  # type: ignore[no-any-return]


class Done:
    def __init__(self, code: int, said: str, outputs: str, summary: str) -> None:
        self.code, self.said, self.outputs, self.summary = code, said, outputs, summary

    def refused(self, *words: str) -> bool:
        """Exit 1 with an `::error::` line, which GitHub shows on the run, that holds the words."""
        errors = [line for line in self.said.splitlines() if line.startswith("::error::")]
        return self.code == 1 and any(all(w in line for w in words) for line in errors)


def run_step(folder: Path, job: str, name: str, env: dict[str, str],
             commands: dict[str, str] | None = None) -> Done:
    """Run one step's script as GitHub does: the workflow's default shell, `bash`, which GitHub
    starts with `-e` and `-o pipefail`, in a folder of its own.  `commands` are made-up commands,
    by name, each the body of a shell script; `gh` and `python` are always there."""
    assert workflow()["defaults"]["run"]["shell"] == "bash"
    script = step(job, name)["run"]
    assert "${{" not in script, "a value reaches the script through the environment only"
    assert shutil.which("jq", path="/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"), "needs jq"
    tools, patched = folder / "bin", folder / "patched"
    tools.mkdir()
    patched.mkdir()
    (folder / "gh.py").write_text(GH, encoding="utf-8")
    (patched / "sitecustomize.py").write_text(
        SITECUSTOMIZE.replace("__FOLDER__", repr(str(folder))), encoding="utf-8")
    made = {"gh": f"exec '{sys.executable}' -I '{folder}/gh.py' '{folder}' \"$@\"",
            "python": f"PYTHONPATH='{patched}' exec '{sys.executable}' \"$@\"", **(commands or {})}
    for command, body in made.items():
        (tools / command).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (tools / command).chmod(0o755)
    for kept in ("outputs", "summary"):
        (folder / kept).write_text("", encoding="utf-8")
    done = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        capture_output=True, text=True, timeout=120, cwd=folder,
        env={"PATH": f"{tools}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
             "GITHUB_OUTPUT": str(folder / "outputs"), "GITHUB_STEP_SUMMARY": str(folder / "summary"),
             "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "poisson-labs/tasks",
             "GH_TOKEN": "made-up", **env})
    return Done(done.returncode, done.stdout + done.stderr,
                (folder / "outputs").read_text(encoding="utf-8"),
                (folder / "summary").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# check: the tag
# ---------------------------------------------------------------------------

TAG_STEP = "The ref is a tag GitHub verified as signed, naming this run's commit"


def tag_pages(kind: str = "tag", verified: bool = True, names: str = "commit",
              commit: str = SHA) -> dict[str, Any]:
    return {
        "repos/poisson-labs/tasks/git/ref/tags/v0.6.0": {"object": {"type": kind, "sha": "7" * 40}},
        "repos/poisson-labs/tasks/git/tags/" + "7" * 40: {
            "verification": {"verified": verified, "reason": "valid" if verified else "unsigned"},
            "object": {"type": names, "sha": commit}},
    }


@pytest.mark.parametrize(("pages", "head", "refusal"), [
    (tag_pages(), SHA, None),
    (tag_pages(kind="commit"), SHA, "lightweight"),
    (tag_pages(verified=False), SHA, "does not verify"),
    (tag_pages(commit=OTHER_SHA), SHA, OTHER_SHA),
    (tag_pages(names="tag"), SHA, "names tag"),
    (tag_pages(), OTHER_SHA, OTHER_SHA),
], ids=["signed-on-this-commit", "lightweight", "not-verified", "on-another-commit",
        "around-another-tag", "another-commit-checked-out"])
def test_check_takes_a_signed_tag_that_names_the_runs_commit(
    pages: dict[str, Any], head: str, refusal: str | None, tmp_path: Path
) -> None:
    (tmp_path / "api.json").write_text(json.dumps(pages), encoding="utf-8")
    done = run_step(tmp_path, "check", TAG_STEP, {"GITHUB_REF_NAME": "v0.6.0", "GITHUB_SHA": SHA},
                    {"git": f"echo {head}"})
    assert (done.code == 0) if refusal is None else done.refused(refusal), done.said


def test_check_reads_the_tag_on_every_run_on_a_tag() -> None:
    assert step("check", TAG_STEP)["if"] == "github.ref_type == 'tag'"
    assert jobs()["pypi-ready"]["needs"] == "check", "and before anything is asked of PyPI"


# ---------------------------------------------------------------------------
# pypi-ready: every refusal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "ref", "typed", "passes"), [
    ("tag", "v0.6.0", "0.6.0", True),
    ("tag", "v0.6.0", "0.5.0", False),
    ("tag", "v0.6.0", "v0.6.0", False),
    ("tag", "v0.6.0", " ", False),
    ("branch", "main", "0.6.0", False),
    ("branch", "v0.6.0", "0.6.0", False),
], ids=["the-tags", "another-version", "typed-with-its-v", "a-space", "on-a-branch",
        "on-a-branch-named-as-the-tag"])
def test_pypi_ready_takes_only_the_version_of_the_tag_it_is_on(
    kind: str, ref: str, typed: str, passes: bool, tmp_path: Path
) -> None:
    done = run_step(tmp_path, "pypi-ready", "The version typed is the tag's",
                    {"GITHUB_REF_TYPE": kind, "GITHUB_REF_NAME": ref, "VERSION": typed})
    assert (done.code == 0) if passes else done.refused(kind, ref), done.said


DAY_STEP = "The UTC day is the changelog's or one of the two after it"


@pytest.mark.parametrize(("heading", "today", "passes"), [
    ("## 0.6.0 (2026-12-28)", "2026-12-28", True),
    ("## 0.6.0 (2026-12-28)", "2026-12-29", True),
    ("## 0.6.0 (2026-12-28)", "2026-12-30", True),
    ("## 0.6.0 (2026-12-28)", "2026-12-31", False),
    ("## 0.6.0 (2026-12-28)", "2026-12-27", False),
    ("## 0.6.0 (2026-02-31)", "2026-02-28", False),
    ("## 0.6.0", "2026-12-28", False),
    ("## 0.7.0 (2026-12-28)", "2026-12-28", False),
], ids=["the-day", "the-day-after", "two-days-after", "three-days-after", "the-day-before",
        "a-date-that-is-none", "no-date", "another-version-first"])
def test_pypi_ready_takes_the_changelogs_day_or_the_two_after_it(
    heading: str, today: str, passes: bool, tmp_path: Path
) -> None:
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n{heading}\n\nWords.\n\n## 0.5.0 (2026-12-28)\n", encoding="utf-8")
    done = run_step(tmp_path, "pypi-ready", DAY_STEP, {"VERSION": "0.6.0"},
                    {"date": f'echo "$*" > \'{tmp_path}/date-asked\'; echo {today}'})
    assert (done.code == 0) if passes else done.refused(heading, today), done.said
    assert done.outputs == ("day=2026-12-28\nlast=2026-12-30\n" if passes else "")
    assert "Traceback" not in done.said, done.said
    assert (tmp_path / "date-asked").read_text().split() == ["-u", "+%F"], "the day in UTC"


@pytest.mark.parametrize(("today", "day", "last", "passes"), [
    ("2026-12-28", "2026-12-26", "2026-12-28", True),
    ("2026-12-29", "2026-12-26", "2026-12-28", False),
    ("2026-12-28", "", "", False),
    ("2026-12-27", "2026-12-26", "2026-12-28", True),
    ("2026-12-30", "2026-12-26", "2026-12-28", False),
    ("2026-12-26", "2026-12-26", "2026-12-28", True),
    ("2026-12-25", "2026-12-26", "2026-12-28", False),
    ("2026-12-28", "", "2026-12-28", False),
    ("2026-12-28", "2026-12-26", "", False),
], ids=["the-last-day", "approved-a-day-later", "no-day-given", "a-day-before-the-last",
        "approved-two-days-later", "the-first-day", "a-day-early", "no-first-day", "no-last-day"])
def test_publish_asks_the_day_again_once_it_is_approved(
    today: str, day: str, last: str, passes: bool, tmp_path: Path
) -> None:
    name = "The UTC day is still one this release uploads on"
    assert jobs()["publish"]["steps"][0]["name"] == name, "before anything else"
    assert step("publish", name)["env"] == {
        "DAY": "${{ needs.pypi-ready.outputs.day }}", "LAST": "${{ needs.pypi-ready.outputs.last }}"}
    assert jobs()["pypi-ready"]["outputs"] == {
        "day": "${{ steps.day.outputs.day }}", "last": "${{ steps.day.outputs.last }}"}
    assert step("pypi-ready", DAY_STEP)["id"] == "day"
    done = run_step(tmp_path, "publish", name, {"DAY": day, "LAST": last},
                    {"date": f'[ "$*" = "-u +%F" ] && echo {today}'})
    assert (done.code == 0) if passes else done.refused(today, "nothing"), done.said


@pytest.mark.parametrize(("answer", "exit_code", "refusal"), [
    ("404", 0, None),
    ("200", 0, "already holds 0.6.0"),
    ("503", 0, "503"),
    ("000", 6, "000"),
], ids=["not-there", "there", "an-error", "no-answer"])
def test_pypi_ready_refuses_a_version_pypi_holds_or_will_not_answer_for(
    answer: str, exit_code: int, refusal: str | None, tmp_path: Path
) -> None:
    done = run_step(tmp_path, "pypi-ready", "PyPI does not hold the version yet",
                    {"VERSION": "0.6.0"},
                    {"curl": f"echo \"$*\" > '{tmp_path}/curl-asked'; printf {answer}; exit {exit_code}"})
    assert (done.code == 0) if refusal is None else done.refused(refusal), done.said
    asked = (tmp_path / "curl-asked").read_text().split()
    assert "https://pypi.org/pypi/poisson-tasks/0.6.0/json" in asked, asked


def a_run(number: int, conclusion: str | None = "success", *, status: str = "completed",
          event: str = "push", branch: str = "v0.6.0", sha: str = SHA) -> dict[str, Any]:
    return {"databaseId": 5000 + number, "number": number, "status": status, "conclusion": conclusion,
            "event": event, "headBranch": branch, "headSha": sha, "workflow": "release.yml"}


RUN_STEP = "The newest run of this tag's push passed"


@pytest.mark.parametrize(("runs", "taken", "refusal"), [
    ([a_run(30)], 5030, None),
    ([a_run(31), a_run(30, "failure")], 5031, None),
    ([a_run(31, "failure"), a_run(30)], None, "5031"),
    ([a_run(30), a_run(31, "failure")], None, "5031"),
    ([a_run(31, "cancelled"), a_run(30)], None, "5031"),
    ([a_run(31, None, status="in_progress"), a_run(30)], None, "5031"),
    ([a_run(31, "failure", sha=OTHER_SHA), a_run(30)], None, "5031"),
    ([a_run(31, sha=OTHER_SHA), a_run(30)], None, OTHER_SHA),
    ([a_run(32, event="workflow_dispatch"), a_run(31, "failure")], None, "5031"),
    ([a_run(31, branch="v0.5.0")], None, "no run"),
    ([a_run(31, event="workflow_dispatch")], None, "no run"),
    ([], None, "no run"),
], ids=["passed", "passed-after-a-failure", "failed-after-a-pass", "failed-listed-second",
        "cancelled-after-a-pass", "running-after-a-pass", "failed-on-another-commit",
        "passed-on-another-commit", "a-run-by-hand-does-not-count", "another-tags-run",
        "only-by-hand", "none"])
def test_pypi_ready_takes_only_the_newest_push_run_and_only_if_it_passed(
    runs: list[dict[str, Any]], taken: int | None, refusal: str | None, tmp_path: Path
) -> None:
    (tmp_path / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    done = run_step(tmp_path, "pypi-ready", RUN_STEP, {"GITHUB_REF_NAME": "v0.6.0", "GITHUB_SHA": SHA})
    assert (done.code == 0) if refusal is None else done.refused(refusal), done.said
    assert done.outputs == (f"id={taken}\n" if taken else ""), "no files from a run that did not pass"
    assert step("pypi-ready", RUN_STEP)["id"] == "tag-run"


WHEEL, SDIST = "poisson_tasks-0.6.0-py3-none-any.whl", "poisson_tasks-0.6.0.tar.gz"
BUILT = {WHEEL: b"the wheel", SDIST: b"the sdist"}


def served(files: dict[str, bytes]) -> dict[str, Any]:
    return {"urls": [{"filename": name, "digests": {"sha256": hashlib.sha256(body).hexdigest()}}
                     for name, body in files.items()]}


@pytest.mark.parametrize(("files", "passes"), [
    (BUILT, True),
    ({**BUILT, WHEEL: b"another wheel"}, False),
    ({**BUILT, SDIST: b"another sdist"}, False),
    ({WHEEL: BUILT[WHEEL]}, False),
    ({**BUILT, "poisson_tasks-0.6.0-1-py3-none-any.whl": b"one more"}, False),
    (None, False),
], ids=["the-same", "another-wheel", "another-sdist", "one-missing", "one-more", "not-there"])
def test_pypi_ready_takes_only_files_testpypi_serves_byte_for_byte(
    files: dict[str, bytes] | None, passes: bool, tmp_path: Path
) -> None:
    (tmp_path / "dist").mkdir()
    for name, body in BUILT.items():
        (tmp_path / "dist" / name).write_bytes(body)
    url = "https://test.pypi.org/pypi/poisson-tasks/0.6.0/json"
    (tmp_path / "pages.json").write_text(json.dumps({} if files is None else {url: served(files)}))
    done = run_step(tmp_path, "pypi-ready", "TestPyPI serves the build's files",
                    {"GITHUB_REF_NAME": "v0.6.0"})
    assert (done.code == 0) if passes else done.refused("TestPyPI"), done.said
    asked = (tmp_path / "urls-asked").read_text().split()
    assert set(asked) == {url}
    assert (len(asked) > 1) is (files is None), "it asks again only while TestPyPI has no answer"
    if files is not None:
        for body in BUILT.values():
            assert hashlib.sha256(body).hexdigest() in done.summary, "the approval can be read by"


def test_every_refusal_comes_before_the_files_are_kept_for_publish() -> None:
    names = [s.get("name") or s["uses"].split("@")[0] for s in jobs()["pypi-ready"]["steps"]]
    assert names == [
        "The version typed is the tag's", "actions/checkout", "actions/setup-python", DAY_STEP,
        "PyPI does not hold the version yet", RUN_STEP, "actions/download-artifact",
        "TestPyPI serves the build's files", "actions/upload-artifact"]


# ---------------------------------------------------------------------------
# docs/releasing.md
# ---------------------------------------------------------------------------


def test_releasing_md_starts_the_workflow_as_the_workflow_reads_it() -> None:
    text = RELEASING.read_text(encoding="utf-8")
    started = re.findall(r"gh workflow run release\.yml [^&|;\n]*", text)
    assert [s.strip() for s in started] == [
        "gh workflow run release.yml --repo poisson-labs/tasks --ref <release branch>",
        "gh workflow run release.yml --repo poisson-labs/tasks --ref vX.Y.Z -f version=X.Y.Z",
    ], "on the branch with no version, and on the tag with its own"
    assert "twine@7.0.0 upload" not in text and "TWINE_PASSWORD" not in text


# ---------------------------------------------------------------------------
# the scans that read the keys file
# ---------------------------------------------------------------------------

MODEL_KEY = "made-up-model-key-0123456789abcdef"
TOKEN = "made-up-upload-token-0123456789abcdef"


def scan(script: str, *args: str, cwd: Path) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *args], cwd=cwd,
                          capture_output=True, text=True, timeout=60, env={"PATH": os.environ["PATH"]})
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize(("env", "text", "code"), [
    (f"MODEL_API_KEY={MODEL_KEY}\n", "nothing here\n", 0),
    (f"MODEL_API_KEY={MODEL_KEY}\n", "pypi-" + "A1b2C3d4" * 3 + "\n", 1),
    (f"PYPI_API_TOKEN={TOKEN}\n", "nothing here\n", 0),
    (f"PYPI_API_TOKEN={TOKEN}\n", f"x{TOKEN[3:18]}y\n", 1),
    ("PYPI_API_TOKEN=\n", "nothing here\n", 0),
], ids=["no-token-clean", "no-token-a-token-shape", "a-token-clean", "a-run-of-the-token",
        "an-empty-line"])
def test_the_token_scan_works_with_and_without_a_token_in_the_keys_file(
    env: str, text: str, code: int, tmp_path: Path
) -> None:
    (tmp_path / "keys").write_text(env, encoding="utf-8")
    (tmp_path / "unpacked").mkdir()
    (tmp_path / "unpacked" / "a.txt").write_text(text, encoding="utf-8")
    found, said = scan("scan_token.py", "PYPI_API_TOKEN", "keys", "unpacked", cwd=tmp_path)
    assert found == code, said
    assert f"# {code} hits" in said and "# unpacked: 1 files scanned" in said, said
    assert ("PYPI_API_TOKEN: not in keys" in said) is (TOKEN not in env), said
    assert TOKEN not in said and MODEL_KEY not in said and "A1b2C3d4" not in said, "never a value"


def test_the_key_scan_finds_the_model_key_with_no_token_in_the_keys_file(tmp_path: Path) -> None:
    (tmp_path / "keys").write_text(f"MODEL_API_KEY={MODEL_KEY}\n", encoding="utf-8")
    (tmp_path / "unpacked").mkdir()
    held = tmp_path / "unpacked" / "a.txt"
    held.write_text("nothing here\n", encoding="utf-8")
    code, clean = scan("key_scan.py", "unpacked", "--env", "keys", cwd=tmp_path)
    assert code == 0, clean
    held.write_text(f"x{MODEL_KEY[3:18]}y\n", encoding="utf-8")
    code, hit = scan("key_scan.py", "unpacked", "--env", "keys", cwd=tmp_path)
    assert code == 1 and MODEL_KEY[3:18] not in hit, hit

    checks = (SCRIPTS / "release_checks.sh").read_text(encoding="utf-8")
    looked_for = re.findall(r"grep -q '([^']+)' \$OUT/key-scan/key-scan-runs\.txt", checks)
    (tmp_path / "keys").write_text(f"PYPI_API_TOKEN={TOKEN}\n", encoding="utf-8")
    code, none = scan("key_scan.py", "unpacked", "--env", "keys", cwd=tmp_path)
    assert code == 1, "no key to scan for is not a clean scan"
    assert [[words in said for said in (clean, hit, none)] for words in looked_for] == [
        [False, True, False], [False, False, True]], \
        "release_checks.sh fails on what key_scan.py prints for a run of the key, and for no key"
