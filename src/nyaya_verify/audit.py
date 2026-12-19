"""Regulator-ready audit trail: tamper-evident, replayable, privacy-aware.

Each verification yields an `AuditRecord`: what was decided, which rule *versions* were relied on and
were in force, every typed finding, and digests of the exact case/argument/pack/config. Records are
hash-chained (and optionally HMAC-signed) in an append-only JSONL log, so any edit, deletion or
reordering is detectable. By default the log stores digests, not payloads (TRIZ: contradiction
"complete evidence" vs "no customer data in logs": separate the proof from the data; keep the
payloads in the bank's own store keyed by `case_digest`, or opt in with `store_payload=True`).
"""
from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .core.model import SCHEMA_VERSION, Argument, Case
from .core.pack import DomainPack
from .core.verifier import Trace

GENESIS = "0" * 64


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str,
                                     separators=(",", ":")).encode()).hexdigest()


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def build_record(case: Case, argument: Argument, trace: Trace, pack: DomainPack,
                 clock: Callable[[], str] = _utcnow, store_payload: bool = False) -> dict:
    """Unchained record body (chain fields are added by `AuditLog.append`)."""
    t = case.decision_time
    cited = []
    for ref in argument.udaharana:
        r = pack.rule_store().get(ref.rule_id, ref.version)
        cited.append({"rule_id": ref.rule_id, "version": ref.version, "found": r is not None,
                      "in_force_at_decision": bool(r and r.in_force(t)),
                      "kind": r.kind if r else None, "priority": r.priority if r else None,
                      "effective_from": r.effective_from.isoformat() if r else None,
                      "effective_to": r.effective_to.isoformat() if r and r.effective_to else None,
                      "conditions": [c.model_dump() for c in r.when.all] if r else None})
    body = {
        "schema_version": SCHEMA_VERSION, "engine_version": __version__, "recorded_at": clock(),
        "case_id": case.id, "domain": case.domain, "risk_tier": case.risk_tier,
        "decision_time": t.isoformat(),
        "case_digest": digest(case.model_dump(mode="json")),
        "argument_digest": digest(argument.model_dump(mode="json")),
        "pack": {"name": pack.name, "digest": digest(pack.model_dump(mode="json"))},
        "config_hash": trace.config_hash,
        "agent_decision": argument.nigamana.decision,
        "thesis": argument.pratijna.model_dump(),
        "verdict": trace.verdict,
        "findings": [f.to_dict() for f in trace.findings],
        "rules_cited": cited,
        "evidence_cited": sorted({r for h in argument.hetu for r in h.evidence_refs}),
        "detectors_run": trace.detectors_run,
        "proofs": [{k: v for k, v in p.items() if k != "certificate"} for p in trace.proofs],
        "sublations": trace.sublations, "mistimed": trace.mistimed, "contested": trace.contested,
    }
    if store_payload:
        body["payload"] = {"case": case.model_dump(mode="json"),
                           "argument": argument.model_dump(mode="json")}
    return body


def _link(body: dict, prev: str, key: bytes | None) -> dict:
    rec = {**body, "prev_hash": prev}
    rec["hash"] = digest(rec)
    if key:
        rec["sig"] = hmac.new(key, rec["hash"].encode(), hashlib.sha256).hexdigest()
    return rec


@dataclass
class ChainReport:
    ok: bool
    records: int
    error: str | None = None
    broken_at: int | None = None


class AuditLog:
    """Append-only hash-chained JSONL. `path=None` keeps the chain in memory."""

    def __init__(self, path: str | Path | None = None, key: bytes | str | None = None):
        self.path = Path(path) if path else None
        self.key = key.encode() if isinstance(key, str) else key
        self._mem: list[dict] = []
        self._last = GENESIS
        if self.path and self.path.exists():
            recs = self.read()
            if recs:
                self._last = recs[-1]["hash"]

    def append(self, body: dict) -> dict:
        rec = _link(body, self._last, self.key)
        self._last = rec["hash"]
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        else:
            self._mem.append(rec)
        return rec

    def read(self) -> list[dict]:
        if not self.path:
            return list(self._mem)
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]

    def verify_chain(self) -> ChainReport:
        return verify_chain(self.read(), self.key)


def verify_chain(records: list[dict], key: bytes | str | None = None) -> ChainReport:
    key = key.encode() if isinstance(key, str) else key
    prev = GENESIS
    for i, rec in enumerate(records):
        body = {k: v for k, v in rec.items() if k not in ("hash", "sig")}
        if rec.get("prev_hash") != prev:
            return ChainReport(False, len(records), "chain link broken (record removed or reordered)", i)
        if digest(body) != rec.get("hash"):
            return ChainReport(False, len(records), "record content altered", i)
        if key:
            want = hmac.new(key, rec["hash"].encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(want, rec.get("sig", "")):
                return ChainReport(False, len(records), "signature invalid", i)
        prev = rec["hash"]
    return ChainReport(True, len(records))


def render_markdown(rec: dict) -> str:
    """One-page, human-readable decision record for model-risk / compliance review."""
    L = [f"# Verification record: case {rec['case_id']}", "",
         f"- Domain / risk tier: {rec['domain']} / {rec['risk_tier']}",
         f"- Decision time: {rec['decision_time']}   Recorded: {rec['recorded_at']}",
         (f"- Agent decision: **{rec['agent_decision']}** (thesis {rec['thesis']['subject']} "
          f"{rec['thesis']['predicate']}={rec['thesis']['value']})"),
         f"- Verifier verdict: **{rec['verdict'].upper()}**",
         (f"- Pack `{rec['pack']['name']}` {rec['pack']['digest'][:12]}, config {rec['config_hash']}, "
          f"engine {rec['engine_version']}, schema {rec['schema_version']}"),
         f"- Case digest {rec['case_digest'][:16]}, argument digest {rec['argument_digest'][:16]}", "",
         "## Findings", ""]
    faults = [f for f in rec["findings"]]
    L += [f"- [{f['severity']}] {f['hetvabhasa']}/{f['subtype']} ({f['member']}): {f['message']}"
          for f in faults] or ["- none"]
    L += ["", "## Policy rules relied on", ""]
    for r in rec["rules_cited"]:
        state = ("in force" if r["in_force_at_decision"] else "NOT in force at decision time"
                 ) if r["found"] else "NOT FOUND in pack"
        L.append(f"- {r['rule_id']} v{r['version']} ({r['kind']}, priority {r['priority']}): {state}")
    if rec.get("proofs"):
        L += ["", "## Proof arms", ""]
        L += [f"- {p['checker']} v{p['version']}: "
              f"{'PROVED' if p['valid'] else 'REFUTED' if p['valid'] is False else 'NO CERTIFICATE'}"
              f" (certificate {str(p['certificate_digest'])[:12]}) {p['detail']}" for p in rec["proofs"]]
    L += ["", f"Evidence cited: {', '.join(rec['evidence_cited']) or 'none'}", ""]
    if rec.get("hash"):
        L.append(f"Chain: hash `{rec['hash'][:16]}` prev `{rec['prev_hash'][:16]}`"
                 + (" signed" if rec.get("sig") else ""))
    return "\n".join(L) + "\n"
