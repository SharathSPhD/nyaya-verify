"""Upadhi search: is a vyapti really invariable, or conditioned by a hidden factor?

Gangesa's tests, made operational. A condition U is an *upadhi* of the concomitance
"hetu H always goes with sadhya S" when (1) U pervades the sadhya: wherever S occurs, U occurs
(sadhyavyapaka), and (2) U does not pervade the hetu: H occurs without U (sadhanavyapaka fails).
Then H does not guarantee S: it does only where U holds. Over a labelled history, with
H = the rule fires and S = the rule's conclusion came true:
  * every (or all but eps of) fired case with S has U;
  * at least `min_counter` fired cases lack U (and, by (1), lack S);
  * U accounts for at least `coverage` of the fired cases where S failed.
Candidates are single conditions on attributes the rule does not already state. The best upadhi
is the one explaining most failures; ties break on the condition's text, so the search is
deterministic.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .model import HistoryCase
from .rules import Condition, Rule


@dataclass(frozen=True)
class Upadhi:
    condition: Condition
    explained: int       # fired-with-failure cases that lack U
    counterexamples: int  # fired cases that lack U
    positives: int
    failures: int

    def text(self) -> str:
        c = self.condition
        return f"{c.attr} {c.op} {c.value!r}"


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _candidates(attr: str, values: list[Any], max_thresholds: int = 40) -> list[Condition]:
    vals = [v for v in values if v is not None]
    if not vals:
        return []
    if all(_is_num(v) for v in vals):
        ds = sorted(set(vals))
        if len(ds) > max_thresholds:
            step = len(ds) / max_thresholds
            ds = [ds[int(i * step)] for i in range(max_thresholds)]
        return [Condition(attr=attr, op=op, value=t) for t in ds for op in ("ge", "le")]
    cats = sorted(set(vals), key=repr)
    out = [Condition(attr=attr, op="eq", value=v) for v in cats]
    if len(cats) > 2:   # "the rule fails when attr == X" is the condition attr != X
        out += [Condition(attr=attr, op="ne", value=v) for v in cats]
    return out


def find_upadhi(rule: Rule, history: list[HistoryCase], eps: float = 0.0, min_counter: int = 2,
                coverage: float = 0.8) -> Upadhi | None:
    v = rule.conclusion.value
    fired = [h for h in history if rule.satisfied_by(h.facts)]
    pos = [h for h in fired if h.outcome == v]
    neg = [h for h in fired if h.outcome != v]
    if not pos or len(neg) < min_counter:
        return None
    stated = rule.condition_attrs()
    attrs = sorted({a for h in fired for a in h.facts} - stated)
    best: tuple | None = None
    for a in attrs:
        for c in _candidates(a, [h.facts.get(a) for h in fired]):
            pos_ok = sum(c.holds(h.facts.get(a)) for h in pos)
            if pos_ok < (1 - eps) * len(pos) - 1e-12:
                continue
            lacking = [h for h in fired if not c.holds(h.facts.get(a))]
            if len(lacking) < min_counter:
                continue
            explained = sum(1 for h in lacking if h.outcome != v)
            if explained < coverage * len(neg) - 1e-12:
                continue
            key = (-explained, len(lacking) - explained, repr((c.attr, c.op, c.value)))
            if best is None or key < best[0]:
                best = (key, Upadhi(c, explained, len(lacking), len(pos), len(neg)))
    return best[1] if best else None
