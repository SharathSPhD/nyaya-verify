"""Put a shadow pilot beside an agent you already call, in one line (docs/SHADOW_PILOT.md).

    agent = watch(ShadowPilot("pilot"), agent, adapter="openai-tools")

The wrapped agent behaves as before: same arguments, same return value, same exceptions.
"""
from __future__ import annotations

from collections.abc import Callable
from functools import wraps


def watch(pilot, agent: Callable, adapter: str | None = None, case_of: Callable | None = None,
          score_of: Callable | None = None) -> Callable:
    """`case_of` turns the agent's first argument into the case (or record) when it is not one already. `score_of`
    gives your model's score for that argument (higher: look first)."""
    @wraps(agent)
    def run(item, *args, **kwargs):
        def the_case():
            try:
                return case_of(item) if case_of else item
            except Exception:  # noqa: BLE001  counted by the pilot as a case it could not read
                return {}
        try:
            out = agent(item, *args, **kwargs)
        except BaseException:
            try:
                pilot.finished(the_case())      # a run that failed recorded nothing: it still counts
            except Exception:  # noqa: BLE001
                pass
            raise
        case = the_case()
        try:
            score = score_of(item) if score_of else None
        except Exception:  # noqa: BLE001  no score is better than a lost case
            score = None
        try:
            if out is None or (isinstance(out, str | dict | list) and not out):
                pilot.finished(case)          # no reply: never let the rules answer in the agent's name
                return out
            pilot.observe(case, output=out, adapter=adapter, score=score)
        except Exception:  # noqa: BLE001  ShadowPilot never raises; another object handed in might
            pass
        return out
    return run
