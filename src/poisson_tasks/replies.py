"""What counts as the reply an agent's attempt ended with.

One rule, read wherever an attempt is judged: by `poisson-tasks verify` and `poisson-tasks test`, by
`agent_session.ToolSession.finish`, and on a run's traces by the training reward and a card's
records.  Importing the module needs neither the tokenizer file nor `verifiers`.
`tests/test_jd_reply.py` and `tests/test_jd_traces.py` say what counts.
"""

from __future__ import annotations

__all__ = ["reply_of"]


def reply_of(text: str | None) -> str | None:
    """The reply, given the text of the attempt's last message: that text, or `None` when there is
    none, it is empty or it is only white space, which is no reply."""
    return text if text is not None and text.strip() else None
