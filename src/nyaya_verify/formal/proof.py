"""The antt arm as a core ProofArm: certify an argument by having the AnTT kernel accept every audit.

Enable with `proof_arms: ["nyaya_verify.formal.proof:AnttProofArm"]` (needs ANTT_BIN and ANTT_LIB).
valid=True  -> certificate = module digest + kernel build + theorems accepted
valid=False -> the audits the kernel refused are named in `refs`
valid=None  -> antt could not decide (parse error, limit): never treated as a proof
"""
from __future__ import annotations

from ..core.model import Argument, Case
from ..core.pack import DomainPack
from ..core.proof import ProofResult, register_proof_arm
from .arm import AnttArm


@register_proof_arm
class AnttProofArm:
    name = "antt"
    version = "1"

    def __init__(self):
        self._arm: AnttArm | None = None

    def check(self, case: Case, argument: Argument, pack: DomainPack) -> ProofResult:
        if self._arm is None:
            self._arm = AnttArm()
        v = self._arm.check_many([("x", case, argument, pack)])["x"]
        if v.error:
            return ProofResult(None, self.name, self.version, None, f"antt could not decide: {v.error[:200]}")
        if v.failed:
            return ProofResult(False, self.name, self.version, None,
                               "the AnTT kernel refused: " + ", ".join(sorted(v.failed)), tuple(sorted(v.failed)))
        cert = {"module_sha256": v.module_sha, "kernel_build": self._arm.kernel_build,
                "theorems_accepted": v.checked, "statement": "nyaya_verify/formal/antt/Nyaya.antt"}
        return ProofResult(True, self.name, self.version, cert, "every audit theorem was accepted by the AnTT kernel")
