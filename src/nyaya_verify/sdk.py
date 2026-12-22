"""Stable public SDK. `from nyaya_verify.sdk import Nyaya` is the supported integration surface.

    nyaya = Nyaya()                                  # built-in screening, aml, fraud packs
    v = nyaya.verify("aml", case, agent_output, adapter="openai-tools")
    if v.accepted: ...  elif v.repairable: agent.retry(v.feedback()) else: escalate(v)

    @nyaya.guard("aml", adapter="json", on_escalate=queue_for_mlro)
    def investigate(case): ...                       # returns the agent's output; guard repairs it
"""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapters.base import AgentOutput, get_adapter
from .adapters.narrative import UnextractableClaim
from .audit import AuditLog, build_record
from .builtin import DEFAULT_PACKS, builtin_names, load_builtin
from .core.findings import Finding
from .core.model import Argument, Case, Nigamana, Pratijna
from .core.pack import DomainPack
from .core.verifier import Trace, Verifier, VerifierConfig
from .observability import Metrics, log_event
from .schema import check_compatible

__all__ = ["AgentOutput", "Argument", "Case", "DomainPack", "Nyaya", "Verification"]


@dataclass
class Verification:
    trace: Trace
    argument: Argument
    audit: dict | None = None

    @property
    def verdict(self) -> str:
        return self.trace.verdict

    @property
    def proofs(self) -> list[dict]:
        """Certificates from the configured proof arms (empty if none configured)."""
        return self.trace.proofs

    @property
    def accepted(self) -> bool:
        return self.verdict == "accept"

    @property
    def repairable(self) -> bool:
        return self.verdict == "repair"

    @property
    def needs_human(self) -> bool:
        return self.verdict in ("escalate", "reject")

    def feedback(self) -> str:
        """Typed, actionable repair message to hand back to the agent (never contains the answer)."""
        faults = [f for f in self.trace.findings if f.severity == "fault"]
        if not faults:
            return "No faults."
        lines = ["Your argument failed verification. Fix these and resubmit the full argument:"]
        lines += [f"- {f.hetvabhasa}/{f.subtype} in {f.member}: {f.message}" for f in faults]
        return "\n".join(lines)

    def to_dict(self) -> dict:
        d = self.trace.to_dict()
        if self.audit:
            d["audit"] = {"hash": self.audit.get("hash"), "prev_hash": self.audit.get("prev_hash")}
        return d


class Nyaya:
    def __init__(self, packs: dict[str, DomainPack | str | Path] | None = None,
                 config: VerifierConfig | dict | None = None, audit: AuditLog | None = None,
                 default_adapter: str = "native", store_payload: bool = False,
                 metrics: Metrics | None = None, plugins: bool = False):
        if packs is None:
            packs = {n: load_builtin(n) for n in DEFAULT_PACKS}
        self.default_adapter = default_adapter
        self.audit_log = audit
        self._activation_lock = threading.Lock()
        self.store_payload = store_payload
        self.metrics = metrics or Metrics()
        self._cfg = (config if isinstance(config, VerifierConfig)
                     else VerifierConfig.model_validate(config or {}))
        self._packs: dict[str, DomainPack] = {}
        self._verifiers: dict[str, Verifier] = {}
        self._hooks: list[Callable[[Verification], None]] = []
        for name, p in packs.items():
            self.register(name, p)
        self.plugin_report = None
        self._datasets: dict[str, Any] = {}
        if plugins:
            self.load_plugins()

    def register_dataset(self, connector) -> None:
        self._datasets[connector.name] = connector

    def dataset(self, name: str):
        try:
            return self._datasets[name]
        except KeyError:
            raise KeyError(f"unknown dataset {name!r}; registered: {sorted(self._datasets)}") from None

    def datasets(self) -> list[str]:
        return sorted(self._datasets)

    def load_plugins(self):
        """Discover and register installed plugins (entry points); failures are isolated."""
        from .plugins import load_plugins
        self.plugin_report = load_plugins(self)
        return self.plugin_report

    # ----- construction -------------------------------------------------------------------
    @classmethod
    def from_platform(cls, platform, **kw) -> Nyaya:
        n = cls(packs={}, **kw)
        for d in platform.domains():
            n._packs[d] = platform.pack(d)
            n._verifiers[d] = platform.verifier(d)
        return n

    def register(self, domain: str, pack: DomainPack | str | Path,
                 config: VerifierConfig | dict | None = None) -> None:
        """Plug in a new domain at runtime: a pack object, a YAML path, or a built-in name."""
        if isinstance(pack, (str, Path)):
            pack = (DomainPack.from_yaml(pack) if Path(str(pack)).exists() else load_builtin(str(pack)))
        cfg = self._cfg if config is None else (
            config if isinstance(config, VerifierConfig)
            else VerifierConfig.model_validate({**self._cfg.model_dump(), **config}))
        self._packs[domain] = pack
        self._verifiers[domain] = Verifier(pack, cfg)


    @staticmethod
    def _block_unless_clear(domain, case, output, final, policy, region):
        from .gate import ActionRefused, ApprovalPolicy, ApprovalRequired
        if not final.accepted:
            err = ActionRefused(f"case {case.id}: verdict {final.verdict}; do not act")
        else:
            decision = final.argument.nigamana.decision
            policy = policy if policy is not None else ApprovalPolicy.load()
            if not policy.requires(domain, decision, region or os.environ.get("NYAYA_REGION")):
                return
            err = ApprovalRequired(f"case {case.id}: {decision} is verified and ready for human approval")
        err.verification, err.output = final, output
        raise err

    def on_verification(self, hook: Callable[[Verification], None]) -> None:
        """Observability / routing hook called after every verification (e.g. push to a queue)."""
        self._hooks.append(hook)

    def domains(self) -> list[str]:
        return sorted(self._packs)

    def pack(self, domain: str) -> DomainPack:
        try:
            return self._packs[domain]
        except KeyError:
            hint = (f"; {domain!r} is an opt-in pack, which the operator enables with --pack {domain}={domain}"
                    if domain in builtin_names() else "")
            raise KeyError(f"unknown domain {domain!r}; registered: {self.domains()}{hint}") from None


    # ----- verification -------------------------------------------------------------------
    def verify_argument(self, domain: str, case: Case, argument: Argument,
                        history=None) -> Verification:
        check_compatible(case.schema_version)
        check_compatible(argument.schema_version)
        pack = self.pack(domain)
        if argument.case_id != case.id:
            raise ValueError(f"argument is for case {argument.case_id!r}, not {case.id!r}")
        if case.domain not in (domain, pack.name):      # a variant pack (screening_live) serves cases of its base domain
            raise ValueError(f"case.domain {case.domain!r} does not match domain {domain!r}")
        t0 = time.perf_counter()
        try:
            trace = self._verifiers[domain].verify(case, argument, history)
        except Exception:
            self.metrics.error("verifier")
            raise
        ms = (time.perf_counter() - t0) * 1000
        self.metrics.observe(domain, trace, ms)
        rec = None
        if self.audit_log is not None:
            rec = self.audit_log.append(build_record(case, argument, trace, pack,
                                                     store_payload=self.store_payload))
        v = Verification(trace, argument, rec)
        vault = getattr(self.audit_log, "vault", None)          # with retention on, logs carry no case id either
        log_event(event="verify", domain=domain, case=vault.case_ref(case.id) if vault else case.id, verdict=trace.verdict,
                  faults=sorted(trace.fault_classes), ms=round(ms, 3))
        for h in self._hooks:
            h(v)
        return v

    def verify(self, domain: str, case: Case | dict, output: AgentOutput | dict | Any,
               adapter: str | None = None, history=None, unreadable_escalates: bool = False) -> Verification:
        """Raises ValueError when the adapter cannot read the output, unless `unreadable_escalates`, which records an
        `escalate` verdict instead (what the agent loop does: a reply that cannot be read goes to a person)."""
        case = case if isinstance(case, Case) else Case.model_validate(case)
        if isinstance(output, dict) and "kind" in output and "payload" in output:
            output = AgentOutput.model_validate(output)
        elif not isinstance(output, AgentOutput):
            output = AgentOutput(kind="raw", payload=output)
        reader = get_adapter(adapter or self.default_adapter)       # an unknown adapter name is a setup error: raise
        try:
            arg = reader.to_argument(output, case)
        except UnextractableClaim as e:
            return self._unverifiable(domain, case, output, str(e))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
            if not unreadable_escalates:
                raise
            return self._unverifiable(domain, case, output, f"the reply could not be read ({type(e).__name__})")
        return self.verify_argument(domain, case, arg, history)

    def _unverifiable(self, domain: str, case: Case, output: AgentOutput, why: str) -> Verification:
        """Proof-carrying rule: a claim that cannot be extracted has no certificate, so it escalates."""
        text = str(output.payload)
        arg = Argument(case_id=case.id, pratijna=Pratijna(subject=case.subject if hasattr(case, "subject") else case.id,
                       predicate="unextracted", value=""), hetu=[], udaharana=[],
                       nigamana=Nigamana(decision=""), narrative=text)
        f = Finding("unproven", "unextractable_claim", "pratijna", why, ())
        trace = Trace(case.id, domain, "escalate", [f], [], {}, self._verifiers[domain].config.digest())
        self.metrics.observe(domain, trace, 0.0)
        rec = None
        if self.audit_log is not None:
            rec = self.audit_log.append(build_record(case, arg, trace, self.pack(domain),
                                                     store_payload=self.store_payload))
        v = Verification(trace, arg, rec)
        for h in self._hooks:
            h(v)
        return v

    def verify_many(self, domain: str, items: list[tuple[Case | dict, Any]], adapter: str | None = None
                    ) -> list[Verification]:
        """Verify a batch. Proof arms that expose `prefetch(items)` (an LLM judge that can batch, an async
        solver) are warmed once with all (case, argument, pack) triples, then `check` reads their cache."""
        ad = get_adapter(adapter or self.default_adapter)
        prepared = []
        for case, output in items:
            case = case if isinstance(case, Case) else Case.model_validate(case)
            if not isinstance(output, AgentOutput):
                output = AgentOutput.model_validate(output) if (
                    isinstance(output, dict) and "kind" in output and "payload" in output
                ) else AgentOutput(kind="raw", payload=output)
            prepared.append((case, ad.to_argument(output, case)))
        for arm in self._verifiers[domain].proof_arms():
            if hasattr(arm, "prefetch"):
                arm.prefetch([(c, a, self.pack(domain)) for c, a in prepared])
        return [self.verify_argument(domain, c, a) for c, a in prepared]

    # ----- agent loop ---------------------------------------------------------------------
    def run(self, domain: str, case: Case, decide: Callable[[Case], Any],
            revise: Callable[[Case, Any, Verification], Any] | None = None,
            adapter: str | None = None, max_repairs: int = 2) -> list[Verification]:
        """decide -> verify -> (repairable? revise with typed feedback) -> up to max_repairs. A reply with no readable
        argument ends the loop with `escalate`; it does not raise."""
        out = decide(case)
        attempts: list[Verification] = []
        for i in range(max_repairs + 1):
            v = self.verify(domain, case, out, adapter, unreadable_escalates=True)
            attempts.append(v)
            if not v.repairable or revise is None or i == max_repairs:
                break
            out = revise(case, out, v)
        return attempts

    def guard(self, domain: str, adapter: str | None = None, max_repairs: int = 2,
              on_escalate: Callable[[Case, list[Verification]], Any] | None = None, block: bool = False,
              approval_policy=None, region: str | None = None):
        """Decorator for `decide(case) -> agent output`. Returns (final output, final Verification);
        calls `on_escalate` (a human queue, ticket, ...) when the verdict is escalate/reject or a
        repairable fault survives the repair budget. Optionally supply `.revise` on the function.

        `block=True`: the output is only returned when nothing stands between it and the action. A decision that
        was not accepted raises `ActionRefused`; an accepted one that the approval policy says needs a person raises
        `ApprovalRequired` (both carry `.verification` and `.output`). Use `ActionGate` to record the approval."""
        def deco(fn):
            def wrapped(case: Case, *a, **kw):
                outs: list[Any] = []

                def decide(c):
                    outs.append(fn(c, *a, **kw))
                    return outs[-1]

                def revise(c, prev, v):
                    r = getattr(wrapped, "revise", None)
                    outs.append(r(c, prev, v) if r else fn(c, *a, **kw))
                    return outs[-1]

                attempts = self.run(domain, case, decide, revise, adapter, max_repairs)
                final = attempts[-1]
                if not final.accepted and on_escalate:
                    on_escalate(case, attempts)
                if block:
                    self._block_unless_clear(domain, case, outs[-1], final, approval_policy, region)
                return outs[-1], final
            wrapped.__name__ = fn.__name__
            return wrapped
        return deco
