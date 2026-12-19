"""Narrative adapter: extracts a claim graph from a lightly tagged narrative.

Agents (or analysts) that write prose can mark the load-bearing lines with tags. Everything else
stays free text (TRIZ C2: take out only the load-bearing part). An LLM-backed extractor for
untagged prose lives in `claude.py`.

    THESIS: A suspicion=suspicious
    REASON h1: A.cash_near_threshold_30d=4 [fs:cash_near_threshold_30d:A]
    RULE: AML-STRUCT v2
    REBUT: AML-PROFILE-OK | defeated by higher-priority AML-SOF-DOC
    ABSENT: adverse_media A [S-AM]
    DECISION: file_sar
"""
from __future__ import annotations

import json
import re

from ..core.model import (AbsenceClaim, Argument, Case, Hetu, Nigamana, Pratijna, Rebuttal,
                          RuleRef)
from .base import AgentOutput, register_adapter

_RE = {
    "thesis": re.compile(r"^THESIS:\s*(\S+)\s+(\w+)=(\S+)\s*$"),
    "reason": re.compile(r"^REASON\s+(\S+):\s*(\S+?)\.(\w+)=(.+?)\s*\[(.*)\]\s*$"),
    "rule": re.compile(r"^RULE:\s*(\S+)\s+v(\d+)\s*$"),
    "rebut": re.compile(r"^REBUT:\s*(\S+)\s*\|\s*(.*)$"),
    "absent": re.compile(r"^ABSENT:\s*(\w+)\s+(\S+)\s*(?:\[(.*)\])?\s*$"),
    "decision": re.compile(r"^DECISION:\s*(\S+)\s*$"),
}


def _val(s: str):
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return s


def render_narrative(arg: Argument) -> str:
    p = arg.pratijna
    lines = [f"THESIS: {p.subject} {p.predicate}={p.value}"]
    for h in arg.hetu:
        lines.append(f"REASON {h.id}: {h.subject}.{h.attr}={json.dumps(h.value)} "
                     f"[{', '.join(h.evidence_refs)}]")
    lines += [f"RULE: {r.rule_id} v{r.version}" for r in arg.udaharana]
    lines += [f"REBUT: {r.rule_id} | {r.reason}" for r in arg.rebuttals]
    lines += [f"ABSENT: {a.pratiyogin} {a.subject}" + (f" [{a.search_ref}]" if a.search_ref else "")
              for a in arg.absence_claims]
    lines.append(f"DECISION: {arg.nigamana.decision}")
    return "\n".join(lines)


class UnextractableClaim(ValueError):
    """The text carries no machine-checkable claim. No certificate is possible, so it escalates."""


@register_adapter
class NarrativeAdapter:
    name = "narrative"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        text = str(output.payload)
        thesis, decision = None, None
        hetu, rules, rebuts, absent = [], [], [], []
        for line in text.splitlines():
            line = line.strip()
            if m := _RE["thesis"].match(line):
                thesis = Pratijna(subject=m[1], predicate=m[2], value=m[3])
            elif m := _RE["reason"].match(line):
                refs = [r.strip() for r in m[5].split(",") if r.strip()]
                hetu.append(Hetu(id=m[1], subject=m[2], attr=m[3], value=_val(m[4]),
                                 evidence_refs=refs))
            elif m := _RE["rule"].match(line):
                rules.append(RuleRef(rule_id=m[1], version=int(m[2])))
            elif m := _RE["rebut"].match(line):
                rebuts.append(Rebuttal(rule_id=m[1], reason=m[2]))
            elif m := _RE["absent"].match(line):
                absent.append(AbsenceClaim(pratiyogin=m[1], subject=m[2], search_ref=m[3] or None))
            elif m := _RE["decision"].match(line):
                decision = m[1]
        if thesis is None or decision is None:
            raise UnextractableClaim("narrative has no THESIS or DECISION line; use the LLM extractor")
        return Argument(case_id=case.id, pratijna=thesis, hetu=hetu, udaharana=rules,
                        nigamana=Nigamana(decision=decision), rebuttals=rebuts,
                        absence_claims=absent, narrative=text)
