"""Verifier: runs tiered detectors, routes the verdict, emits an audit trace (SPEC §6)."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .context import VerificationContext
from .detectors import get_detector
from .detectors.recompute import recompute_context_facts, recompute_to_clear
from .detectors.required_checks import required_checks
from .detectors.required_facts import NO_MODEL, needs_a_model, not_checked, required_facts
from .findings import HETVABHASA, Finding
from .model import WINDOW, Argument, Case, HistoryCase
from .pack import DomainPack
from .proof import get_proof_arm

SEVERITY = {"accept": 0, "repair": 1, "escalate": 2, "reject": 3}
DEFAULT_ROUTING = {
    "ashraya_asiddha": "reject", "svarupa_asiddha": "repair", "vyapyatva_asiddha": "repair",
    "kalatita": "repair", "badhita": "escalate", "viruddha": "reject",
    "savyabhichara": "repair", "satpratipaksha": "escalate", "anupalabdhi": "repair",
    "paksabhasa": "repair",
    "unproven": "escalate", "proof_invalid": "reject",
}


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str,
                                     separators=(",", ":")).encode()).hexdigest()


def free_text(argument: Argument) -> list[str]:
    """Every free-text field of an argument that no detector reads."""
    return [t for t in (argument.narrative, *(r.reason for r in argument.rebuttals)) if t.strip()]


# Strings that are not words: a short step id, a number or date, a version.
_PLAIN = re.compile(r"h-?\d{0,4}|[-+]?\d+(\.\d+)*|\d{4}-\d{2}(-\d{2}([T ][\d:.+Z-]+)?)?|" + WINDOW.strip("^$"))


def _words(value) -> set[str]:
    """Every string in a JSON value, keys included."""
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return {str(k) for k in value} | {w for v in value.values() for w in _words(v)}
    if isinstance(value, list | tuple):
        return {w for v in value for w in _words(v)}
    return set()


def _literals(schema) -> set[str]:
    """The fixed words the argument's schema offers (quantity names, scopes, statuses)."""
    if isinstance(schema, dict):
        own = {v for v in schema.get("enum", []) if isinstance(v, str)}
        own |= {schema["const"]} if isinstance(schema.get("const"), str) else set()
        return own | {w for v in schema.values() for w in _literals(v)}
    if isinstance(schema, list):
        return {w for v in schema for w in _literals(v)}
    return set()


SCHEMA_WORDS = frozenset(_literals(Argument.model_json_schema())
                         | {"lower_priority", "conditions_unmet", "not_in_force"})


def stray_text(case: Case, pack: DomainPack, argument: Argument) -> list[str]:
    """Strings in the other fields that the case, the pack and the schema do not know. A sentence typed where an id or a
    name belongs, however its words are joined, is free text too. Ids are compared with the record, not only by shape."""
    known = _words(case.model_dump(mode="json")) | _words(pack.model_dump(mode="json")) | SCHEMA_WORDS
    body = argument.model_dump(mode="json", exclude={"narrative", "case_id", "rebuttals"})
    body["rebuttals"] = [{"rule_id": r.rule_id, "ground": r.ground} for r in argument.rebuttals]
    steps = body.pop("hetu")
    sent = [w for w in _words_of_values(body) if w not in known]
    for h in steps:
        step = h.pop("id")
        if not (step in known or (step.startswith("h-") and step[2:] in known)):
            sent.append(step)
        sent += [w for w in _words_of_values(h) if w not in known]
    if argument.case_id != case.id:
        sent.append(argument.case_id)
    return [w for w in sent if w.strip() and not _PLAIN.fullmatch(w)]


def _words_of_values(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [w for v in value.values() for w in _words_of_values(v)]
    if isinstance(value, list | tuple):
        return [w for v in value for w in _words_of_values(v)]
    return []


def reading_digest(case: Case, argument: Argument) -> str:
    """What a reader judged: the whole case and the whole argument. A change to either voids the reading."""
    return digest([case.model_dump(mode="json"), argument.model_dump(mode="json")])


class TextReading(BaseModel):
    """A judge's or a person's reading of an argument's free text. Supplied by the caller that ran the reader, never
    by the agent that wrote the text: it is not part of the Argument. Bound to the exact case and argument it was judged
    against by `judged_sha256` (`reading_digest`)."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["judge", "human"]
    reader: str = Field(min_length=1)      # a judge: model and harness; a person: their operator id
    judged_sha256: str
    sound: bool


class VerifierConfig(BaseModel):
    tier1: list[str] = Field(default_factory=lambda: [*HETVABHASA, "regtech_evidence", "typed_claims", "score_provenance"])
    tier2: list[str] = Field(default_factory=lambda: ["tarka"])
    tier2_risk_tiers: list[str] = Field(default_factory=lambda: ["high"])
    tier2_always: bool = False
    # Tier 3 tests the vyapti itself against history (upadhi). Runs only when history is supplied.
    tier3: list[str] = Field(default_factory=lambda: ["upadhi"])
    upadhi_eps: float = 0.25         # share of positive-outcome history that may lack the upadhi
    upadhi_min_counter: int = 3      # hetu-bearing cases without the upadhi needed as counterexamples
    upadhi_coverage: float = 0.6     # share of failures the upadhi must account for
    routing: dict[str, str] = Field(default_factory=dict)
    # Proof arms (core/proof.py). A decision without a valid certificate routes by `unproven`
    # (default escalate); a refuted one by `proof_invalid` (default reject).
    proof_arms: list[str] = Field(default_factory=list)
    # strict: equal-priority rivals are cleared only by the escalation decision.
    # name_only: legacy, a rebuttal naming the rival clears it (kept to reproduce review B2).
    rebuttal_policy: str = "strict"
    # Rule kinds that can defeat or rival a conclusion. Indicators are red flags, never decisive,
    # so by default they cannot (found on independent templates: dev split, 2026-12-19).
    defeater_kinds: list[str] = Field(default_factory=lambda: ["vyapti"])
    # When true, a rebuttal must carry a typed ground; free text alone is unverifiable and is a fault.
    rebuttal_requires_ground: bool = False
    # Nothing here reads free text (narrative, rebuttal reasons). "refer": a decision that carries any is not accepted
    # until a TextReading of that text is supplied. "pass": only for a caller that does not act on the text at all.
    unread_text: Literal["refer", "pass"] = "refer"
    # Declared by the setup, never by an agent or a case record. False: score rules are listed as not checked and the
    # verdict rests on the other rules. True (default): a missing score is "cannot verify".
    ml_model_installed: bool = True
    rel_tol: float = 1e-9      # numeric agreement between a stated reason and the evidence
    abs_tol: float = 1e-9

    def route(self, hetvabhasa: str) -> str:
        return {**DEFAULT_ROUTING, **self.routing}.get(hetvabhasa, "escalate")

    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:12]


@dataclass
class Trace:
    case_id: str
    domain: str
    verdict: str
    findings: list[Finding]
    detectors_run: list[str]
    timings_ms: dict[str, float]
    config_hash: str
    sublations: list[dict] = field(default_factory=list)
    mistimed: list[dict] = field(default_factory=list)
    contested: list[dict] = field(default_factory=list)
    proofs: list[dict] = field(default_factory=list)
    reading: dict | None = None       # who read the free text, when a reading was counted
    not_checked: list[dict] = field(default_factory=list)    # rules that lacked a fact; does not change the verdict

    @property
    def outcome(self) -> str:
        """`accepted`: everything was checked. `checked_text_unread`: the typed part passed and nothing was found
        wrong, but the written reasons still need a judge or a person. Otherwise the verdict."""
        if self.verdict == "accept":
            return "accepted"
        if self.verdict == "escalate" and any(f.subtype == "free_text_unread" for f in self.findings):
            return "checked_text_unread"
        return self.verdict

    @property
    def fault_classes(self) -> set[str]:
        return {f.hetvabhasa for f in self.findings if f.severity == "fault"}

    @property
    def unchecked(self) -> list[str]:
        """What the record lacks for a check to run. Separate from what is wrong."""
        return [f.message for f in self.findings if f.severity == "uncheckable"]

    def to_dict(self) -> dict:
        return {"case_id": self.case_id, "domain": self.domain, "verdict": self.verdict,
                "findings": [f.to_dict() for f in self.findings],
                "detectors_run": self.detectors_run, "timings_ms": self.timings_ms,
                "config_hash": self.config_hash, "sublations": self.sublations,
                "mistimed": self.mistimed, "contested": self.contested,
                "proofs": self.proofs, "outcome": self.outcome, "reading": self.reading,
                "not_checked": self.not_checked}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str, indent=2)


class Verifier:
    def __init__(self, pack: DomainPack, config: VerifierConfig | None = None):
        self.pack = pack
        self.config = config or VerifierConfig()
        self._hash = hashlib.sha256(
            (self.config.digest() + pack.model_dump_json()).encode()).hexdigest()[:12]

    def proof_arms(self):
        """Instantiated once per verifier so an arm can hold a cache (batched / async judges)."""
        if not hasattr(self, "_arms"):
            self._arms = [get_proof_arm(n) for n in self.config.proof_arms]
        return self._arms

    def _run(self, names, ctx, findings, ran, timings):
        for name in names:
            t0 = time.perf_counter()
            findings.extend(get_detector(name).detect(ctx))
            timings[name] = round((time.perf_counter() - t0) * 1000, 4)
            ran.append(name)

    def verify(self, case: Case, argument: Argument,
               history: list[HistoryCase] | None = None, reading: TextReading | None = None) -> Trace:
        ctx = VerificationContext(case, argument, self.pack, self.config, history)
        findings: list[Finding] = []
        ran: list[str] = []
        timings: dict[str, float] = {}
        self._run(self.config.tier1, ctx, findings, ran, timings)
        findings.extend(recompute_to_clear(ctx))
        findings.extend(recompute_context_facts(ctx))
        ran.append("recompute_to_clear")
        findings.extend(required_checks(ctx))
        tier1_clean = not any(f.severity == "fault" for f in findings)
        unknown_tier = case.risk_tier not in self.pack.risk_tiers
        if unknown_tier:                  # fail closed: a typo must not weaken checking
            findings.append(Finding("tarka", "unknown_risk_tier", "pratijna",
                                    f"risk tier {case.risk_tier!r} is not one of {self.pack.risk_tiers}; "
                                    "checked as the strictest tier", (), severity="warning"))
        gate = self.config.tier2_always or unknown_tier or (
            tier1_clean and case.risk_tier in self.config.tier2_risk_tiers)
        if gate:
            self._run(self.config.tier2, ctx, findings, ran, timings)
        if history:
            self._run(self.config.tier3, ctx, findings, ran, timings)
        findings = required_facts(ctx, findings)
        proofs: list[dict] = []
        for arm in self.proof_arms():
            res = arm.check(case, argument, self.pack)
            cert = res.certificate
            proofs.append({"checker": res.checker, "version": res.version, "valid": res.valid,
                           "certificate_digest": digest(cert) if cert is not None else None,
                           "certificate": cert, "detail": res.detail})
            if res.valid is False:
                findings.append(Finding("proof_invalid", res.checker, "nigamana",
                                        f"{res.checker}: {res.detail}", res.refs))
            elif res.valid is None or cert is None:
                findings.append(Finding("unproven", res.checker, "nigamana",
                                        f"{res.checker}: no certificate. {res.detail}", res.refs))
        verdict = "accept"
        for f in findings:
            if f.severity == "fault":
                action = self.config.route(f.hetvabhasa)
                if SEVERITY[action] > SEVERITY[verdict]:
                    verdict = action
        if SEVERITY[verdict] < SEVERITY["escalate"] and any(f.severity == "uncheckable" for f in findings):
            verdict = "escalate"              # not found wrong, but not checked: a person decides
        counted = None
        if (verdict == "accept" and self.config.unread_text == "refer"
                and (free_text(argument) or stray_text(case, self.pack, argument))):
            if reading is None or reading.judged_sha256 != reading_digest(case, argument):
                findings.append(Finding("unproven", "free_text_unread", "nigamana",
                                        "the typed claims passed; the free text was not read: send it to a judge or a person",
                                        (), severity="uncheckable"))
                verdict = "escalate"
            else:
                counted = reading.model_dump(exclude={"judged_sha256"})
                if not reading.sound:
                    findings.append(Finding("svarupa_asiddha", "reading_found_fault", "nigamana",
                                            f"the {reading.kind} that read the written reasons found a fault in them", ()))
                    verdict = self.config.route("svarupa_asiddha")
        subl = [{"subject": s.subject, "attr": s.attr, "value": s.value,
                 "evidence": s.evidence_id, "sublated_by": s.sublated_by}
                for lst in ctx.record.sublations.values() for s in lst]
        mist = [{"evidence": m.evidence_id, "reason": m.reason} for m in ctx.record.mistimed]
        cont = [{"subject": k[0], "attr": k[1], "evidence": [e.evidence_id for e in v],
                 "values": [e.value for e in v]} for k, v in ctx.record.contested.items()]
        subject = argument.pratijna.subject
        skipped = [{"rule": r.id, "conclusion": r.conclusion.value, "facts": lacks,
                    **({} if self.config.ml_model_installed or not needs_a_model(lacks) else {"why": NO_MODEL})}
                   for r, lacks in not_checked(
            self.pack, ctx.t, argument.pratijna.predicate, ctx.subject_record,
            lambda a: ctx.record.is_contested(subject, a))]
        return Trace(case.id, case.domain, verdict, findings, ran, timings, self._hash, subl, mist,
                     cont, proofs, counted, skipped)
