"""Domain model (SPEC §3). Pure data: no behaviour beyond lookups."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


def to_naive_utc(v: datetime | None) -> datetime | None:
    """Real feeds carry timezones; the engine compares naive UTC. Normalise at the boundary."""
    if v is not None and v.tzinfo is not None:
        return v.astimezone(UTC).replace(tzinfo=None)
    return v


Pramana = Literal["pratyaksha", "anumana", "upamana", "shabda"]
FactValue = Any


class Entity(BaseModel):
    id: str
    kind: str = "entity"
    attributes: dict[str, Any] = Field(default_factory=dict)


class Evidence(BaseModel):
    """REQ-M1: one source item asserting facts about a subject, typed by pramana."""
    id: str
    subject: str
    pramana: Pramana
    source: str
    facts: dict[str, FactValue]
    observed_at: datetime
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    # Avacchedaka: what the fact is limited to (window, unit, level). Empty = unspecified.
    scope: dict[str, Any] = Field(default_factory=dict)

    _utc = field_validator("observed_at", "valid_from", "valid_to")(to_naive_utc)

    def valid_at(self, t: datetime) -> bool:
        if self.observed_at > t:
            return False
        if self.valid_from and t < self.valid_from:
            return False
        if self.valid_to and t > self.valid_to:
            return False
        return True


class SearchRecord(BaseModel):
    """REQ-M2: evidence that a search capable of perceiving the pratiyogin was made."""
    id: str
    pratiyogin: str
    subject: str
    sources: list[str]
    variants_checked: int
    window_from: datetime
    window_to: datetime

    _utc = field_validator("window_from", "window_to")(to_naive_utc)


SCHEMA_VERSION = "1.0"


class Case(BaseModel):
    """REQ-M2."""
    schema_version: str = SCHEMA_VERSION
    id: str
    domain: str
    decision_time: datetime
    entities: list[Entity]
    evidence: list[Evidence]
    searches: list[SearchRecord] = Field(default_factory=list)
    risk_tier: str = "standard"
    meta: dict[str, Any] = Field(default_factory=dict)

    _utc = field_validator("decision_time")(to_naive_utc)

    @model_validator(mode="after")
    def _unique_evidence_ids(self):
        ids = [e.id for e in self.evidence]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise ValueError(f"duplicate evidence ids: {dup}")
        return self

    def evidence_by_id(self, eid: str) -> Evidence | None:
        return next((e for e in self.evidence if e.id == eid), None)

    def search_by_id(self, sid: str) -> SearchRecord | None:
        return next((s for s in self.searches if s.id == sid), None)

    def entity_ids(self) -> set[str]:
        return {e.id for e in self.entities}


class Pratijna(BaseModel):
    subject: str
    predicate: str
    value: str


class Hetu(BaseModel):
    id: str
    subject: str
    attr: str
    value: FactValue
    evidence_refs: list[str] = Field(default_factory=list)


class RuleRef(BaseModel):
    rule_id: str
    version: int


class Nigamana(BaseModel):
    decision: str


class Rebuttal(BaseModel):
    rule_id: str
    reason: str = ""
    # Optional typed ground, checkable against the record: lower_priority | conditions_unmet |
    # not_in_force. Free-text reason stays unverified; a typed ground that is false is a fault.
    ground: str | None = None


class AbsenceClaim(BaseModel):
    pratiyogin: str
    subject: str
    search_ref: str | None = None


class TypedQuantity(BaseModel):
    """A number the narrative asserts, typed so it can be recomputed from the case ledger."""
    quantity: Literal["count", "sum", "net", "loss", "forwarded_pct", "retained_pct", "n_accounts",
                      "n_intermediaries", "n_senders", "max", "avg"]
    value: float
    scope: Literal["in", "out", "all", "cash", "noncash", "per_hop", "further", "cash_near_limit", "unspecified"] = "unspecified"
    approx: bool = False
    bound: Literal["upper", "lower"] | None = None
    unit: Literal["currency", "percent", "count"] = "currency"


class TypedClaims(BaseModel):
    """What the agent's prose asserts, emitted as structured output (schema 1.x, additive, optional).

    Checked deterministically against `case.meta["ledger"]` by the `typed_claims` detector."""
    quantities: list[TypedQuantity] = Field(default_factory=list)
    accounts_cited: list[str] = Field(default_factory=list)
    direction: list[tuple[str, Literal["sent", "received"]]] = Field(default_factory=list)
    entity_assertions: list[tuple[str, str]] = Field(default_factory=list)
    screenings_clear: list[str] = Field(default_factory=list)
    kyc_refreshed: str | None = None
    says_certain: bool = False


class Argument(BaseModel):
    """REQ-M4: the five-member argument as a claim graph. Narrative is free text."""
    schema_version: str = SCHEMA_VERSION
    case_id: str
    pratijna: Pratijna
    hetu: list[Hetu]
    udaharana: list[RuleRef]
    nigamana: Nigamana
    rebuttals: list[Rebuttal] = Field(default_factory=list)
    absence_claims: list[AbsenceClaim] = Field(default_factory=list)
    narrative: str = ""
    claims: TypedClaims | None = None


class HistoryCase(BaseModel):
    """A past, outcome-labelled case: the data a vyapti is tested against (upadhi audit)."""
    facts: dict[str, FactValue]
    outcome: str
    cited: str | None = None   # id of the rule the adjudicated decision relied on
