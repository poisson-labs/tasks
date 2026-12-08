"""Run the depth knob's arms through Prove, end to end, and read the outcomes.

    python examples/prove_sweep/run.py [--store DIR]

The example itself is in the package, as `poisson_tasks.prove_example`, so that it runs from an
install with no checkout: `python -m poisson_tasks.prove_example`. This file runs it with the
store beside itself (default: ./example-store beside this file), where a checkout has always
kept it. The module's docstring says what the example does and which files it writes.

It needs Prove installed (`pip install "poisson-tasks[prove]"`).
"""

from __future__ import annotations

import pathlib

from poisson_tasks.prove_example import main

HERE = pathlib.Path(__file__).resolve().parent

if __name__ == "__main__":
    main(default_store=HERE / "example-store", prog="python examples/prove_sweep/run.py")
