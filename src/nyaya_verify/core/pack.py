"""Domain pack (REQ-M5): all domain knowledge as data. The core never imports a domain."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from .rules import Rule, RuleStore


class AbsenceRequirement(BaseModel):
    sources: list[str]
    min_variants: int = 1
    window_days: int = 0


class DomainPack(BaseModel):
    name: str
    description: str = ""
    predicates: dict[str, list[str]]
    decisions: dict[str, dict[str, str]]
    pramana_precedence: list[str]
    absence_requirements: dict[str, AbsenceRequirement] = Field(default_factory=dict)
    rules: list[Rule]
    escalate_decision: str = "escalate"
    # attribute -> required scope (avacchedaka), e.g. {"cash_30d": {"window_days": 30}}
    attr_scopes: dict[str, dict] = Field(default_factory=dict)

    def rule_store(self) -> RuleStore:
        return RuleStore(rules=self.rules)

    def opposite(self, predicate: str, value: str) -> str | None:
        vals = self.predicates.get(predicate, [])
        if value not in vals or len(vals) != 2:
            return None
        return vals[1] if vals[0] == value else vals[0]

    def decision_for(self, predicate: str, value: str) -> str | None:
        return self.decisions.get(predicate, {}).get(value)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DomainPack":
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))
