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
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .codestamp import stamp
from .core.facts import resolve_record
from .core.identity import name_script, name_similarity
from .core.model import SCHEMA_VERSION, Argument, Case
from .core.pack import DomainPack
from .core.verifier import Trace
from .retention import Vault

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows: single-process locking only
    fcntl = None

GENESIS = "0" * 64
_log = logging.getLogger("nyaya.audit")


class AuditCorrupt(ValueError):
    """A line of the log is not a JSON record. `index` is the 0-based record position."""

    def __init__(self, index: int, why: str):
        super().__init__(f"audit log record {index} is not readable: {why}")
        self.index = index


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str,
                                     separators=(",", ":")).encode()).hexdigest()


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def subject_reference(meta: dict) -> str | None:
    """`meta.subject_ref` as the string an erasure will name. A number counts, 0 included; anything that is not one
    value (a list, a mapping) is not a reference and is not written."""
    ref = meta.get("subject_ref")
    if isinstance(ref, bool) or not isinstance(ref, str | int | float):
        return None
    return str(ref).strip() or None


def _name_fields(case: Case, subject: str) -> dict:
    """For screening cases: the script of the customer's recorded name, and whether it could be compared with every listed
    name, so review rates can be monitored by script. Recorded only; never an input to the verdict."""
    own = next((e.attributes for e in case.entities if e.id == subject), None) if case.domain == "screening" else None
    name = str((own or {}).get("name") or (own or {}).get("name_ar") or "").strip()
    if not name:
        return {}
    listed = [e.attributes for e in case.entities if e.kind == "list_entry"]
    out = {"query_script": name_script(name)}
    if listed:
        try:
            out["name_compared"] = all(name_similarity(own, x, {}, case.decision_time) is not None for x in listed)
        except (KeyError, TypeError, AttributeError):      # a malformed record was not compared
            out["name_compared"] = False
    return out


def _rules_read(case: Case, subject: str, pack: DomainPack) -> tuple[list[dict], dict]:
    """Every rule in force whose conditions the resolved record meets, and the values those in force rules read."""
    facts = resolve_record(case, pack).values_for(subject)
    in_force = pack.rule_store().in_force(case.decision_time)
    fired = [{"rule_id": r.id, "version": r.version, "kind": r.kind, "priority": r.priority,
              "conditions": [c.model_dump() for c in r.when.all]}
             for r in sorted(in_force, key=lambda r: (-r.priority, r.id, r.version)) if r.satisfied_by(facts)]
    read = sorted({c.attr for r in in_force for c in r.when.all})
    return fired, {a: facts[a] for a in read if a in facts}


def build_record(case: Case, argument: Argument, trace: Trace, pack: DomainPack,
                 clock: Callable[[], str] = _utcnow, store_payload: bool = False,
                 record_inputs: bool = False) -> dict:
    """Unchained record body (chain fields are added by `AuditLog.append`).

    `inputs` are fact values, and `rules_fired` gives them away (a rule's conditions say what the record held), so both
    are written only on request (`record_inputs`, or a vault to seal them). No plain digest of them is written: values
    like these can be guessed from a digest after the values are erased."""
    t = case.decision_time
    cited = []
    for ref in argument.udaharana:
        r = pack.rule_store().get(ref.rule_id, ref.version)
        # only the pack's own words stay in clear: an erasure seals case fields, not what an agent put in these two
        cited.append({"rule_id": ref.rule_id if r else "unknown", "version": ref.version, "found": r is not None,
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
        "agent_decision": argument.nigamana.decision if argument.nigamana.decision in
                          {pack.escalate_decision, *(d for by in pack.decisions.values() for d in by.values())} else "other",
        "thesis": argument.pratijna.model_dump(),
        "verdict": trace.verdict, "outcome": trace.outcome,
        "findings": [f.to_dict() for f in trace.findings],
        "rules_cited": cited,
        "evidence_cited": sorted({r for h in argument.hetu for r in h.evidence_refs}),
        "detectors_run": trace.detectors_run,
        "proofs": [{k: v for k, v in p.items() if k != "certificate"} for p in trace.proofs],
        "sublations": trace.sublations, "mistimed": trace.mistimed, "contested": trace.contested,
    }
    if trace.reading is not None:
        body["text_reading"] = trace.reading
    body["code"] = stamp()
    if record_inputs:
        body["rules_fired"], body["inputs"] = _rules_read(case, argument.pratijna.subject, pack)
    body |= _name_fields(case, argument.pratijna.subject)
    if (ref := subject_reference(case.meta)) is not None:   # pseudonymous; groups records for retention (retention.py)
        body["subject_ref"] = ref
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
    head: str = GENESIS    # hash of the last good record; anchor it outside the log to detect truncation


class AuditLog:
    """Append-only hash-chained JSONL. `path=None` keeps the chain in memory.

    Safe for concurrent threads and, on POSIX, for several processes sharing one file (advisory
    `flock`; a network filesystem must support it). Each record is flushed and, unless `fsync=False`
    (or NYAYA_AUDIT_FSYNC=0), fsynced before `append` returns. A half-written last line (crash mid
    write, never acknowledged) is moved to `<log>.torn-<time>` on the next append, not deleted.

    The chain detects edits, deletions, insertions and reordering. It cannot detect removal of the
    newest records by someone who can write the file: compare `head` with a value kept elsewhere.
    """

    def __init__(self, path: str | Path | None = None, key: bytes | str | None = None,
                 fsync: bool | None = None, vault: Vault | None = None):
        self.vault = vault or Vault.from_env()     # seals personal fields so that they can be erased later
        self.path = Path(path) if path else None
        self.key = key.encode() if isinstance(key, str) else key
        self.fsync = os.environ.get("NYAYA_AUDIT_FSYNC", "1") != "0" if fsync is None else fsync
        self._mem: list[dict] = []
        self._last = GENESIS
        self._lock = threading.Lock()

    def append(self, body: dict) -> dict:
        if self.vault:
            body = self.vault.seal(body)
        with self._lock:
            if not self.path:
                rec = _link(body, self._last, self.key)
                self._last = rec["hash"]
                self._mem.append(rec)
                return self.vault.open(rec) if self.vault else rec
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a+b") as f:
                if fcntl:
                    fcntl.flock(f, fcntl.LOCK_EX)    # released on close
                prev = self._tail(f)
                rec = _link(body, prev, self.key)
                f.write((json.dumps(rec, default=str) + "\n").encode())
                f.flush()
                if self.fsync:
                    os.fsync(f.fileno())
            self._last = rec["hash"]
            return self.vault.open(rec) if self.vault else rec

    def _tail(self, f) -> str:
        """Hash of the last record on disk (other processes may have written). Repairs a torn line."""
        f.seek(0, os.SEEK_END)
        size = f.tell()
        buf, pos = b"", size
        # read backwards until the buffer holds one complete line before the last newline
        while pos > 0 and buf.rstrip(b"\n").count(b"\n") < 1:
            step = min(65536, pos)
            pos -= step
            f.seek(pos)
            buf = f.read(step) + buf
        if not buf:
            return GENESIS
        if not buf.endswith(b"\n"):
            cut = buf.rfind(b"\n") + 1            # 0 when the whole file is one partial line
            torn = buf[cut:]
            try:
                json.loads(torn)                   # complete record that only lacks its newline
            except ValueError:
                side = self.path.with_name(f"{self.path.name}.torn-{time.time_ns()}")
                side.write_bytes(torn)
                os.ftruncate(f.fileno(), pos + cut)
                _log.warning("audit log had a half-written last line; moved to %s", side)
                return self._tail(f)
            f.seek(0, os.SEEK_END)
            f.write(b"\n")
        line = buf.rstrip(b"\n").rsplit(b"\n", 1)[-1]
        try:
            return json.loads(line)["hash"]
        except (ValueError, KeyError, TypeError) as e:
            raise AuditCorrupt(-1, f"last record unreadable, refusing to extend the chain ({e})") from None

    def read(self) -> list[dict]:
        """Records for reading: sealed fields restored, or marked erased. Not the bytes the chain hashes."""
        recs = self.read_raw()
        return [self.vault.open(r) for r in recs] if self.vault else recs

    def find(self, case_id: str) -> list[dict]:
        ids = {case_id, self.vault.case_ref(case_id)} if self.vault else {case_id}
        return [r for r in self.read() if r.get("case_id") in ids]

    def read_raw(self) -> list[dict]:
        if not self.path:
            with self._lock:
                return list(self._mem)
        if not self.path.exists():
            return []
        lines = self.path.read_bytes().split(b"\n")
        out = []
        for i, x in enumerate(lines):
            if not x.strip():
                continue
            try:
                rec = json.loads(x)
                if not isinstance(rec, dict):
                    raise ValueError("not an object")
            except ValueError as e:
                if i == len(lines) - 1:            # no newline yet: a write in progress or torn
                    break
                raise AuditCorrupt(len(out), str(e)) from None
            out.append(rec)
        return out

    def verify_chain(self, expected_head: str | None = None) -> ChainReport:
        try:
            recs = self.read_raw()
        except AuditCorrupt as e:
            return ChainReport(False, e.index, str(e), e.index)
        return verify_chain(recs, self.key, expected_head)


def verify_chain(records: list[dict], key: bytes | str | None = None,
                 expected_head: str | None = None) -> ChainReport:
    """`expected_head`: a record hash seen earlier; it must still be in the chain (else truncated)."""
    key = key.encode() if isinstance(key, str) else key
    prev = GENESIS
    seen = expected_head in (None, GENESIS)
    for i, rec in enumerate(records):
        body = {k: v for k, v in rec.items() if k not in ("hash", "sig")}
        if rec.get("prev_hash") != prev:
            return ChainReport(False, len(records), "chain link broken (record removed or reordered)",
                               i, prev)
        if digest(body) != rec.get("hash"):
            return ChainReport(False, len(records), "record content altered", i, prev)
        if key:
            want = hmac.new(key, rec["hash"].encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(want.encode(), str(rec.get("sig", "")).encode()):
                return ChainReport(False, len(records), "signature invalid", i, prev)
        prev = rec["hash"]
        seen = seen or prev == expected_head
    if not seen:
        return ChainReport(False, len(records), "expected head not found (newest records removed)",
                           len(records), prev)
    return ChainReport(True, len(records), head=prev)


def render_markdown(rec: dict) -> str:
    """One-page, human-readable decision record for model-risk / compliance review."""
    heads = {"human_approval": "APPROVED by a reviewer", "human_rejection": "REJECTED by a reviewer",
             "human_approval_refused": "an approval attempt was REFUSED"}
    if rec.get("kind") == "message_requested":
        return "\n".join([f"# Case {rec['case_id']}: a message to the customer was asked for", "",
                          f"- Asked by: {rec.get('requested_by') or 'not stated'}   at {rec['recorded_at']}",
                          f"- Text {str(rec['argument_digest'])[:12]}, record {str(rec.get('hash'))[:16]}"]) + "\n"
    if rec.get("kind") in heads:
        who = (f"subject {rec.get('reviewer_subject')} at {rec.get('reviewer_issuer')}, roles "
               f"{', '.join(rec.get('reviewer_roles') or []) or 'none'}" if rec.get("authenticated")
               else "NOT authenticated")
        refusal = [f"- Refused because: {rec['refusal']}"] if rec.get("refusal") else []
        return "\n".join([f"# Case {rec['case_id']}: {heads[rec['kind']]}", "",
                          f"- Decision: {rec['decision']} ({rec['domain']})",
                          f"- Reviewer: {rec['reviewer']}   at {rec['recorded_at']}",
                          f"- Identity: {who}",
                          f"- Reason: {rec['reason']}", *refusal,
                          f"- Argument {str(rec['argument_digest'])[:12]}, record {str(rec.get('hash'))[:16]}"]) + "\n"
    if str(rec.get("kind")).startswith("retention_"):
        return "\n".join([f"# Retention: {rec['kind'][10:]}", "", f"- Recorded: {rec['recorded_at']}   by: {rec['actor']}"]
                         + [f"- {k}: {v}" for k, v in rec.items()
                            if k not in ("kind", "recorded_at", "actor", "hash", "prev_hash", "sig")]) + "\n"
    if str(rec.get("kind")).startswith("model_"):
        return _render_model(rec)
    if rec.get("kind") == "claims_check":
        return _render_claims(rec)
    if str(rec.get("type") or rec.get("kind") or "").startswith("pack_activation"):
        return _render_activation(rec)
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
    if "rules_fired" in rec:
        L += ["", "## Rules that fired", ""]
        L += [f"- {r['rule_id']} v{r['version']} (priority {r['priority']})" for r in rec["rules_fired"]] or ["- none"]
    if rec.get("inputs"):
        L += ["", "Values read: " + ", ".join(f"{a}={v}" for a, v in rec["inputs"].items())]
    if rec.get("code"):
        L += ["", f"Code {rec['code']['digest'][:12]}" + (f", commit {rec['code']['commit'][:12]}" if rec["code"].get("commit") else "")]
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


def _render_model(rec: dict) -> str:
    """Model-change runs and their approvals (experimental)."""
    L = [f"# Model change (experimental): {rec['kind'].replace('_', ' ')}", "",
         f"- Recorded: {rec['recorded_at']}   model {rec['model_digest'][:12]}, recommendation: {rec['recommendation']}"]
    if rec["kind"] == "model_adaptation_run":
        c = rec["counts"]
        L += [f"- Verdict: {rec['verdict']}", f"- Run by: {rec['requested_by']}",
              f"- Confirmed cases: {c['fit']['confirmed']} to fit on, {c['compare']['confirmed']} to compare on"]
        L += [f"- {w}" for w in rec["reasons"]]
    else:
        L += [f"- Run: {rec['run_hash'][:16]}", f"- Reviewer: {rec['reviewer'] or 'not identified'}", f"- Reason: {rec['reason']}"]
        L += [f"- Refused because: {rec['refusal']}"] if rec.get("refusal") else []
    if rec.get("hash"):
        L += ["", f"Chain: hash `{rec['hash'][:16]}` prev `{rec['prev_hash'][:16]}`" + (" signed" if rec.get("sig") else "")]
    return "\n".join(L) + "\n"


def _render_claims(rec: dict) -> str:
    L = [f"# Claims check (experimental): case {rec['case_id'] or '(none given)'}", "",
         f"- Recorded: {rec['recorded_at']}   contract {rec['contract_version']}, engine {rec['engine_version']}",
         f"- Request digest {rec['contract_digest'][:16]}, ledger digest {rec['ledger_digest'][:16]}",
         f"- Gate: {(rec.get('gate') or {}).get('decision', 'off')}. A check never accepts a decision.",
         "", "## Findings", ""]
    rows = [f"- [{tier}] {code}: {detail}" for tier in ("flag", "review", "dropped")
            for code, detail in rec["findings"][tier]]
    L += rows or ["- none"]
    if rec.get("hash"):
        L += ["", f"Chain: hash `{rec['hash'][:16]}` prev `{rec['prev_hash'][:16]}`"
              + (" signed" if rec.get("sig") else "")]
    return "\n".join(L) + "\n"


def _render_activation(rec: dict) -> str:
    gate = rec.get("gate") or {}
    waiver = gate.get("waiver")
    L = [f"# Rule pack {'activation' if rec.get('kind') != 'pack_activation_refused' else 'activation REFUSED'}: "
         f"{rec.get('domain')}", "",
         f"- Recorded: {rec.get('recorded_at', 'unknown')}   by: {rec.get('actor', 'unknown')}",
         f"- Compared with: {rec.get('reference_source', 'unknown')} {str(rec.get('reference_hash'))[:12]}",
         f"- Pack {str(rec.get('pack_hash'))[:12]}, previous {str(rec.get('previous_hash'))[:12]}",
         f"- Gate: {gate.get('status')}",
         f"- Waiver: {waiver['reviewer']}: {waiver['reason']}" if waiver else "- Waiver: none"]
    return "\n".join(L) + "\n"
