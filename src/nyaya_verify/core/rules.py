"""Vyapti store (REQ-M3): declarative rules with versions, validity windows and priorities."""
from __future__ import annotations

import operator
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Op = Literal["eq", "ne", "gt", "ge", "lt", "le", "in"]
_OPS = {"eq": operator.eq, "ne": operator.ne, "gt": operator.gt, "ge": operator.ge,
        "lt": operator.lt, "le": operator.le}


class Condition(BaseModel):
    attr: str
    op: Op
    value: Any

    def holds(self, fact: Any) -> bool:
        if fact is None:
            return False
        if self.op == "in":
            return fact in self.value
        try:
            return bool(_OPS[self.op](fact, self.value))
        except TypeError:
            return False


class Conclusion(BaseModel):
    predicate: str
    value: str


class When(BaseModel):
    all: list[Condition]


class Rule(BaseModel):
    id: str
    version: int
    kind: Literal["vyapti", "indicator"]
    priority: int
    effective_from: datetime
    effective_to: datetime | None = None
    conclusion: Conclusion
    when: When
    description: str = ""
    model: str | None = None          # the model whose score the rule reads (DomainPack.models)

    @field_validator("effective_from", "effective_to")
    @classmethod
    def _utc(cls, v):
        from .model import to_naive_utc
        return to_naive_utc(v)

    def in_force(self, t: datetime) -> bool:
        return self.effective_from <= t and (self.effective_to is None or t <= self.effective_to)

    def satisfied_by(self, facts: dict[str, Any]) -> bool:
        return all(c.holds(facts.get(c.attr)) for c in self.when.all)

    def condition_attrs(self) -> set[str]:
        return {c.attr for c in self.when.all}


class RuleStore(BaseModel):
    rules: list[Rule] = Field(default_factory=list)

    def get(self, rule_id: str, version: int) -> Rule | None:
        return next((r for r in self.rules if r.id == rule_id and r.version == version), None)

    def in_force(self, t: datetime) -> list[Rule]:
        return [r for r in self.rules if r.in_force(t)]

    def latest_in_force(self, rule_id: str, t: datetime) -> Rule | None:
        cands = [r for r in self.in_force(t) if r.id == rule_id]
        return max(cands, key=lambda r: r.version) if cands else None
