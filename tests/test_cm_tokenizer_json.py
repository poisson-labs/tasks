"""The missing-tokenizer refusal under `--json` prints the verb's document, frozen as tests.

Without the tokenizer file, a verb that needs it refuses with one `error:` line and
`next: <prog> doctor --fix`, exit 1.  Under `--json` it printed nothing on stdout, where the
verifiers refusal prints the verb's document with the verdict `refused`.  Now both do.

- I9.1: with no tokenizer file, `generate --json`, `run --json`, `card --json RUN`,
  `export --json` and `verify --json`, each given what it needs to reach the check, exit 1 and print
  exactly one document on stdout: the verb's schema at `/1`, verdict `refused`, the sentence of the
  `error:` line, and `next` holding `<prog> doctor --fix --yes`, which fetches the file without a
  question, so a program or an agent that follows it never meets a prompt;
- I9.2: without `--json`, the exit code and the `error:` line are as before and the `next:` line
  names `<prog> doctor --fix --yes`
  (`tests/test_fd5_fresh.py::test_fd5_21_a_command_that_needs_the_tokenizer_says_so_and_how_to_fix_it`);
- I9.3: an I9.1 call writes nothing: the working folder and the home folder are as they were;
- I9.4: `docs/commands.md`'s verdict table gives `generate` `ok`, `refused` and `stopped`, as the
  code does (`tests/test_lr_docs.py`'s `test_lr_19_` tests, whose verdict scan now counts a verb
  that calls `need_tokenizer`);
- I9.5: every place in `src/` and `docs/` that tells a user to fetch the tokenizer file with
  `doctor --fix` names `doctor --fix --yes`: each `doctor --fix` in a page of `docs/` or in a string
  of the package, and each command the package builds from the words `doctor` and `--fix`.  Two
  places are not that: `doctor`'s own refusal of `--fix` off a terminal, which says to pass
  `--yes`, and the guided session's "Check this environment" step, which runs `doctor --fix` at a
  terminal, where the question is the point.

`run` and `export` refuse for want of verifiers before they look for the tokenizer, so their
cases need the extra.  Each command runs in a fresh interpreter on a copy of the package without
its tokenizer file (`tests/fd5_support.py`).
"""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path

import pytest

from tests.fd5_support import (
    World,
    bare_package,
    config,
    error_lines,
    fresh,
    next_commands,
    prog,
    strict_json,
    tree,
    world,
)

__all__ = ["bare_package", "prog", "world"]

FIXTURES = Path(__file__).with_name("fixtures")
REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "src" / "poisson_tasks"

NEEDS_TOKENIZER = {
    "generate": ["generate", "--json", "--arm", "depth:d1", "--tasks-per-level", "1"],
    "generate-from-the-file": ["--json", "generate"],
    "run": ["run", "--json", "--dry-run", "--offline"],
    "card": ["card", "--json", "run"],
    "export": ["export", "--json", "--to", "verifiers"],
    "verify": ["verify", "--json", "--arm", "depth:d1", "--task", "1", "--self-check"],
}


@pytest.mark.parametrize("name", list(NEEDS_TOKENIZER))
def test_cm_i9_1_with_no_tokenizer_json_prints_the_verbs_refused_document(
    name: str, prog: str, world: World, bare_package: Path,
) -> None:
    made = config().config_from_init_args(["--tasks-per-level", "1"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    shutil.copytree(FIXTURES / "lr" / "run-0.4.2", world.work / "run")
    before = tree(world.work), tree(world.home)
    ran = fresh(NEEDS_TOKENIZER[name], prog=prog, world=world, package_root=bare_package,
                job={"package_must_be": str(bare_package)})
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1 and "tokenizer file" in errors[0], ran
    assert next_commands(ran.err) == [f"{prog} doctor --fix --yes"], ran
    assert ran.out.strip(), f"no document on stdout\n{ran}"
    document = strict_json(ran.out)
    verb = name.split("-")[0]
    assert isinstance(document, dict), ran.out
    assert document["schema"] == f"poisson-tasks.{verb}/1", document
    assert document["verdict"] == "refused", document
    assert document["sentence"] == errors[0].removeprefix("error: "), (document, errors)
    assert f"{prog} doctor --fix --yes" in document["next"], document
    assert (tree(world.work), tree(world.home)) == before


# ---------------------------------------------------------------------------
# I9.5: every place that says to fetch the file names doctor --fix --yes
# ---------------------------------------------------------------------------

BARE_FIX = re.compile(r"doctor --fix(?! --yes)")
NOT_A_FETCH = {
    # doctor's refusal of --fix off a terminal: it is the line that says to pass --yes
    "src/poisson_tasks/cli/_doctor.py": ("pass --yes",),
}
"""Strings that name `doctor --fix` without telling a user to fetch the file with it."""
AT_A_TERMINAL = "src/poisson_tasks/cli/_session.py"
"""The guided session's step runs `doctor --fix` itself, at a terminal, and asks."""


def _words(node: ast.AST) -> list[str]:
    """The string constants among a call's arguments or a list's items, in order."""
    items = node.args if isinstance(node, ast.Call) else getattr(node, "elts", [])
    return [item.value for item in items
            if isinstance(item, ast.Constant) and isinstance(item.value, str)]


def test_cm_i9_5_every_place_that_says_fetch_the_tokenizer_names_doctor_fix_yes() -> None:
    bare: list[str] = []
    for page in sorted((REPO / "docs").rglob("*.md")):
        flat = " ".join(page.read_text(encoding="utf-8").split())
        bare += [f"{page.relative_to(REPO)}: {m.group(0)!r}" for m in BARE_FIX.finditer(flat)]
    for path in sorted(PACKAGE.rglob("*.py")):
        where = str(path.relative_to(REPO))
        parsed = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(parsed):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if BARE_FIX.search(node.value) and not any(
                        words in node.value for words in NOT_A_FETCH.get(where, ())):
                    bare.append(f"{where}:{node.lineno}: {node.value[:80]!r}")
            elif isinstance(node, (ast.Call, ast.List, ast.Tuple)) and where != AT_A_TERMINAL:
                words = _words(node)
                if "doctor" in words and "--fix" in words and "--yes" not in words:
                    bare.append(f"{where}:{node.lineno}: {words}")
    assert bare == [], bare
