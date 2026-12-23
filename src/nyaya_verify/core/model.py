"""Domain model (SPEC §3). Pure data: no behaviour beyond lookups."""
from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_serializer, model_validator


def to_naive_utc(v: datetime | None) -> datetime | None:
    """Real feeds carry timezones; the engine compares naive UTC. Normalise at the boundary."""
    if v is not None and v.tzinfo is not None:
        return v.astimezone(UTC).replace(tzinfo=None)
    return v


def check_window(window: str) -> str:
    """The window if it can be applied: real dates in order, and at most a century of days. Else ValueError."""
    if not re.match(WINDOW, window):
        raise ValueError(f"window must be 'all', '<days>d' or 'YYYY-MM-DD..YYYY-MM-DD', not {window!r}")
    if window.endswith("d"):
        if len(window) > 6 or int(window[:-1]) > 36500:
            raise ValueError(f"window of days is at most 36500d, not {window!r}")
    elif window != "all":
        first, last = (date.fromisoformat(d) for d in window.split(".."))      # refuses 30 February
        if first > last:
            raise ValueError(f"window ends before it starts: {window!r}")
    return window


Pramana = Literal["pratyaksha", "anumana", "upamana", "shabda"]
FactValue = Any
# a date window: "all", "30d" or "2026-01-01..2026-01-31"
WINDOW = r"^(all|[1-9]\d*d|\d{4}-\d{2}-\d{2}\.\.\d{4}-\d{2}-\d{2})$"


class Entity(BaseModel):
    id: str
    kind: str = "entity"
    attributes: dict[str, Any] = Field(default_factory=dict)


class ScoreValue(BaseModel):
    """One score a model gave and the line it had to meet."""
    name: str
    value: float
    line: float


class Score(BaseModel):
    """Where a model score came from. The pack says what each model may be used for."""
    model: str
    model_version: str
    made_for: str                                    # id of the record the score is about
    inputs: list[str] = Field(default_factory=list)  # ids of the records scored, in the case's ledger
    values: list[ScoreValue] = Field(default_factory=list)
    features_fixed_at: dict[str, float] = Field(default_factory=dict)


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
    score: Score | None = None                       # set on a model's inference

    _utc = field_validator("observed_at", "valid_from", "valid_to")(to_naive_utc)

    @model_serializer(mode="wrap")
    def _without_no_score(self, handler):
        out = handler(self)
        if out.get("score") is None:
            out.pop("score", None)
        return out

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
    # naming one makes a count, sum, max or average exact over those rows only (narrative/arithmetic.py)
    window: str | None = Field(default=None, pattern=WINDOW)

    @model_serializer(mode="wrap")
    def _without_no_window(self, handler):          # arguments made before the field keep their digest
        out = handler(self)
        if out.get("window") is None:
            out.pop("window", None)
        return out

    @field_validator("window")
    @classmethod
    def _real_window(cls, v):
        return v if v is None else check_window(v)

    @model_validator(mode="after")
    def _window_only_where_it_is_applied(self):     # refused rather than ignored or read as some other scope
        if self.window is None:
            return self
        if self.quantity not in ("count", "sum", "max", "avg"):
            raise ValueError(f"a window applies to count, sum, max and avg, not {self.quantity}")
        if self.scope not in ("in", "out", "all", "cash", "noncash", "unspecified"):
            raise ValueError(f"a window cannot be combined with the scope {self.scope}")
        return self


class FactClaim(BaseModel):
    evidence_id: str
    attr: str
    value: FactValue


class ScoreClaim(BaseModel):
    evidence_id: str
    value: float
    side: Literal["below_release", "between", "at_or_above_block"]
    name: str | None = None          # which of the score record's values this is (docs/SCORE_INPUT_SPEC.md)


class AwaitedClaim(BaseModel):
    """The dataset's status words."""
    evidence_id: str
    status: Literal["not_requested", "awaiting_reply", "replied", "replied_in_part", "no_reply"]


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
    # What the argument relies on, checked against the evidence itself (no ledger needed)
    facts: list[FactClaim] = Field(default_factory=list)
    scores: list[ScoreClaim] = Field(default_factory=list)
    awaited: list[AwaitedClaim] = Field(default_factory=list)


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

    @model_validator(mode="wrap")
    @classmethod
    def _keep_unknown_text(cls, data, handler):
        """Whatever the schema does not have would be dropped, and so pass unread. Any text under such a key, at any
        depth, is moved into `narrative`."""
        argument = handler(data)
        if isinstance(data, dict):
            found = _dropped_text(data, argument.model_dump(mode="json"))
            if found:
                argument.narrative = "\n".join([argument.narrative, *found]).strip()
        return argument


def _texts(value) -> list[str]:
    """Every piece of text in a value, key names that read as words included."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, dict):
        return [t for k, v in value.items() for t in [*(_texts(k) if len(str(k).split()) > 1 else []), *_texts(v)]]
    if isinstance(value, list | tuple):
        return [t for v in value for t in _texts(v)]
    return []


def _dropped_text(sent, kept, path: str = "") -> list[str]:
    if isinstance(sent, dict) and isinstance(kept, dict):
        out = []
        for key, value in sent.items():
            here = f"{path}{key}"
            if key in kept:
                out += _dropped_text(value, kept[key], here + ".")
            else:
                words = _texts({key: value})
                if words:
                    out.append(f"[{here}] {' '.join(words)}")
        return out
    if isinstance(sent, list | tuple) and isinstance(kept, list):
        return [t for i, (a, b) in enumerate(zip(sent, kept, strict=False)) for t in _dropped_text(a, b, f"{path}{i}.")]
    return []

class HistoryCase(BaseModel):
    """A past, outcome-labelled case: the data a vyapti is tested against (upadhi audit)."""
    facts: dict[str, FactValue]
    outcome: str
    cited: str | None = None   # id of the rule the adjudicated decision relied on
