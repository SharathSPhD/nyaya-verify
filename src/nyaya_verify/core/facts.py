"""Fact resolution with sublation (badha), SPEC §4.

The record is what the institution would treat as true at decision time. Conflicts are
resolved by pramana precedence then recency; losers are kept as sublated facts, never deleted.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .model import Case, Evidence
from .pack import DomainPack


@dataclass(frozen=True)
class FactEntry:
    subject: str
    attr: str
    value: Any
    evidence_id: str
    sublated_by: str | None = None


@dataclass(frozen=True)
class Mistimed:
    evidence_id: str
    reason: str


@dataclass
class Record:
    facts: dict[tuple[str, str], FactEntry] = field(default_factory=dict)
    sublations: dict[tuple[str, str], list[FactEntry]] = field(default_factory=dict)
    mistimed: list[Mistimed] = field(default_factory=list)
    mistimed_facts: dict[tuple[str, str], list[FactEntry]] = field(default_factory=dict)
    # REQ-F4: equal-pramana, equal-time evidence that disagrees. Never decided by list order.
    contested: dict[tuple[str, str], list[FactEntry]] = field(default_factory=dict)

    def is_contested(self, subject: str, attr: str) -> bool:
        return (subject, attr) in self.contested

    def value(self, subject: str, attr: str) -> Any:
        e = self.facts.get((subject, attr))
        return e.value if e else None

    def entry(self, subject: str, attr: str) -> FactEntry | None:
        return self.facts.get((subject, attr))

    def sublated(self, subject: str, attr: str) -> list[FactEntry]:
        return self.sublations.get((subject, attr), [])

    def values_for(self, subject: str) -> dict[str, Any]:
        return {a: e.value for (s, a), e in self.facts.items() if s == subject}


def _strength(ev: Evidence, precedence: list[str]) -> tuple[int, float]:
    p = precedence.index(ev.pramana) if ev.pramana in precedence else len(precedence)
    return (-p, ev.observed_at.timestamp())


def _rank(ev: Evidence, precedence: list[str]) -> tuple[int, float, str]:
    """Total order (REQ-F1): pramana, then recency, then evidence id (deterministic)."""
    return (*_strength(ev, precedence), ev.id)


def resolve_record(case: Case, pack: DomainPack) -> Record:
    rec = Record()
    by_key: dict[tuple[str, str], list[Evidence]] = defaultdict(list)
    for ev in case.evidence:
        if not ev.valid_at(case.decision_time):
            why = "observed_after_decision" if ev.observed_at > case.decision_time else "expired"
            rec.mistimed.append(Mistimed(ev.id, why))
            for a, v in ev.facts.items():
                rec.mistimed_facts.setdefault((ev.subject, a), []).append(
                    FactEntry(ev.subject, a, v, ev.id))
            continue
        for a in ev.facts:
            by_key[(ev.subject, a)].append(ev)
    for key, evs in by_key.items():
        evs = sorted(evs, key=lambda e: (_strength(e, pack.pramana_precedence), e.id),
                     reverse=True)
        # winner among exact ties is the smallest evidence id, independent of list order
        top = _strength(evs[0], pack.pramana_precedence)
        tied = sorted((e for e in evs if _strength(e, pack.pramana_precedence) == top),
                      key=lambda e: e.id)
        evs = tied + [e for e in evs if e not in tied]
        win = evs[0]
        rivals = [e for e in tied[1:] if e.facts[key[1]] != win.facts[key[1]]]
        if rivals:
            rec.contested[key] = [FactEntry(key[0], key[1], e.facts[key[1]], e.id) for e in
                                  [win, *rivals]]
        rec.facts[key] = FactEntry(key[0], key[1], win.facts[key[1]], win.id)
        losers = [FactEntry(key[0], key[1], e.facts[key[1]], e.id, sublated_by=win.id)
                  for e in evs[1:] if e.facts[key[1]] != win.facts[key[1]]]
        if losers:
            rec.sublations[key] = losers
    return rec
