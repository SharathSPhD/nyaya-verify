"""Domain pack (REQ-M5): all domain knowledge as data. The core never imports a domain."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_serializer, model_validator

from .rules import Rule, RuleStore


class AbsenceRequirement(BaseModel):
    sources: list[str]
    min_variants: int = 1
    window_days: int = 0


class RegtechConflict(BaseModel):
    """A thesis that contradicts a deterministic software-layer disposition."""
    source: str                       # evidence source, e.g. regtech.aml
    fact: str                         # e.g. rt_aml_disposition
    equals: str | bool | int | float  # the value that makes the thesis untenable
    predicate: str
    value: str                        # thesis value that conflicts (e.g. not_suspicious)


class RegtechPolicy(BaseModel):
    """Opt-in: high-risk theses must rest on software-layer (RegTech) evidence.

    required[tier] lists evidence sources that must be present in the case and fresh;
    a conflict is a thesis the software layer already contradicts (escalated, not repaired).
    """
    required: dict[str, list[str]] = Field(default_factory=dict)
    max_age_days: int | None = 30
    conflicts: list[RegtechConflict] = Field(default_factory=list)


class ModelUse(BaseModel):
    """What one model's score may ground in this pack. A case cannot grant itself a use."""
    versions: list[str]                                  # first 12 hex digits of the model file's sha256
    subject_kind: str                                    # the kind of record a score is made for
    decisions: list[str]                                 # the decisions it may ground
    max_age_days: int | None = None
    inputs_must_include: list[str] = Field(default_factory=list)      # named sets of records that had to be scored
    values_required: list[str] = Field(default_factory=list)          # each must be under its line
    features_fixed_at: dict[str, float] = Field(default_factory=dict)
    # The model's approved lines. A checker takes the line from here, never from the case; the payment release line is
    # `release_below` / (1 + money already sent to the payee in 30 days / monthly income), recomputed from the ledger.
    lines: dict[str, float] = Field(default_factory=dict)
    # The names a score record must give its values, and the line each is held to (docs/SCORE_INPUT_SPEC.md):
    # `release` is release_below, `release_moved` is that line moved by what was sent to the payee, `block` is block_above.
    value_lines: dict[str, Literal["release", "release_moved", "block"]] = Field(default_factory=dict)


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
    # attribute -> absolute numeric tolerance for stated-vs-recorded agreement (e.g. money: 0.01).
    # Overrides the verifier-wide abs_tol so a loose tolerance on one field cannot mask another.
    attr_tolerances: dict[str, float] = Field(default_factory=dict)
    # Freshness (avacchedaka in time): evidence older than the limit cannot support a reason.
    # An attribute's limit is max_age_days[attr], else its window_days scope, else the default.
    max_age_days: dict[str, int] = Field(default_factory=dict)
    default_max_age_days: int | None = None
    # Narrative certainty (config-driven lexicon, regexes): a filing rests on suspicion, so prose that
    # asserts proven wrongdoing overclaims what the evidence supports. Empty = check off.
    certainty_markers: list[str] = Field(default_factory=list)
    # Allowed risk tiers. An unknown tier fails closed to the strictest checking and is reported.
    risk_tiers: list[str] = Field(default_factory=lambda: ["standard", "high"])
    # Opt-in (None = off, so existing packs and certified results are unchanged).
    regtech_evidence: RegtechPolicy | None = None
    # Typed claims (Argument.claims). require: an argument without claims is `unproven` (escalate), so omitting
    # them cannot skip the check. severity: narrative-derived findings default to warning because the claim
    # checker still false-alarms on clean fresh narratives (~52% on synthetic fresh narratives); set "fault" to enforce.
    require_claims: bool = False
    claim_severity: Literal["warning", "fault"] = "warning"

    # Before a clearing decision, these facts are recomputed from the two records and must agree (detectors/recompute.py).
    # None = on for screening packs (by pack name or case domain), so a pack compiled without the setting still has it; [] = off.
    # Rules that hold back an equal-priority conclusion but never carry a decision alone: a person decides.
    hold_only: list[str] = Field(default_factory=list)
    # Rules that may decide, but where they are the only ground a person may take the case instead.
    may_escalate: list[str] = Field(default_factory=list)
    recompute_to_clear: list[str] | None = None
    # model name -> approved use. A rule that reads a score names its model (Rule.model).
    models: dict[str, ModelUse] = Field(default_factory=dict)
    # decision -> checks that must be on record for it, whatever the argument cites (detectors/required_checks.py).
    # "warning" leaves the verdict as it is; "fault" holds the case for a person.
    required_checks: dict[str, list[str]] = Field(default_factory=dict)
    required_checks_severity: Literal["warning", "fault"] = "warning"
    # Off by default: the wording patterns caught 0 of 21 unseen tipping-off sentences, and a warning
    # that rarely fires reads as if messages were being checked.
    tipping_off_warning: bool = False

    @model_serializer(mode="wrap")
    def _without_unset_switch(self, handler):       # packs that do not use it keep their digest
        out = handler(self)
        if not out.get("tipping_off_warning"):
            out.pop("tipping_off_warning", None)
        return out

    @model_validator(mode="after")
    def _named_models_are_declared(self):
        missing = sorted({r.model for r in self.rules if r.model and r.model not in self.models})
        if missing:
            raise ValueError(f"pack {self.name}: rules name undeclared models {missing}")
        return self

    def freshness_limit(self, attr: str) -> int | None:
        if attr in self.max_age_days:
            return self.max_age_days[attr]
        w = self.attr_scopes.get(attr, {}).get("window_days")
        return int(w) if w else self.default_max_age_days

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
    def from_yaml(cls, path: str | Path) -> DomainPack:
        path = Path(path)
        raw = yaml.safe_load(path.read_text())
        seen = {path.stem}
        while base := raw.pop("extends", None):     # overlay: top-level keys here replace the base pack's
            if base in seen:
                raise ValueError(f"pack {path.stem}: extends goes round in a circle at {base}")
            seen.add(base)
            raw = {**yaml.safe_load((path.parent / f"{base}.yaml").read_text()), **raw}
        if added := raw.pop("add_rules", None):     # an overlay may add rules without repeating the base pack's
            raw["rules"] = [*raw.get("rules", []), *added]
        return cls.model_validate(raw)
