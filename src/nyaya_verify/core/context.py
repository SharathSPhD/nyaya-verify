"""Per-verification context shared by detectors (computed once, read many)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property

from .facts import Record, resolve_record
from .model import Argument, Case, HistoryCase
from .pack import DomainPack
from .rules import Rule, RuleStore


@dataclass
class VerificationContext:
    case: Case
    argument: Argument
    pack: DomainPack
    config: object | None = None
    history: list[HistoryCase] | None = None
    store: RuleStore = field(init=False)
    record: Record = field(init=False)

    def __post_init__(self) -> None:
        self.store = self.pack.rule_store()
        self.record = resolve_record(self.case, self.pack)

    @property
    def t(self) -> datetime:
        return self.case.decision_time

    @property
    def thesis_value(self) -> str:
        return self.argument.pratijna.value

    @property
    def opposite(self) -> str | None:
        p = self.argument.pratijna
        return self.pack.opposite(p.predicate, p.value)

    @cached_property
    def cited_rules(self) -> list[Rule]:
        """Cited rules that exist in the store (any validity)."""
        out = []
        for ref in self.argument.udaharana:
            r = self.store.get(ref.rule_id, ref.version)
            if r is not None:
                out.append(r)
        return out

    def _on_thesis_predicate(self, r: Rule) -> bool:
        return r.conclusion.predicate == self.argument.pratijna.predicate

    @cached_property
    def supporting_rules(self) -> list[Rule]:
        return [r for r in self.cited_rules
                if self._on_thesis_predicate(r) and r.conclusion.value == self.thesis_value]

    @cached_property
    def stated_facts(self) -> dict:
        subj = self.argument.pratijna.subject
        return {h.attr: h.value for h in self.argument.hetu if h.subject == subj}

    @cached_property
    def subject_record(self) -> dict:
        return self.record.values_for(self.argument.pratijna.subject)

    @property
    def rebuttal_policy(self) -> str:
        return getattr(self.config, "rebuttal_policy", "strict")

    @property
    def escalates(self) -> bool:
        return self.argument.nigamana.decision == self.pack.escalate_decision

    @cached_property
    def effective_supporting(self) -> list[Rule]:
        """Cited rules that conclude the thesis, are in force, and hold on the record.

        Priority comparisons use only these: an unsatisfied citation cannot raise the bar."""
        return [r for r in self.supporting_rules
                if r.in_force(self.t) and r.satisfied_by(self.subject_record)]

    def opposing_rules_on_record(self) -> list[Rule]:
        """Rules in force that the record satisfies and that conclude the opposite thesis."""
        opp = self.opposite
        return [r for r in self.store.in_force(self.t)
                if self._on_thesis_predicate(r) and r.conclusion.value == opp
                and r.kind in getattr(self.config, "defeater_kinds", ["vyapti"])
                and r.satisfied_by(self.subject_record)]

    @property
    def max_supporting_priority(self) -> int | None:
        return max((r.priority for r in self.effective_supporting), default=None)

    def rebutted(self, rule_id: str) -> bool:
        """A rebuttal that merely names the rival counts only under the legacy policy.

        Under `strict`, an applicable equal-priority rival is cleared by escalation only; a
        rebuttal is advisory because no free-text reason can defeat a rule of equal priority."""
        if self.rebuttal_policy != "name_only":
            return False
        return any(rb.rule_id == rule_id for rb in self.argument.rebuttals)
