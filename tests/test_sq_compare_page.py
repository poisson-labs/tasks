"""The payments set's page leads on to comparing two versions of an agent, and its commands work."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.sq_support import page, payments_set, section, tasks
from tests.test_dw_gate_workflow import EXAMPLE
from tests.test_fd6_docs import blocks_of


def test_sq3_the_payments_page_leads_on_to_comparing_two_versions(tmp_path: Path) -> None:
    text = page("sets/payments-back-office/README.md")
    assert text.index("\n## Run your own agent\n") < text.index("\n## Compare two versions\n")
    told = section(text, "## Compare two versions")
    assert "This needs Tasks 0.7.0 or later" in told and "](../../docs/prove.md)" in told
    (commands,) = [block.body for block in blocks_of(told) if block.language == "bash"]
    install, export = commands.splitlines()
    assert install == 'pip install --upgrade "poisson-tasks[prove]"'

    pytest.importorskip("poisson_prove")
    folder = payments_set(tmp_path / "refund desk")
    for more in (" --blind-retry", ""):
        ran = tasks(folder, "test", "--agent", EXAMPLE + more, "--arm", "landed:l1")
    assert ran.stdout.splitlines()[-1] == f"next: {export}", "test does not end as the page says"
    compared = tasks(folder, *export.split()[1:])
    assert compared.returncode == 0, compared.stderr
    assert compared.stdout.splitlines()[-1].startswith("next: poisson-prove diff "), compared
