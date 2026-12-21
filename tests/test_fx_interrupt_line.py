"""Ctrl-C ends every verb with `stopped  interrupted: <what was kept>`, exit 130.

The shared command-line rules (rule 6 of `docs/cli-look.md`) give a stop by Ctrl-C one form: the
verdict word `stopped`, two spaces, `interrupted:` and what was kept.  `run` printed it so; every
other verb printed `interrupted; nothing was written`, and `init` `setup interrupted; ...`.  The
facts stay; the sentence takes the rule's form.

- **IL.1** a Ctrl-C inside any verb but `run` prints `stopped  interrupted: ` and what was kept as
  the first line, and exits 130; under `--json` the stop document's `sentence` is that sentence.
- **IL.2** `init`, stopped during its setup, says the settings file was not written, in the
  same form.
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from tests.fd5_support import World, config, invoke, prog, strict_json, world

__all__ = ["prog", "world"]

ARGV = {
    "init": ["init", "--yes", "--no-check-key", "--force"],
    "generate": ["generate", "--arm", "depth:d1", "--tasks-per-level", "1"],
    "card": ["card", "--published"],
    "verify": ["verify", "--arm", "depth:d1", "--task", "1", "--self-check"],
    "serve": ["serve", "--arm", "depth:d1", "--task", "1", "--http"],
    "test": ["test", "--agent", "true"],
    "export": ["export", "--to", "verifiers"],
    "doctor": ["doctor", "--offline"],
}
LEAD = "stopped  interrupted: "


def write_settings(world: World) -> None:
    made = config().config_from_init_args(["--tasks-per-level", "1"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")


def interrupt(monkeypatch: pytest.MonkeyPatch, module: str, name: str) -> None:
    importlib.import_module("poisson_tasks.cli")
    loaded = importlib.import_module(module)

    def stops(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(loaded, name, stops)


@pytest.mark.parametrize("verb", list(ARGV))
def test_il_1_ctrl_c_inside_a_verb_is_stopped_interrupted_and_what_was_kept(
    verb: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    interrupt(monkeypatch, f"poisson_tasks.cli._{verb}", verb)
    ran = invoke(ARGV[verb], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 130, ran
    assert ran.first.startswith(LEAD) and len(ran.first) > len(LEAD), ran
    under_json = invoke([*ARGV[verb], "--json"], prog=prog, monkeypatch=monkeypatch)
    assert under_json.code == 130, under_json
    document = strict_json(under_json.out)
    assert (document["verdict"], document["sentence"]) == ("stopped", ran.first[len("stopped  "):])


def test_il_2_init_stopped_in_its_setup_says_the_settings_file_was_not_written(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    interrupt(monkeypatch, "poisson_tasks.cli._init", "_read_own")
    ran = invoke(["init", "--yes", "--no-fetch", "--no-check-key", "--own-file", "tools.json"],
                 prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 130, ran
    assert ran.first.startswith(LEAD + "tasks.toml was not written"), ran
    assert not (world.work / "tasks.toml").exists()
