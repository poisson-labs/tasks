"""The log of the made-up agent (`tests/ty_test_agent.py`), which agents add to while a test reads it.

- **SG.2** a last line that is still being written is passed over, and is read once it is whole.  A
  whole line that is not JSON still stops the test.
"""

from __future__ import annotations

import json

import pytest

from tests import ty_test_agent as agent
from tests.fd5_support import World, world
from tests.ty_test_support import Script

__all__ = ["world"]


def test_sg_2_a_line_still_being_written_is_passed_over(world: World) -> None:
    script = Script(world)
    assert script.entries() == []
    whole = [{"event": "start", "task": "a"}, {"event": "end", "task": "a \u2028 é"}]
    text = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in whole).encode()
    for cut in range(len(text) + 1):
        script.log.write_bytes(text[:cut])
        ended = text[:cut].count(b"\n")
        assert script.entries() == whole[:ended], cut
        assert agent.entries(str(script.log)) == whole[:ended], cut
    assert script.starts() == whole[:1] and script.ends() == whole[1:]


def test_sg_2_a_whole_line_that_is_not_json_still_stops_the_test(world: World) -> None:
    script = Script(world)
    script.log.write_bytes(b'{"event": "start"\n')
    with pytest.raises(ValueError):
        script.entries()
