"""Proof-carrying decisions: pluggable proof arms that certify an argument (or fail to).

A `ProofArm` independently checks that the argument's conclusion follows from the case record and the
pack (a symbolic derivation, a Lean/SMT proof, a rule-trace replay, ...) and returns a certificate.
The verifier turns the result into findings, so routing and audit work unchanged:
  valid=True  + certificate       -> no finding; certificate digest goes into the audit record
  valid=False                     -> fault `proof_invalid`  (default route: reject)
  valid=None / no certificate     -> fault `unproven`       (default route: escalate)
Arms are configured by name in `VerifierConfig.proof_arms`; third-party arms register by decorator or
by dotted path 'pkg.module:Class'.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .model import Argument, Case
from .pack import DomainPack


@dataclass
class ProofResult:
    valid: bool | None                      # True proved, False refuted, None could not decide
    checker: str
    version: str = "0"
    certificate: dict[str, Any] | None = None   # machine-checkable evidence, JSON-serialisable
    detail: str = ""
    refs: tuple[str, ...] = field(default_factory=tuple)


@runtime_checkable
class ProofArm(Protocol):
    name: str
    version: str

    def check(self, case: Case, argument: Argument, pack: DomainPack) -> ProofResult: ...


_ARMS: dict[str, type] = {}


def register_proof_arm(cls):
    _ARMS[cls.name] = cls
    return cls


def get_proof_arm(name: str) -> ProofArm:
    if name in _ARMS:
        return _ARMS[name]()
    if ":" in name:
        mod, _, attr = name.partition(":")
        return getattr(importlib.import_module(mod), attr)()
    raise KeyError(f"unknown proof arm {name!r}; known: {sorted(_ARMS)}")


@register_proof_arm
class RuleTraceArm:
    """Reference arm: replays the cited rules against the argument's own reasons and the case's
    resolved facts and certifies that every condition of one cited decisive rule is satisfied and
    concludes the thesis. Deliberately simple: a baseline for research arms to beat or complement."""
    name = "rule-trace"
    version = "1"

    def check(self, case: Case, argument: Argument, pack: DomainPack) -> ProofResult:
        store = pack.rule_store()
        facts = {(h.subject, h.attr): h.value for h in argument.hetu}
        th = argument.pratijna
        for ref in argument.udaharana:
            r = store.get(ref.rule_id, ref.version)
            if not r or not r.in_force(case.decision_time):
                continue
            if r.conclusion.predicate != th.predicate or r.conclusion.value != th.value:
                continue
            steps = []
            for c in r.when.all:
                v = facts.get((th.subject, c.attr))
                if v is None or not c.holds(v):
                    steps = None
                    break
                steps.append({"attr": c.attr, "op": c.op, "bound": c.value, "value": v})
            if steps is not None:
                return ProofResult(True, self.name, self.version,
                                   {"rule": [r.id, r.version], "conclusion": [th.predicate, th.value],
                                    "steps": steps}, "all conditions of the cited rule hold")
        return ProofResult(None, self.name, self.version, None,
                           "no cited in-force rule is fully satisfied by the stated reasons")
