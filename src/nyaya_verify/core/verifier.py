"""Verifier: runs tiered detectors, routes the verdict, emits an audit trace (SPEC §6)."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from .context import VerificationContext
from .detectors import get_detector
from .detectors.recompute import recompute_context_facts, recompute_to_clear
from .findings import HETVABHASA, Finding
from .model import Argument, Case, HistoryCase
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


class VerifierConfig(BaseModel):
    tier1: list[str] = Field(default_factory=lambda: [*HETVABHASA, "regtech_evidence", "typed_claims"])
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

    @property
    def fault_classes(self) -> set[str]:
        return {f.hetvabhasa for f in self.findings if f.severity == "fault"}

    def to_dict(self) -> dict:
        return {"case_id": self.case_id, "domain": self.domain, "verdict": self.verdict,
                "findings": [f.to_dict() for f in self.findings],
                "detectors_run": self.detectors_run, "timings_ms": self.timings_ms,
                "config_hash": self.config_hash, "sublations": self.sublations,
                "mistimed": self.mistimed, "contested": self.contested,
                "proofs": self.proofs}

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
               history: list[HistoryCase] | None = None) -> Trace:
        ctx = VerificationContext(case, argument, self.pack, self.config, history)
        findings: list[Finding] = []
        ran: list[str] = []
        timings: dict[str, float] = {}
        self._run(self.config.tier1, ctx, findings, ran, timings)
        findings.extend(recompute_to_clear(ctx))
        findings.extend(recompute_context_facts(ctx))
        ran.append("recompute_to_clear")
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
        subl = [{"subject": s.subject, "attr": s.attr, "value": s.value,
                 "evidence": s.evidence_id, "sublated_by": s.sublated_by}
                for lst in ctx.record.sublations.values() for s in lst]
        mist = [{"evidence": m.evidence_id, "reason": m.reason} for m in ctx.record.mistimed]
        cont = [{"subject": k[0], "attr": k[1], "evidence": [e.evidence_id for e in v],
                 "values": [e.value for e in v]} for k, v in ctx.record.contested.items()]
        return Trace(case.id, case.domain, verdict, findings, ran, timings, self._hash, subl, mist,
                     cont, proofs)
