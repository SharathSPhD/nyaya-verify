"""The blended verification layer as one call.

Pipeline (each stage is optional; an arm that is absent abstains and the arbiter works with what it has):
  1. platform Verifier on the typed argument (Nyaya hetvabhasa detectors; every fault is a typed proof obligation that failed)
  2. optional proof arm (antt kernel) re-checks the same obligations independently and returns a certificate
  3. narrative obligations: typed claims (emitted by the agent or extracted by a model) reconciled against the ledger, temporal claims
     discharged by SMT with counterexample transactions, tipping-off lexicon
  4. optional judge callable for what typed checks cannot read (free text)
  5. Dempster-Shafer arbitration with per-(arm, source) reliabilities fitted on held-out evaluations ((private research report, not part of this repository))
Verdict: reject (grounds attached), accept (only with deterministic clean evidence and no flag) or escalate (conflict, ignorance, or a judge flag nothing confirms).
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from ..core.verifier import Verifier, VerifierConfig, free_text, stray_text
from ..narrative.claims import Claims, Ledger, check, tipping_off
from . import smt
from .baselines import reconcile
from .combine import DempsterShafer, Vote

DEFAULT_ARBITER = Path(__file__).parents[3] / "results" / "fusion" / "arbiter.json"


@dataclass
class FusionVerdict:
    verdict: str                                 # accept | reject | escalate
    belief_fault: float
    plausibility_fault: float
    conflict: float
    votes: dict[str, bool | None]
    grounds: list[str] = field(default_factory=list)          # what the deterministic arms found, in words
    counterexamples: list[smt.Violation] = field(default_factory=list)
    certificate: dict | None = None                           # from the proof arm when it accepted

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["counterexamples"] = [v.__dict__ for v in self.counterexamples]
        return d


class FusionVerifier:
    def __init__(self, pack: DomainPack, arbiter: DempsterShafer | None = None, judge: Callable[..., bool | None] | None = None,
                 proof_arm=None, reject_at: float = 0.5):
        self.verifier = Verifier(pack, VerifierConfig.model_validate({"tier2_always": False, "unread_text": "pass"}))   # text: see verify()
        self.pack = pack
        self.arbiter = arbiter or self._load_default()
        self.judge = judge
        self.proof_arm = proof_arm
        self.reject_at = reject_at

    @staticmethod
    def _load_default() -> DempsterShafer:
        if DEFAULT_ARBITER.exists():
            return DempsterShafer.from_json(json.loads(DEFAULT_ARBITER.read_text()))
        return DempsterShafer({("judge", 1): 0.9, ("typed:emitted", 1): 0.9, ("typed:extracted", 1): 0.2, ("tip", 1): 0.5, ("proof", 1): 0.9,
                               ("judge", 0): 0.6, ("typed:emitted", 0): 0.3})

    def verify(self, case: Case, argument: Argument, *, narrative: str | None = None, claims: Claims | None = None,
               claims_source: str = "emitted", ledger: Ledger | None = None, temporal: smt.TemporalClaims | None = None) -> FusionVerdict:
        votes: dict[str, Vote] = {}
        grounds: list[str] = []
        res = self.verifier.verify(case, argument)
        typed_flag = res.verdict != "accept"
        grounds += [f"{f.hetvabhasa}/{f.subtype}: {f.message}" for f in res.findings if f.severity == "fault"]
        cert = None
        if claims is not None and ledger is not None:
            found = check(claims, ledger)
            typed_flag = typed_flag or bool(found) or reconcile(claims, ledger)
            grounds += [f"{k}: {d}" for k, d in found]
        votes["typed"] = Vote(typed_flag, claims_source)
        counter: list[smt.Violation] = []
        if temporal is not None and ledger is not None:
            counter = smt.discharge(temporal, ledger.txns, ledger.subject)
            if counter:
                votes["typed"] = Vote(True, claims_source)
                grounds += [f"{v.kind}: '{v.claim}' refuted by {', '.join(v.txn_ids[:5])}" for v in counter]
        if self.proof_arm is not None:
            pr = self.proof_arm.check(case, argument, self.pack)
            # the kernel re-checks the same obligations as Nyaya, so its vote is not independent evidence: Dempster's rule would
            # double count it. It sharpens the typed vote (a refusal counts as a typed flag) and supplies the certificate.
            if pr.valid is False:
                votes["typed"] = Vote(True, claims_source)
                grounds.append("antt kernel refused: " + pr.detail)
            cert = pr.certificate if pr.valid else None
        # the tip and judge arms see every written word, the argument's own as well as the keyword's
        narrative = "\n".join(dict.fromkeys(t for t in (narrative, *free_text(argument), *stray_text(case, self.pack, argument)) if t and t.strip())) or None
        if narrative is not None:
            tip = tipping_off(narrative)
            votes["tip"] = Vote(tip)
            if tip:
                grounds.append("tipping_off: narrative advises informing the customer of a report")
            if self.judge is not None:
                votes["judge"] = Vote(self.judge(case, argument, narrative))
        bel, pl, k = self.arbiter.combine(votes)
        flags = [v.flag for v in votes.values() if v.flag is not None]
        if bel >= self.reject_at:
            verdict = "reject"
        elif flags and not any(flags) and k == 0:
            verdict = "accept"       # every arm that ran found nothing, and none disagrees
            if narrative and votes.get("judge", Vote(None)).flag is None:
                verdict = "escalate"     # the typed arms passed, but no judge read the text
                grounds.append("free_text_unread: no judge read the written reasons")
        else:
            verdict = "escalate"     # a flag the arbiter does not trust alone (e.g. a judge flag nothing confirms), conflict, or no evidence
        return FusionVerdict(verdict, bel, pl, k, {a: v.flag for a, v in votes.items()}, grounds, counter, cert)
